"""Sincronización de solicitudes de impresión 3D con herramientas externas (API REST).

Cada ejecución, por conexión configurada:
1. Lee la lista de solicitudes de la herramienta (GET `list_path`).
2. Importa las nuevas (si `import_new`) y vincula cada una con su id externo.
3. Si en la herramienta cambió el estado:
   - una cancelación se aplica en HERA mientras la solicitud aún espera;
   - cualquier otro cambio no se aplica: HERA manda en las fases de producción y vuelve a
     enviar su estado (se cuenta como conflicto).
4. Envía a la herramienta el estado de HERA de cada solicitud con cambios pendientes
   (`push_method` a `push_path`, con `push_body` como plantilla).

Un fallo al hablar con la herramienta nunca revierte nada en HERA: el envío queda
pendiente y se reintenta en la siguiente ejecución, hasta `sync_max_push_attempts`.
"""

from __future__ import annotations

import logging
import re
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    Integration,
    IntegrationDelivery,
    PrintRequest,
    PrintRequestEvent,
    RequestProcess,
    RequestStatus,
    RequestSyncConfig,
    RequestSyncLink,
    Role,
    User,
)
from ..security import hash_password
from . import outbound

log = logging.getLogger("hera.sync")
S = RequestStatus

# Campos de HERA que se pueden leer de la herramienta. `id` y `status` son obligatorios.
MAPPABLE = {
    "id": "Identificador en la herramienta",
    "status": "Estado en la herramienta",
    "title": "Título",
    "description": "Descripción",
    "quantity": "Cantidad",
    "color": "Color",
    "material": "Material",
    "width_mm": "Ancho (mm)",
    "depth_mm": "Fondo (mm)",
    "height_mm": "Alto (mm)",
    "needed_by": "Fecha en que se necesita",
    "requester": "Quién lo pide",
}
PLACEHOLDERS = {
    "status": "Valor de estado para la herramienta (según la tabla de salida)",
    "hera_status": "Estado de HERA (received, printing…)",
    "progress": "Avance de impresión informado por el taller (0–100)",
    "overall_pct": "Porcentaje total de la solicitud según su fase",
    "note": "Nota de estado visible para quien pide",
    "hera_code": "Código de la solicitud en HERA (S-0001)",
    "external_id": "Identificador en la herramienta",
}
EDITABLE_WHILE = (S.received, S.reviewing)
WAITING = (S.received, S.reviewing, S.approved, S.queued)
CLOSED = (S.delivered, S.rejected, S.cancelled)
PATH_RE = re.compile(r"^[\w\-]+(\.[\w\-]+)*$")


class Transport:
    """Transporte HTTP a usar (en pruebas, uno simulado)."""
    value: httpx.BaseTransport | None = None


transport = Transport()


@dataclass
class RunResult:
    ok: bool = True
    read: int = 0
    imported: int = 0
    updated: int = 0
    cancelled: int = 0
    conflicts: int = 0
    pushed: int = 0
    push_failed: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)
    logs: list[tuple[uuid.UUID, outbound.CallResult, str]] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {k: getattr(self, k) for k in ("read", "imported", "updated", "cancelled", "conflicts", "pushed",
                                              "push_failed", "skipped")}

    def summary(self) -> str:
        if self.errors and not self.read and not self.pushed:
            return self.errors[0][:300]
        parts = [f"{self.read} leídas", f"{self.imported} nuevas", f"{self.pushed} estados enviados"]
        if self.cancelled:
            parts.append(f"{self.cancelled} canceladas desde la herramienta")
        if self.conflicts:
            parts.append(f"{self.conflicts} conflictos (manda HERA)")
        if self.push_failed:
            parts.append(f"{self.push_failed} envíos fallidos")
        if self.errors:
            parts.append(self.errors[0])
        return "; ".join(parts)[:300]


# ---------------------------------------------------------------- utilidades

