"""Sincronización de solicitudes con herramientas externas.

- Configuración, vista previa, ejecución manual y estado: solo personas con
  `integrations:manage` (nunca con clave de API).
- Ejecución periódica: POST /api/sync/run con el token del programador
  (HERA_SYNC_TOKEN). Sin token configurado, ese punto de entrada responde 503.
"""

from __future__ import annotations

import hmac
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import Actor, require
from ..models import (
    Integration,
    IntegrationKind,
    PrintRequest,
    RequestSyncConfig,
    RequestSyncLink,
)
from ..schemas import RequestSyncIn, RequestSyncOut, SyncLinkOut
from ..security import Perm
from ..services import audit, outbound
from ..services import request_sync as rs

router = APIRouter(tags=["sync"])
MANAGE = require(Perm.INTEGRATIONS_MANAGE, human_only=True)
BASE = "/api/integrations/connections/{integ_id}/request-sync"


def _integ(db: Session, integ_id: uuid.UUID) -> Integration:
    i = db.get(Integration, integ_id)
    if i is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conexión no encontrada")
    if i.kind != IntegrationKind.http_api:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La sincronización de solicitudes usa conexiones de API REST")
    return i


def _cfg(db: Session, integ_id: uuid.UUID) -> RequestSyncConfig:
    _integ(db, integ_id)
    c = db.get(RequestSyncConfig, integ_id)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esta conexión aún no sincroniza solicitudes")
    return c


def _out(db: Session, c: RequestSyncConfig) -> RequestSyncOut:
    o = RequestSyncOut.model_validate(c)
    base = select(func.count()).select_from(RequestSyncLink).where(
        RequestSyncLink.integration_id == c.integration_id)
    o.linked = db.scalar(base) or 0
    o.pending = db.scalar(base.where(RequestSyncLink.push_pending.is_(True))) or 0
    o.failing = db.scalar(base.where(RequestSyncLink.push_pending.is_(True),
                                     RequestSyncLink.push_attempts >= get_settings().sync_max_push_attempts)) or 0
    return o


def _use_transport(request: Request) -> None:
    rs.transport.value = getattr(request.app.state, "outbound_transport", None)


@router.get("/api/integrations/request-sync/catalog")
def catalog(actor: Actor = Depends(MANAGE)):
    return {"fields": rs.MAPPABLE, "placeholders": rs.PLACEHOLDERS,
            "scheduler": bool(get_settings().sync_token)}


