"""Solicitudes de impresión: quien pide sigue lo suyo; producción ve la cola.

Reglas:
- Un solicitante solo ve y modifica sus propias solicitudes.
- La prioridad interna, las notas internas y los datos de empresa/puesto del solicitante
  solo los ve quien tiene `requests:manage`.
- El porcentaje que ve el solicitante sale de la fase (y del avance que informa el taller
  al imprimir); no es una lectura de la impresora.
"""

from __future__ import annotations

import hashlib
import re
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..config import get_settings
from ..db import get_db
from ..deps import Actor, get_actor, require
from ..models import (
    Printer,
    PrintRequest,
    PrintRequestEvent,
    PrintRequestFile,
    Project,
    RequestProcess,
    RequestStatus,
    RequestSyncLink,
    Spool,
)
from ..schemas import (
    CostSettingsIO,
    RequestCostIn,
    ExternalRefOut,
    RequesterOut,
    RequestCreate,
    RequestEventOut,
    RequestFileOut,
    RequestInternal,
    RequestOut,
    RequestProgress,
    RequestProjectIn,
    RequestStatusChange,
)
from ..security import Perm
from ..services import audit, costs
from ..services import request_sync as rs

router = APIRouter(prefix="/api/requests", tags=["requests"])

S = RequestStatus
ACTIVE = (S.received, S.reviewing, S.approved, S.queued, S.printing, S.post_processing)
WAITING = (S.received, S.reviewing, S.approved, S.queued)
CLOSED = (S.delivered, S.rejected, S.cancelled)

PHASE_PCT = {S.received: 5, S.reviewing: 10, S.approved: 20, S.queued: 30, S.post_processing: 92,
             S.ready: 97, S.delivered: 100}

# Transiciones permitidas. Las decisiones (revisar, aprobar, rechazar) son de gestión;
# el avance de producción lo puede mover también operación.
TRANSITIONS: dict[RequestStatus, set[RequestStatus]] = {
    S.received: {S.reviewing, S.approved, S.rejected},
    S.reviewing: {S.approved, S.rejected},
    S.approved: {S.queued, S.rejected},
    S.queued: {S.printing, S.approved},
    S.printing: {S.post_processing, S.queued},
    S.post_processing: {S.ready, S.printing},
    S.ready: {S.delivered},
}
DECISIONS = {S.reviewing, S.approved, S.rejected}

STATUS_LABEL = {S.received: "Recibida", S.reviewing: "En revisión", S.approved: "Aprobada", S.queued: "En cola",
                S.printing: "Imprimiendo", S.post_processing: "Acabado", S.ready: "Lista para entregar",
                S.delivered: "Entregada", S.rejected: "Rechazada", S.cancelled: "Cancelada"}

# Tipos admitidos. Las imágenes se comprueban por su firma; el resto se descarga siempre
# como archivo (nunca se muestra en el navegador), así un HTML o SVG disfrazado no se ejecuta.
IMAGE_SIGNATURES = {"png": (b"\x89PNG\r\n\x1a\n", "image/png"), "jpg": (b"\xff\xd8\xff", "image/jpeg"),
                    "jpeg": (b"\xff\xd8\xff", "image/jpeg")}
MODEL_EXT = {"stl", "3mf", "obj", "step", "stp", "gcode", "svg", "dxf"}  # siempre como descarga
DOC_EXT = {"pdf"}


def code_of(number: int) -> str:
    return f"S-{number:04d}"


def overall_pct(r: PrintRequest) -> int | None:
    if r.status in (S.rejected, S.cancelled):
        return None
    if r.status == S.printing:
        return 35 + round(r.progress_pct * 0.55)
    return PHASE_PCT[r.status]


def _order_key():
    return (PrintRequest.internal_priority.desc(), PrintRequest.created_at.asc())