def dig(obj: Any, path: str | None) -> Any:
    """Valor en una ruta con puntos (`data.items`, `cliente.nombre`, `lineas.0.color`)."""
    if not path:
        return obj
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur


def _text(v: Any, limit: int) -> str | None:
    if v is None or isinstance(v, (dict, list)):
        return None
    s = str(v).strip()
    return s[:limit] or None


def _int(v: Any, lo: int, hi: int) -> int | None:
    try:
        n = int(Decimal(str(v)))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return min(max(n, lo), hi)


def _dec(v: Any) -> Decimal | None:
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return d if Decimal(0) < d < Decimal(100000) else None


def _date(v: Any) -> date | None:
    s = _text(v, 40)
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def ext_status(item: dict, cfg: RequestSyncConfig) -> str | None:
    return _text(dig(item, cfg.fields.get("status")), 120)


def fill(template: Any, values: dict[str, Any]) -> Any:
    """Sustituye marcadores `{{nombre}}`. Si un texto es solo un marcador, conserva el tipo
    (un número sigue siendo número). Nunca evalúa código."""
    if isinstance(template, dict):
        return {k: fill(v, values) for k, v in template.items()}
    if isinstance(template, list):
        return [fill(v, values) for v in template]
    if isinstance(template, str):
        m = re.fullmatch(r"\{\{(\w+)\}\}", template.strip())
        if m and m.group(1) in values:
            return values[m.group(1)]
        def sub(mm: re.Match) -> str:
            name = mm.group(1)
            if name not in values:
                return mm.group(0)
            return "" if values[name] is None else str(values[name])
        return re.sub(r"\{\{(\w+)\}\}", sub, template)
    return template


def ext_path(template: str, external_id: str) -> str:
    if external_id in (".", "..") or not external_id:
        raise outbound.BlockedDestination("Identificador externo no válido")
    return template.replace("{id}", quote(external_id, safe=""))


def service_user(db: Session, integ: Integration) -> User:
    """Usuario sin acceso que figura como solicitante de lo importado desde la herramienta."""
    email = f"herramienta-{integ.id.hex[:12]}@sync.hera.invalid"
    u = db.scalar(select(User).where(User.email == email))
    if u is None:
        u = User(email=email, full_name=f"Herramienta: {integ.name}"[:120], role=Role.requester,
                 password_hash=hash_password(secrets.token_urlsafe(32)), is_active=False,
                 department="Integración", company=integ.name[:160])
        db.add(u)
        db.flush()
    return u


# ---------------------------------------------------------------- marcar cambios

def mark_changed(db: Session, request_id: uuid.UUID) -> bool:
    """Llamar en la misma transacción que cambia estado o avance. Devuelve si hay vínculo."""
    res = db.execute(update(RequestSyncLink).where(RequestSyncLink.request_id == request_id)
                     .values(push_pending=True, push_attempts=0, change_seq=RequestSyncLink.change_seq + 1))
    return bool(res.rowcount)


# ---------------------------------------------------------------- lectura

def _read_items(integ: Integration, cfg: RequestSyncConfig, res: RunResult) -> list[dict] | None:
    call = outbound.http_call(integ, "GET", cfg.list_path, transport=transport.value)
    res.logs.append((integ.id, call, f"GET /{cfg.list_path.lstrip('/')}"))
    if not call.ok:
        res.ok = False
        res.errors.append(f"La herramienta no entregó la lista: {call.error}")
        return None
    items = dig(call.body, cfg.items_path)
    if not isinstance(items, list):
        res.ok = False
        res.errors.append("La respuesta no contiene una lista en la ruta indicada"
                          + (f" «{cfg.items_path}»" if cfg.items_path else ""))
        return None
    return [i for i in items if isinstance(i, dict)][: get_settings().sync_max_items]