@router.get(BASE, response_model=RequestSyncOut)
def get_config(integ_id: uuid.UUID, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    return _out(db, _cfg(db, integ_id))


@router.put(BASE, response_model=RequestSyncOut)
def put_config(integ_id: uuid.UUID, body: RequestSyncIn, actor: Actor = Depends(MANAGE),
               db: Session = Depends(get_db)):
    i = _integ(db, integ_id)
    c = db.get(RequestSyncConfig, integ_id)
    created = c is None
    if created:
        c = RequestSyncConfig(integration_id=i.id, requester_user_id=rs.service_user(db, i).id)
        db.add(c)
    data = body.model_dump()
    data["status_in"] = {k: v.value for k, v in body.status_in.items()}
    data["status_out"] = {k.value: v for k, v in body.status_out.items()}
    for k, v in data.items():
        setattr(c, k, v)
    audit.record(db, actor=actor, action="integration.sync_config", entity_type="integration", entity_id=i.id,
                 summary=f"Sincronización de solicitudes {'activada' if created else 'actualizada'} en «{i.name}» "
                         f"(cada {body.interval_minutes} min)")
    db.commit()
    return _out(db, c)


@router.delete(BASE, status_code=204)
def delete_config(integ_id: uuid.UUID, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    """Deja de sincronizar. Las solicitudes ya importadas siguen en HERA; se borran los vínculos."""
    c = _cfg(db, integ_id)
    for link in db.scalars(select(RequestSyncLink).where(RequestSyncLink.integration_id == integ_id)).all():
        db.delete(link)
    audit.record(db, actor=actor, action="integration.sync_delete", entity_type="integration",
                 entity_id=integ_id, summary=f"Sincronización de solicitudes retirada de «{c.integration.name}»")
    db.delete(c)
    db.commit()


@router.post(BASE + "/preview")
def preview(integ_id: uuid.UUID, body: RequestSyncIn, request: Request, actor: Actor = Depends(MANAGE),
            db: Session = Depends(get_db)):
    """Lee la lista real de la herramienta y muestra cómo la entendería HERA. No guarda nada."""
    i = _integ(db, integ_id)
    if not i.enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "La conexión está desactivada")
    cfg = RequestSyncConfig(integration_id=i.id, **{
        **body.model_dump(), "status_in": {k: v.value for k, v in body.status_in.items()},
        "status_out": {k.value: v for k, v in body.status_out.items()}})
    _use_transport(request)
    res = rs.RunResult()
    try:
        items = rs._read_items(i, cfg, res)
    except outbound.OutboundError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    if items is None:
        return {"ok": False, "detail": res.summary(), "total": 0, "items": [], "unmapped_status": []}
    rows, unmapped = [], set()
    for it in items:
        if not rs.passes_filter(it, cfg):
            continue
        m = rs.map_item(it, cfg)
        st = rs._status_in(cfg, m["status"])
        if m["status"] and st is None:
            unmapped.add(m["status"])
        rows.append({**{k: (str(v) if v is not None else None) for k, v in m.items()},
                     "hera_status": st.value if st else None})
    return {"ok": True, "detail": f"{len(rows)} solicitudes de impresión 3D de {len(items)} registros",
            "total": len(rows), "items": rows[:10], "unmapped_status": sorted(unmapped)[:30]}


@router.post(BASE + "/run")
def run_now(integ_id: uuid.UUID, request: Request, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    c = _cfg(db, integ_id)
    _use_transport(request)
    res = rs.run_one(db, c)
    audit.record(db, actor=actor, action="integration.sync_run", entity_type="integration", entity_id=integ_id,
                 summary=f"Sincronización manual de «{c.integration.name}»: {res.summary()}"[:300])
    db.commit()
    return {"ok": res.ok, "detail": res.summary(), "counts": res.counts(), "config": _out(db, c).model_dump(mode="json")}


@router.post(BASE + "/retry", response_model=RequestSyncOut)
def retry(integ_id: uuid.UUID, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    """Vuelve a intentar los envíos que agotaron sus reintentos."""
    c = _cfg(db, integ_id)
    for link in db.scalars(select(RequestSyncLink).where(RequestSyncLink.integration_id == integ_id,
                                                         RequestSyncLink.push_pending.is_(True))).all():
        link.push_attempts = 0
    db.commit()
    return _out(db, c)


@router.get(BASE + "/links", response_model=list[SyncLinkOut])
def links(integ_id: uuid.UUID, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    from .requests import code_of

    _cfg(db, integ_id)
    rows = db.execute(select(RequestSyncLink, PrintRequest).join(PrintRequest,
                                                                 PrintRequest.id == RequestSyncLink.request_id)
                      .where(RequestSyncLink.integration_id == integ_id)
                      .order_by(RequestSyncLink.push_pending.desc(), PrintRequest.updated_at.desc()).limit(100)).all()
    return [SyncLinkOut(request_id=r.id, code=code_of(r.number), title=r.title, status=r.status,
                        external_id=lk.external_id, external_status=lk.external_status,
                        external_requester=lk.external_requester, pushed_status=lk.pushed_status,
                        push_pending=lk.push_pending, push_attempts=lk.push_attempts, last_error=lk.last_error,
                        last_pulled_at=lk.last_pulled_at, last_pushed_at=lk.last_pushed_at) for lk, r in rows]


# ---------------------------------------------------------------- programador

@router.post("/api/sync/run")
def scheduled_run(request: Request, authorization: str | None = Header(default=None),
                  db: Session = Depends(get_db)):
    token = get_settings().sync_token
    if not token:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "El programador de sincronización no está configurado")
    given = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), token.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token del programador no válido")
    _use_transport(request)
    return {"at": datetime.now(UTC).isoformat(), **rs.run_due(db)}