def ahead_of(db: Session, r: PrintRequest) -> int | None:
    """Solicitudes activas que van antes: las que ya están en producción y las que
    esperan con más prioridad interna o enviadas antes."""
    if r.status not in WAITING:
        return None
    in_production = db.scalar(select(func.count()).select_from(PrintRequest).where(
        PrintRequest.status.in_((S.printing, S.post_processing))))
    before = db.scalar(select(func.count()).select_from(PrintRequest).where(
        PrintRequest.status.in_(WAITING), PrintRequest.id != r.id,
        or_(PrintRequest.internal_priority > r.internal_priority,
            and_(PrintRequest.internal_priority == r.internal_priority,
                 PrintRequest.created_at < r.created_at))))
    return int(in_production or 0) + int(before or 0)


def _positions(db: Session) -> dict[uuid.UUID, int]:
    """Posición de todas las que esperan, en dos consultas (para listas)."""
    in_production = db.scalar(select(func.count()).select_from(PrintRequest).where(
        PrintRequest.status.in_((S.printing, S.post_processing)))) or 0
    waiting = db.scalars(select(PrintRequest.id).where(PrintRequest.status.in_(WAITING)).order_by(*_order_key()))
    return {rid: in_production + i for i, rid in enumerate(waiting)}


_COMPUTE = object()


def to_out(db: Session, r: PrintRequest, actor: Actor, *, ahead=_COMPUTE, cost_settings=None,
           averages: costs.Averages | None = None) -> RequestOut:
    manage = actor.can(Perm.REQUESTS_MANAGE)
    see_costs = actor.can(Perm.COSTS_MANAGE)
    staff = manage or actor.can(Perm.REQUESTS_WORK)
    return RequestOut(
        id=r.id, number=r.number, code=code_of(r.number), title=r.title, description=r.description,
        width_mm=r.width_mm, depth_mm=r.depth_mm, height_mm=r.height_mm, color=r.color, material=r.material,
        quantity=r.quantity, priority=r.priority, needed_by=r.needed_by, status=r.status,
        status_note=r.status_note, progress_pct=r.progress_pct, overall_pct=overall_pct(r),
        ahead=ahead_of(db, r) if ahead is _COMPUTE else ahead,
        printer_name=r.printer.name if r.printer else None, created_at=r.created_at, updated_at=r.updated_at,
        files=[RequestFileOut.model_validate(f) for f in r.files],
        events=[RequestEventOut.model_validate(e) for e in r.events],
        process=r.process, laser_operation=r.laser_operation,
        project_id=r.project_id if staff else None,
        project_name=r.project.name if staff and r.project else None,
        cost=costs.cost_of(db, r, cost_settings, averages) if see_costs else None,
        requester_name=r.requester.full_name if staff else None,
        requester=RequesterOut.model_validate(r.requester) if manage else None,
        internal_priority=r.internal_priority if manage else None,
        internal_notes=r.internal_notes if manage else None,
        is_mine=r.requester_id == actor.user.id,
    )


def _opts():
    return (selectinload(PrintRequest.files), selectinload(PrintRequest.events),
            selectinload(PrintRequest.requester), selectinload(PrintRequest.printer),
            selectinload(PrintRequest.project), selectinload(PrintRequest.cost_spool))


def _load(db: Session, request_id: uuid.UUID, *, lock: bool = False) -> PrintRequest:
    """`lock=True` antes de cambiar la fase: dos personas a la vez no pisan la misma transición."""
    stmt = select(PrintRequest).where(PrintRequest.id == request_id).options(*_opts())
    if lock:
        stmt = stmt.with_for_update(of=PrintRequest).execution_options(populate_existing=True)
    r = db.scalar(stmt)
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Solicitud no encontrada")
    return r


def _visible(db: Session, request_id: uuid.UUID, actor: Actor) -> PrintRequest:
    r = _load(db, request_id)
    staff = actor.can(Perm.REQUESTS_MANAGE) or actor.can(Perm.REQUESTS_WORK)
    if not staff and r.requester_id != actor.user.id:
        # 404 y no 403: no se confirma que exista una solicitud ajena.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Solicitud no encontrada")
    return r


