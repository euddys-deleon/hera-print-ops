from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..adapters import flashforge as ff
from ..config import get_settings
from ..db import get_db
from ..deps import Actor, require
from ..models import (
    Capability,
    CapabilityState,
    ConnectionStatus,
    ConnectorType,
    OperationalStatus,
    Printer,
    PrinterCapability,
    PrinterChannel,
    Spool,
    SpoolStatus,
)
from ..schemas import ChannelAssign, ConnectionTestOut, PrinterCreate, PrinterOut, PrinterUpdate
from ..security import CredentialVault, Perm
from ..services import audit, events

router = APIRouter(prefix="/api/printers", tags=["printers"])

# Capacidades que la documentación atribuye a cada conector. Empiezan como "declaradas":
# solo pasan a "verificadas" cuando una prueba real en esa máquina tiene éxito.
DECLARED = {
    ConnectorType.flashforge_http: [
        Capability.status_read, Capability.temperature_read, Capability.file_upload,
        Capability.start_print, Capability.pause_resume, Capability.cancel,
    ],
    ConnectorType.moonraker: [
        Capability.status_read, Capability.temperature_read, Capability.file_upload,
        Capability.start_print, Capability.pause_resume, Capability.cancel,
    ],
    ConnectorType.manual: [],
}


def display_state(p: Printer) -> str:
    if p.operational_status == OperationalStatus.inactive:
        return "inactive"
    if p.operational_status == OperationalStatus.maintenance:
        return "maintenance"
    if p.connector == ConnectorType.manual:
        return "manual"
    if p.connection_status == ConnectionStatus.unknown:
        return "unverified"
    if p.connection_status != ConnectionStatus.online:
        return "offline"
    return (p.last_snapshot or {}).get("state", "unknown")


def to_out(p: Printer) -> PrinterOut:
    data = {c: getattr(p, c) for c in PrinterOut.model_fields if hasattr(p, c)}
    data.update(has_credentials=p.credentials_encrypted is not None, display_state=display_state(p))
    return PrinterOut.model_validate(data)


def _load(db: Session, printer_id: uuid.UUID) -> Printer:
    p = db.scalar(select(Printer).where(Printer.id == printer_id)
                  .options(selectinload(Printer.capabilities), selectinload(Printer.channels)))
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Impresora no encontrada")
    return p


def _sync_capabilities(p: Printer) -> None:
    wanted = list(DECLARED.get(p.connector, []))
    if p.has_camera and p.connector == ConnectorType.flashforge_http:
        wanted.append(Capability.camera_stream)
    if p.color_channels > 1:
        wanted.append(Capability.multi_material)
    existing = {c.capability: c for c in p.capabilities}
    for cap in wanted:
        if cap not in existing:
            p.capabilities.append(PrinterCapability(capability=cap, state=CapabilityState.declared))
    for cap, row in existing.items():
        if cap not in wanted:
            p.capabilities.remove(row)


def _sync_channels(p: Printer) -> None:
    have = {c.index: c for c in p.channels}
    for i in range(1, p.color_channels + 1):
        if i not in have:
            p.channels.append(PrinterChannel(index=i))
    for i, ch in have.items():
        if i > p.color_channels:
            if ch.spool_id:
                raise HTTPException(status.HTTP_409_CONFLICT, f"El canal {i} tiene una bobina asignada")
            p.channels.remove(ch)


@router.get("", response_model=list[PrinterOut])
def list_printers(include_inactive: bool = False, actor: Actor = Depends(require(Perm.PRINTERS_VIEW)),
                  db: Session = Depends(get_db)):
    stmt = select(Printer).options(selectinload(Printer.capabilities), selectinload(Printer.channels)) \
        .order_by(Printer.name)
    if not include_inactive:
        stmt = stmt.where(Printer.operational_status != OperationalStatus.inactive)
    return [to_out(p) for p in db.scalars(stmt).all()]