def map_item(item: dict, cfg: RequestSyncConfig) -> dict[str, Any]:
    f = cfg.fields
    return {
        "external_id": _text(dig(item, f.get("id")), 200),
        "status": ext_status(item, cfg),
        "title": _text(dig(item, f.get("title")), 160),
        "description": _text(dig(item, f.get("description")), 5000),
        "quantity": _int(dig(item, f.get("quantity")), 1, 10000) if f.get("quantity") else None,
        "color": _text(dig(item, f.get("color")), 80),
        "material": _text(dig(item, f.get("material")), 40),
        "width_mm": _dec(dig(item, f.get("width_mm"))) if f.get("width_mm") else None,
        "depth_mm": _dec(dig(item, f.get("depth_mm"))) if f.get("depth_mm") else None,
        "height_mm": _dec(dig(item, f.get("height_mm"))) if f.get("height_mm") else None,
        "needed_by": _date(dig(item, f.get("needed_by"))) if f.get("needed_by") else None,
        "requester": _text(dig(item, f.get("requester")), 200),
    }


def passes_filter(item: dict, cfg: RequestSyncConfig) -> bool:
    if not cfg.filter_field:
        return True
    v = _text(dig(item, cfg.filter_field), 120)
    return v is not None and v.casefold() in {str(x).casefold() for x in cfg.filter_values or []}


def _pull(db: Session, integ: Integration, cfg: RequestSyncConfig, res: RunResult, now: datetime) -> None:
    items = _read_items(integ, cfg, res)
    if items is None:
        return
    links = {lk.external_id: lk for lk in db.scalars(
        select(RequestSyncLink).where(RequestSyncLink.integration_id == integ.id)).all()}
    requester: User | None = None
    for item in items:
        if not passes_filter(item, cfg):
            res.skipped += 1
            continue
        m = map_item(item, cfg)
        if not m["external_id"]:
            res.skipped += 1
            continue
        res.read += 1
        raw = m["status"]
        mapped = _status_in(cfg, raw)
        link = links.get(m["external_id"])
        if link is None:
            if not cfg.import_new or mapped in CLOSED:
                res.skipped += 1
                continue
            requester = requester or service_user(db, integ)
            r = PrintRequest(requester_id=requester.id, process=RequestProcess.print_3d,
                             title=m["title"] or f"Solicitud {m['external_id']} de {integ.name}"[:160],
                             description=m["description"], quantity=m["quantity"] or 1,
                             color=m["color"] or "Sin especificar", material=m["material"],
                             width_mm=m["width_mm"], depth_mm=m["depth_mm"], height_mm=m["height_mm"],
                             needed_by=m["needed_by"], status=S.received)
            db.add(r)
            db.flush()
            db.add(PrintRequestEvent(request_id=r.id, status=S.received,
                                     note=f"Recibida desde {integ.name} (#{m['external_id']})"[:500]))
            link = RequestSyncLink(integration_id=integ.id, request_id=r.id, external_id=m["external_id"],
                                   external_status=raw, external_requester=m["requester"], push_pending=True,
                                   push_attempts=0, last_pulled_at=now)
            db.add(link)
            links[link.external_id] = link
            res.imported += 1
            continue

        r = db.get(PrintRequest, link.request_id)
        if r is None:
            continue
        link.last_pulled_at = now
        if m["requester"]:
            link.external_requester = m["requester"]
        if raw != link.external_status:
            # Cambio hecho en la herramienta desde la última lectura o envío.
            if mapped == S.cancelled and r.status in WAITING and not link.push_pending:
                r.status = S.cancelled
                r.status_note = f"Cancelada en {integ.name}"[:500]
                db.add(PrintRequestEvent(request_id=r.id, status=S.cancelled, note=r.status_note))
                link.pushed_status = S.cancelled.value
                res.cancelled += 1
            elif mapped is not None and mapped != r.status:
                link.push_pending, link.push_attempts = True, 0
                link.change_seq = (link.change_seq or 0) + 1
                link.last_error = (f"La herramienta marcó «{raw}»; HERA está en «{r.status.value}» "
                                   f"y vuelve a enviar su estado")[:300]
                res.conflicts += 1
            link.external_status = raw
        if r.status in EDITABLE_WHILE:
            changed = False
            for k in ("title", "description", "quantity", "color", "material", "width_mm", "depth_mm",
                      "height_mm", "needed_by"):
                v = m[k]
                if v is not None and getattr(r, k) != v:
                    setattr(r, k, v)
                    changed = True
            if changed:
                res.updated += 1