def _require_any(*perms: str):
    def checker(actor: Actor = Depends(get_actor)) -> Actor:
        if not any(actor.can(p) for p in perms):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Permiso insuficiente")
        return actor
    return checker


CREATE = require(Perm.REQUESTS_CREATE, human_only=True)
STAFF = _require_any(Perm.REQUESTS_WORK, Perm.REQUESTS_MANAGE)
MANAGE = require(Perm.REQUESTS_MANAGE, human_only=True)


# ---------------------------------------------------------------- solicitante

@router.post("", response_model=RequestOut, status_code=201)
def create_request(body: RequestCreate, actor: Actor = Depends(CREATE), db: Session = Depends(get_db)):
    r = PrintRequest(requester_id=actor.user.id, **body.model_dump())
    db.add(r)
    db.flush()
    db.add(PrintRequestEvent(request_id=r.id, status=S.received, note=None, by_user_id=actor.user.id))
    db.flush()
    db.refresh(r)
    audit.record(db, actor=actor, action="request.create", entity_type="print_request", entity_id=r.id,
                 summary=f"Solicitud {code_of(r.number)}: {r.title[:120]}")
    db.commit()
    return to_out(db, _load(db, r.id), actor)


@router.get("", response_model=list[RequestOut])
def my_requests(actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    if not actor.can(Perm.REQUESTS_CREATE):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Permiso insuficiente")
    rows = db.scalars(select(PrintRequest).where(PrintRequest.requester_id == actor.user.id).options(*_opts())
                      .order_by(PrintRequest.created_at.desc())).all()
    pos = _positions(db) if rows else {}
    cs = costs.settings(db) if actor.can(Perm.COSTS_MANAGE) else None
    averages: costs.Averages = {}
    return [to_out(db, r, actor, ahead=pos.get(r.id), cost_settings=cs, averages=averages) for r in rows]


CLOSED_LIMIT = 200


@router.get("/queue", response_model=list[RequestOut])
def queue(include_closed: bool = False, process: RequestProcess | None = None,
          project_id: uuid.UUID | None = None, actor: Actor = Depends(STAFF), db: Session = Depends(get_db)):
    """Cola de producción en el orden real de trabajo (posición calculada sobre toda la cola).
    Con `include_closed` añade al final las últimas cerradas."""
    rows = db.scalars(select(PrintRequest).options(*_opts()).where(PrintRequest.status.not_in(CLOSED))
                      .order_by(*_order_key())).all()
    cs = costs.settings(db) if actor.can(Perm.COSTS_MANAGE) else None
    # Posición calculada en memoria sobre la misma lista (evita una consulta por fila).
    in_prod = sum(1 for r in rows if r.status in (S.printing, S.post_processing))
    averages: costs.Averages = {}
    out, waiting_seen = [], 0
    for r in rows:
        ahead: int | None = None
        if r.status in WAITING:
            ahead = in_prod + waiting_seen
            waiting_seen += 1
        if (process is None or r.process == process) and (project_id is None or r.project_id == project_id):
            out.append(to_out(db, r, actor, ahead=ahead, cost_settings=cs, averages=averages))
    if include_closed:
        stmt = select(PrintRequest).options(*_opts()).where(PrintRequest.status.in_(CLOSED))
        if process is not None:
            stmt = stmt.where(PrintRequest.process == process)
        if project_id is not None:
            stmt = stmt.where(PrintRequest.project_id == project_id)
        closed = db.scalars(stmt.order_by(PrintRequest.updated_at.desc()).limit(CLOSED_LIMIT)).all()
        out += [to_out(db, r, actor, ahead=None, cost_settings=cs, averages=averages) for r in closed]
    return out


COSTS = require(Perm.COSTS_MANAGE, human_only=True)


@router.get("/cost-settings", response_model=CostSettingsIO)
def get_cost_settings(actor: Actor = Depends(COSTS), db: Session = Depends(get_db)):
    s = costs.settings(db)
    db.commit()
    return CostSettingsIO.model_validate(s)


@router.put("/cost-settings", response_model=CostSettingsIO)
def put_cost_settings(body: CostSettingsIO, actor: Actor = Depends(COSTS), db: Session = Depends(get_db)):
    s = costs.settings(db)
    before = CostSettingsIO.model_validate(s).model_dump(mode="json")
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    audit.record(db, actor=actor, action="costs.settings", entity_type="cost_settings", entity_id=1,
                 summary="Tarifas de costeo actualizadas", data={"before": before, "after": body.model_dump(mode="json")})
    db.commit()
    return CostSettingsIO.model_validate(s)


@router.get("/{request_id}", response_model=RequestOut)
def get_request(request_id: uuid.UUID, actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    out = to_out(db, _visible(db, request_id, actor), actor)
    if actor.can(Perm.REQUESTS_MANAGE):
        link = db.scalar(select(RequestSyncLink).where(RequestSyncLink.request_id == request_id))
        if link is not None:
            out.external = ExternalRefOut(integration_name=link.integration.name, external_id=link.external_id,
                                          external_requester=link.external_requester,
                                          push_pending=link.push_pending, last_error=link.last_error)
    return out


def _sync(db: Session, request: Request, bg: BackgroundTasks, request_id: uuid.UUID) -> None:
    """Si la solicitud viene de una herramienta conectada, deja su estado pendiente de envío
    y lo intenta enviar al terminar la respuesta (si falla, lo reintenta el programador)."""
    if rs.mark_changed(db, request_id):
        rs.transport.value = getattr(request.app.state, "outbound_transport", None)
        bg.add_task(rs.push_request_now, request_id)


@router.post("/{request_id}/cancel", response_model=RequestOut)
def cancel_request(request_id: uuid.UUID, request: Request, bg: BackgroundTasks, actor: Actor = Depends(CREATE),
                   db: Session = Depends(get_db)):
    r = _load(db, request_id, lock=True)
    if r.requester_id != actor.user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Solicitud no encontrada")
    if r.status not in WAITING:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Ya está en producción o cerrada; hable con el taller para detenerla")
    r.status = S.cancelled
    db.add(PrintRequestEvent(request_id=r.id, status=S.cancelled, note="Cancelada por quien la pidió",
                             by_user_id=actor.user.id))
    audit.record(db, actor=actor, action="request.cancel", entity_type="print_request", entity_id=r.id,
                 summary=f"Solicitud {code_of(r.number)} cancelada por el solicitante")
    _sync(db, request, bg, r.id)
    db.commit()
    return to_out(db, _load(db, r.id), actor)


# ---------------------------------------------------------------- adjuntos

_SAFE_NAME = re.compile(r"[^\w.\- ()]+", re.UNICODE)


def _classify(filename: str, data: bytes) -> tuple[str, str]:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in IMAGE_SIGNATURES:
        sig, ctype = IMAGE_SIGNATURES[ext]
        if not data.startswith(sig):
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "La imagen no es un PNG o JPG válido")
        return "image", ctype
    if ext == "webp":
        if not (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "La imagen no es un WEBP válido")
        return "image", "image/webp"
    if ext in DOC_EXT:
        if not data.startswith(b"%PDF"):
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "El archivo no es un PDF válido")
        return "document", "application/pdf"
    if ext in MODEL_EXT:
        return "model", "application/octet-stream"
    raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                        "Tipo no admitido. Use PNG, JPG, WEBP, PDF, STL, 3MF, OBJ, STEP, GCODE, SVG o DXF")