@router.get("/{printer_id}", response_model=PrinterOut)
def get_printer(printer_id: uuid.UUID, actor: Actor = Depends(require(Perm.PRINTERS_VIEW)),
                db: Session = Depends(get_db)):
    return to_out(_load(db, printer_id))


@router.post("", response_model=PrinterOut, status_code=201)
def create_printer(body: PrinterCreate, actor: Actor = Depends(require(Perm.PRINTERS_MANAGE)),
                   db: Session = Depends(get_db)):
    data = body.model_dump(exclude={"credentials"})
    p = Printer(**data)
    p.capabilities = []
    p.channels = []
    if p.connector == ConnectorType.manual:
        p.connection_status = ConnectionStatus.not_applicable
    if p.connector == ConnectorType.flashforge_http and not p.port:
        p.port = ff.DEFAULT_PORT
        p.protocol = p.protocol or "http"
    if body.credentials:
        p.credentials_encrypted = CredentialVault().encrypt(body.credentials.model_dump())
        p.serial_number = p.serial_number or body.credentials.serial_number
    _sync_capabilities(p)
    _sync_channels(p)
    db.add(p)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe una impresora con ese nombre") from None
    audit.record(db, actor=actor, action="printer.create", entity_type="printer", entity_id=p.id,
                 summary=f"Impresora {p.name} ({p.manufacturer} {p.model}) registrada")
    db.commit()
    return to_out(_load(db, p.id))


@router.patch("/{printer_id}", response_model=PrinterOut)
def update_printer(printer_id: uuid.UUID, body: PrinterUpdate,
                   actor: Actor = Depends(require(Perm.PRINTERS_MANAGE)), db: Session = Depends(get_db)):
    p = _load(db, printer_id)
    changes = body.model_dump(exclude_unset=True, exclude={"credentials"})
    connection_changed = any(k in changes for k in ("ip_address", "port"))
    for k, v in changes.items():
        setattr(p, k, v)
    if body.credentials:
        p.credentials_encrypted = CredentialVault().encrypt(body.credentials.model_dump())
        connection_changed = True
    if connection_changed and p.connector != ConnectorType.manual:
        # La conexión cambió: lo verificado deja de estarlo hasta una nueva prueba.
        p.connection_status = ConnectionStatus.unknown
        for c in p.capabilities:
            if c.state == CapabilityState.verified:
                c.state = CapabilityState.declared
                c.evidence = "Reiniciada por cambio de conexión"
    _sync_capabilities(p)
    _sync_channels(p)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Nombre de impresora duplicado") from None
    audit.record(db, actor=actor, action="printer.update", entity_type="printer", entity_id=p.id,
                 summary=f"Impresora {p.name} actualizada",
                 data={"fields": sorted(changes) + (["credentials"] if body.credentials else [])})
    db.commit()
    return to_out(_load(db, p.id))


@router.delete("/{printer_id}", response_model=PrinterOut)
def deactivate_printer(printer_id: uuid.UUID, actor: Actor = Depends(require(Perm.PRINTERS_MANAGE)),
                       db: Session = Depends(get_db)):
    """Desactiva (no borra) para conservar el historial."""
    p = _load(db, printer_id)
    p.operational_status = OperationalStatus.inactive
    for ch in p.channels:
        ch.spool_id = None
    audit.record(db, actor=actor, action="printer.deactivate", entity_type="printer", entity_id=p.id,
                 summary=f"Impresora {p.name} desactivada")
    db.commit()
    return to_out(_load(db, p.id))