def _status_in(cfg: RequestSyncConfig, raw: str | None) -> RequestStatus | None:
    if raw is None:
        return None
    for k, v in (cfg.status_in or {}).items():
        if str(k).casefold() == raw.casefold():
            try:
                return RequestStatus(v)
            except ValueError:
                return None
    return None


# ---------------------------------------------------------------- envío

LOCK_BASE = 0x4845_5241_0000_0000  # «HERA»: espacio propio de bloqueos consultivos


def _fresh(db: Session, model, pk):
    return db.execute(select(model).where(model.__mapper__.primary_key[0] == pk)
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def _push_link(db: Session, integ: Integration, cfg: RequestSyncConfig, link_id: int, now: datetime,
               res: RunResult) -> bool | None:
    """Envía el estado actual de HERA para un vínculo. Devuelve True/False según el resultado,
    None si no había nada que enviar o si otro proceso ya lo está enviando.

    Un bloqueo consultivo por vínculo evita envíos simultáneos (y desordenados). Si mientras se
    enviaba cambió algo en HERA, se vuelve a enviar el estado nuevo (hasta 3 veces); el
    vínculo solo deja de estar pendiente si `change_seq` no se movió.
    """
    from ..routers.requests import code_of, overall_pct  # diferido: el router usa este servicio

    if not db.scalar(select(func.pg_try_advisory_xact_lock(LOCK_BASE + link_id))):
        return None
    result: bool | None = None
    max_attempts = get_settings().sync_max_push_attempts
    for _ in range(3):
        link = _fresh(db, RequestSyncLink, link_id)
        if link is None or not link.push_pending or link.push_attempts >= max_attempts:
            break
        seq = link.change_seq
        done = update(RequestSyncLink).where(RequestSyncLink.id == link_id, RequestSyncLink.change_seq == seq)
        r = _fresh(db, PrintRequest, link.request_id)
        value = (cfg.status_out or {}).get(r.status.value) if r is not None else None
        if value in (None, ""):
            db.execute(done.values(push_pending=False, push_attempts=0, last_error=None))
            continue
        values = {"status": value, "hera_status": r.status.value, "progress": r.progress_pct,
                  "overall_pct": overall_pct(r), "note": r.status_note, "hera_code": code_of(r.number),
                  "external_id": link.external_id}
        path = cfg.push_path
        try:
            path = ext_path(cfg.push_path, link.external_id)
            call = outbound.http_call(integ, cfg.push_method, path, json_body=fill(cfg.push_body, values),
                                      transport=transport.value)
        except outbound.OutboundError as exc:
            call = outbound.CallResult(False, None, 0, error=str(exc)[:300])
        res.logs.append((integ.id, call, f"{cfg.push_method} /{path.lstrip('/')}"))
        if not call.ok:
            db.execute(update(RequestSyncLink).where(RequestSyncLink.id == link_id).values(
                push_attempts=RequestSyncLink.push_attempts + 1,
                last_error=f"No se pudo enviar el estado: {call.error}"[:300]))
            result = False
            break
        db.execute(update(RequestSyncLink).where(RequestSyncLink.id == link_id).values(
            pushed_status=r.status.value, external_status=str(value)[:120], last_pushed_at=now, last_error=None))
        db.execute(done.values(push_pending=False, push_attempts=0))
        result = True
    db.commit()
    return result


def _push(db: Session, integ: Integration, cfg: RequestSyncConfig, res: RunResult, now: datetime,
          only_request: uuid.UUID | None = None) -> None:
    q = select(RequestSyncLink.id).where(RequestSyncLink.integration_id == integ.id,
                                         RequestSyncLink.push_pending.is_(True),
                                         RequestSyncLink.push_attempts < get_settings().sync_max_push_attempts)
    if only_request is not None:
        q = q.where(RequestSyncLink.request_id == only_request)
    for link_id in db.scalars(q.order_by(RequestSyncLink.id).limit(200)).all():
        ok = _push_link(db, integ, cfg, link_id, now, res)
        if ok is True:
            res.pushed += 1
        elif ok is False:
            res.push_failed += 1


def _flush_logs(db: Session, res: RunResult) -> None:
    for integ_id, call, action in res.logs:
        db.add(IntegrationDelivery(integration_id=integ_id, action=f"sync:{action}"[:80], ok=call.ok,
                                   status_code=call.status_code, duration_ms=call.duration_ms, error=call.error))


# ---------------------------------------------------------------- ejecución

def run_one(db: Session, cfg: RequestSyncConfig, *, now: datetime | None = None) -> RunResult:
    now = now or datetime.now(UTC)
    integ = cfg.integration
    res = RunResult()
    try:
        if not integ.enabled:
            res.ok = False
            res.errors.append("La conexión está desactivada")
        else:
            _pull(db, integ, cfg, res, now)
            db.commit()          # lo leído queda guardado aunque luego falle un envío
            _push(db, integ, cfg, res, now)
    except outbound.OutboundError as exc:
        res.ok = False
        res.errors.append(str(exc)[:300])
    if res.push_failed:
        res.ok = False
    cfg.last_run_at, cfg.last_ok, cfg.last_detail, cfg.last_counts = now, res.ok, res.summary(), res.counts()
    _flush_logs(db, res)
    db.commit()
    return res


def claim_due(db: Session, now: datetime) -> list[uuid.UUID]:
    """Reserva las configuraciones que toca ejecutar (evita que dos llamadas simultáneas
    del programador procesen la misma)."""
    due: list[uuid.UUID] = []
    candidates = db.scalars(select(RequestSyncConfig).join(Integration).where(
        RequestSyncConfig.enabled.is_(True), Integration.enabled.is_(True))).all()
    for cfg in candidates:
        threshold = now - timedelta(minutes=cfg.interval_minutes) + timedelta(seconds=20)
        claimed = db.execute(update(RequestSyncConfig).where(
            RequestSyncConfig.integration_id == cfg.integration_id,
            or_(RequestSyncConfig.last_run_at.is_(None), RequestSyncConfig.last_run_at <= threshold),
        ).values(last_run_at=now)).rowcount
        if claimed:
            due.append(cfg.integration_id)
    db.commit()
    return due


def run_due(db: Session, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    results = {}
    for integ_id in claim_due(db, now):
        cfg = db.get(RequestSyncConfig, integ_id)
        if cfg is None:
            continue
        try:
            r = run_one(db, cfg, now=now)
            results[cfg.integration.name] = {"ok": r.ok, **r.counts()}
        except Exception as exc:
            db.rollback()
            log.exception("Fallo en la sincronización de %s", integ_id)
            results[str(integ_id)] = {"ok": False, "error": type(exc).__name__}
    return {"ran": len(results), "results": results}


def push_request_now(request_id: uuid.UUID) -> None:
    """Envío inmediato tras un cambio en HERA (en segundo plano). Si falla, queda pendiente
    para la siguiente ejecución periódica."""
    from ..db import SessionLocal

    try:
        with SessionLocal() as db:
            link = db.scalar(select(RequestSyncLink).where(RequestSyncLink.request_id == request_id))
            if link is None or not link.push_pending:
                return
            cfg = db.get(RequestSyncConfig, link.integration_id)
            if cfg is None or not cfg.enabled or not cfg.integration.enabled:
                return
            res = RunResult()
            _push(db, cfg.integration, cfg, res, datetime.now(UTC), only_request=request_id)
            _flush_logs(db, res)
            db.commit()
    except Exception:
        log.exception("Fallo al enviar el estado de %s", request_id)