@router.post("/{request_id}/files", response_model=RequestFileOut, status_code=201)
async def upload_file(request_id: uuid.UUID, filename: str, request: Request,
                      actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    """Sube un adjunto como cuerpo binario (`?filename=`). Un archivo por petición."""
    settings = get_settings()
    r = _visible(db, request_id, actor)
    manage = actor.can(Perm.REQUESTS_MANAGE)
    if not manage and (r.requester_id != actor.user.id or r.status not in (S.received, S.reviewing)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Solo se pueden añadir archivos mientras se revisa")
    if len(r.files) >= settings.request_max_files:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Máximo {settings.request_max_files} archivos por solicitud")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > settings.request_file_max_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, _too_big(settings.request_file_max_bytes))
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > settings.request_file_max_bytes:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, _too_big(settings.request_file_max_bytes))
    if not data:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "El archivo está vacío")
    name = _SAFE_NAME.sub("_", filename.replace("\\", "/").rsplit("/", 1)[-1]).strip()[:200] or "archivo"
    kind, ctype = _classify(name, bytes(data))
    f = PrintRequestFile(request_id=r.id, filename=name, kind=kind, content_type=ctype, size=len(data),
                         sha256=hashlib.sha256(data).hexdigest(), data=bytes(data), uploaded_by=actor.user.id)
    db.add(f)
    audit.record(db, actor=actor, action="request.file_add", entity_type="print_request", entity_id=r.id,
                 summary=f"Archivo {name} añadido a {code_of(r.number)}", data={"size": len(data)})
    db.commit()
    db.refresh(f, ["created_at"])
    return RequestFileOut.model_validate(f)