@router.put("/{printer_id}/channels/{index}", response_model=PrinterOut)
def assign_channel(printer_id: uuid.UUID, index: int, body: ChannelAssign,
                   actor: Actor = Depends(require(Perm.INVENTORY_MANAGE)), db: Session = Depends(get_db)):
    p = _load(db, printer_id)
    ch = next((c for c in p.channels if c.index == index), None)
    if ch is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Canal inexistente")
    if body.spool_id:
        spool = db.get(Spool, body.spool_id)
        if spool is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Bobina no encontrada")
        if spool.status in (SpoolStatus.empty, SpoolStatus.archived):
            raise HTTPException(status.HTTP_409_CONFLICT, "La bobina está vacía o archivada")
        if p.compatible_materials and spool.material_type.code not in p.compatible_materials:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"{spool.material_type.code} no figura entre los materiales compatibles")
        other = db.scalar(select(PrinterChannel).where(PrinterChannel.spool_id == spool.id))
        if other and other.id != ch.id:
            raise HTTPException(status.HTTP_409_CONFLICT, "La bobina ya está asignada a otro canal")
    ch.spool_id = body.spool_id
    audit.record(db, actor=actor, action="printer.channel", entity_type="printer", entity_id=p.id,
                 summary=f"Canal {index} de {p.name}: {'bobina asignada' if body.spool_id else 'liberado'}",
                 data={"spool_id": str(body.spool_id) if body.spool_id else None})
    db.commit()
    return to_out(_load(db, p.id))


@router.post("/{printer_id}/test-connection", response_model=ConnectionTestOut)
def test_connection(printer_id: uuid.UUID, request: Request,
                    actor: Actor = Depends(require(Perm.PRINTERS_TEST)), db: Session = Depends(get_db)):
    """Prueba real de lectura (/detail). No envía órdenes a la máquina."""
    p = _load(db, printer_id)
    if p.connector != ConnectorType.flashforge_http:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Este conector no admite prueba remota todavía")
    if not p.ip_address or p.credentials_encrypted is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Faltan IP o credenciales (serie y check code)")
    creds = CredentialVault().decrypt(p.credentials_encrypted)
    now = datetime.now(UTC)
    transport = getattr(request.app.state, "printer_transport", None)
    caps = {c.capability: c for c in p.capabilities}
    previous = p.connection_status
    snapshot = None
    try:
        with ff.FlashforgeClient(p.ip_address, creds["serial_number"], creds["check_code"],
                                 port=p.port or ff.DEFAULT_PORT, timeout=get_settings().printer_timeout_s,
                                 transport=transport) as client:
            snap = client.detail()
        snapshot = snap.to_dict()
        p.connection_status = ConnectionStatus.online
        p.last_seen_at = now
        p.last_snapshot = snapshot
        p.firmware_version = snap.firmware_version or p.firmware_version
        for cap in (Capability.status_read, Capability.temperature_read):
            if cap in caps:
                caps[cap].state = CapabilityState.verified
                caps[cap].checked_at = now
                caps[cap].evidence = f"/detail respondió correctamente (firmware {snap.firmware_version or '?'})"
        ok, msg = True, f"Conectada. Estado de la máquina: {snap.raw_state or 'desconocido'}"
    except ff.AuthError as exc:
        p.connection_status, ok, msg = ConnectionStatus.auth_error, False, str(exc)
    except ff.LanModeRequired as exc:
        p.connection_status, ok, msg = ConnectionStatus.lan_mode_required, False, str(exc)
    except ff.PrinterOffline as exc:
        p.connection_status, ok, msg = ConnectionStatus.offline, False, str(exc)
    except ff.FlashforgeError as exc:
        p.connection_status, ok, msg = ConnectionStatus.error, False, str(exc)
    p.last_checked_at = now
    if not ok and Capability.status_read in caps and caps[Capability.status_read].state != CapabilityState.verified:
        caps[Capability.status_read].state = CapabilityState.failed
        caps[Capability.status_read].checked_at = now
        caps[Capability.status_read].evidence = msg[:300]
    audit.record(db, actor=actor, action="printer.test_connection", entity_type="printer", entity_id=p.id,
                 summary=f"Prueba de conexión de {p.name}: {'correcta' if ok else 'fallida'}",
                 data={"status": p.connection_status.value, "message": msg})
    db.commit()
    if previous != p.connection_status:
        events.publish("impresora.estado", {"printer_id": str(p.id), "name": p.name,
                                            "previous": previous.value, "current": p.connection_status.value,
                                            "display_state": display_state(p)})
    return ConnectionTestOut(ok=ok, connection_status=p.connection_status, message=msg, snapshot=snapshot)