def _too_big(limit: int) -> str:
    return f"El archivo supera {limit / 1_000_000:.0f} MB. Comprímalo o envíe un enlace en la descripción"


@router.get("/{request_id}/files/{file_id}")
def download_file(request_id: uuid.UUID, file_id: uuid.UUID, actor: Actor = Depends(get_actor),
                  db: Session = Depends(get_db)):
    r = _visible(db, request_id, actor)
    f = next((x for x in r.files if x.id == file_id), None)
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Archivo no encontrado")
    inline = f.kind == "image"
    ascii_name = f.filename.encode("ascii", "replace").decode().replace('"', "_")
    return Response(content=f.data, media_type=f.content_type, headers={
        "Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{ascii_name}"',
        "Content-Security-Policy": "default-src 'none'; img-src 'self'; sandbox",
        "Cache-Control": "private, max-age=300",
    })


@router.delete("/{request_id}/files/{file_id}", status_code=204)
def delete_file(request_id: uuid.UUID, file_id: uuid.UUID, actor: Actor = Depends(get_actor),
                db: Session = Depends(get_db)):
    r = _visible(db, request_id, actor)
    if not actor.can(Perm.REQUESTS_MANAGE) and (r.requester_id != actor.user.id or r.status != S.received):
        raise HTTPException(status.HTTP_409_CONFLICT, "Solo se pueden quitar archivos antes de la revisión")
    f = next((x for x in r.files if x.id == file_id), None)
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Archivo no encontrado")
    r.files.remove(f)
    audit.record(db, actor=actor, action="request.file_remove", entity_type="print_request", entity_id=r.id,
                 summary=f"Archivo {f.filename} quitado de {code_of(r.number)}")
    db.commit()


# ---------------------------------------------------------------- producción

@router.post("/{request_id}/status", response_model=RequestOut)
def change_status(request_id: uuid.UUID, body: RequestStatusChange, request: Request, bg: BackgroundTasks,
                  actor: Actor = Depends(STAFF), db: Session = Depends(get_db)):
    r = _load(db, request_id, lock=True)
    if body.status not in TRANSITIONS.get(r.status, set()):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"No se puede pasar de «{STATUS_LABEL[r.status]}» a «{STATUS_LABEL[body.status]}»")
    if body.status in DECISIONS and not actor.can(Perm.REQUESTS_MANAGE):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Aprobar o rechazar corresponde a producción/administración")
    if body.status == S.rejected and not (body.note and body.note.strip()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Indique el motivo del rechazo")
    if body.printer_id is not None:
        if db.get(Printer, body.printer_id) is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Impresora no encontrada")
        r.printer_id = body.printer_id
    before = r.status
    r.status = body.status
    if body.status == S.printing:
        r.progress_pct = body.progress_pct if body.progress_pct is not None else (
            r.progress_pct if before == S.post_processing else 0)
    elif body.status in (S.post_processing, S.ready, S.delivered):
        r.progress_pct = 100
    elif body.status in (S.queued, S.approved):
        r.progress_pct = 0
    note = body.note.strip() if body.note and body.note.strip() else None
    r.status_note = note
    db.add(PrintRequestEvent(request_id=r.id, status=body.status, note=note, by_user_id=actor.user.id))
    audit.record(db, actor=actor, action="request.status", entity_type="print_request", entity_id=r.id,
                 summary=f"{code_of(r.number)}: {STATUS_LABEL[before]} → {STATUS_LABEL[body.status]}",
                 data={"from": before.value, "to": body.status.value})
    _sync(db, request, bg, r.id)
    db.commit()
    return to_out(db, _load(db, r.id), actor)


@router.post("/{request_id}/progress", response_model=RequestOut)
def set_progress(request_id: uuid.UUID, body: RequestProgress, request: Request, bg: BackgroundTasks,
                 actor: Actor = Depends(STAFF), db: Session = Depends(get_db)):
    """Avance de la impresión que informa el taller (no se lee de la impresora)."""
    r = _load(db, request_id, lock=True)
    if r.status != S.printing:
        raise HTTPException(status.HTTP_409_CONFLICT, "Solo se informa avance mientras se imprime")
    r.progress_pct = body.progress_pct
    audit.record(db, actor=actor, action="request.progress", entity_type="print_request", entity_id=r.id,
                 summary=f"{code_of(r.number)}: avance {body.progress_pct}%")
    _sync(db, request, bg, r.id)
    db.commit()
    return to_out(db, _load(db, r.id), actor)


@router.patch("/{request_id}/internal", response_model=RequestOut)
def set_internal(request_id: uuid.UUID, body: RequestInternal, actor: Actor = Depends(MANAGE),
                 db: Session = Depends(get_db)):
    """Prioridad y notas privadas: el solicitante nunca las ve."""
    r = _load(db, request_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        if k == "internal_priority" and v is None:
            v = 0
        setattr(r, k, v)
    audit.record(db, actor=actor, action="request.internal", entity_type="print_request", entity_id=r.id,
                 summary=f"{code_of(r.number)}: datos internos actualizados", data={"fields": sorted(changes)})
    db.commit()
    return to_out(db, _load(db, r.id), actor)


@router.patch("/{request_id}/cost", response_model=RequestOut)
def set_cost(request_id: uuid.UUID, body: RequestCostIn, actor: Actor = Depends(COSTS), db: Session = Depends(get_db)):
    """Datos para el costeo: lo estimado al aprobar y lo real al terminar."""
    r = _load(db, request_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("cost_spool_id") is not None and db.get(Spool, changes["cost_spool_id"]) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Bobina no encontrada")
    for k, v in changes.items():
        setattr(r, k, v)
    audit.record(db, actor=actor, action="request.cost", entity_type="print_request", entity_id=r.id,
                 summary=f"{code_of(r.number)}: datos de costo actualizados", data={"fields": sorted(changes)})
    db.commit()
    db.expire_all()
    return to_out(db, _load(db, r.id), actor)


@router.patch("/{request_id}/project", response_model=RequestOut)
def set_project(request_id: uuid.UUID, body: RequestProjectIn, actor: Actor = Depends(MANAGE),
                db: Session = Depends(get_db)):
    r = _load(db, request_id)
    if body.project_id is not None and db.get(Project, body.project_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Proyecto no encontrado")
    r.project_id = body.project_id
    audit.record(db, actor=actor, action="request.project", entity_type="print_request", entity_id=r.id,
                 summary=f"{code_of(r.number)}: proyecto {'asignado' if body.project_id else 'quitado'}")
    db.commit()
    db.expire_all()
    return to_out(db, _load(db, r.id), actor)
