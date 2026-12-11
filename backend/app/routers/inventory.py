from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..config import get_settings
from ..db import get_db
from ..deps import Actor, require
from ..models import (
    InventoryMovement,
    MaterialReservation,
    MaterialType,
    MovementKind,
    Printer,
    ReservationStatus,
    Spool,
    SpoolStatus,
)
from ..schemas import (
    ConsumeIn,
    MaterialTypeIn,
    MaterialTypeOut,
    MovementIn,
    MovementOut,
    ReservationIn,
    ReservationOut,
    SpoolCreate,
    SpoolOut,
    SpoolUpdate,
    WeighIn,
)
from ..security import Perm
from ..services import audit, events
from ..services import inventory as inv

router = APIRouter(prefix="/api", tags=["inventory"])

MOVEMENT_LABEL = {
    MovementKind.receipt: "Entrada", MovementKind.consumption: "Consumo", MovementKind.adjustment: "Ajuste",
    MovementKind.loss: "Pérdida", MovementKind.waste: "Desperdicio", MovementKind.recovery: "Recuperación",
}


def _http(exc: inv.InventoryError) -> HTTPException:
    if isinstance(exc, inv.InsufficientMaterial):
        return HTTPException(status.HTTP_409_CONFLICT, {
            "message": str(exc), "requested_g": str(exc.requested), "available_g": str(exc.available),
            "shortfall_g": str(exc.shortfall)})
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


def spool_out(s: Spool, bal: inv.Balance) -> SpoolOut:
    threshold = s.low_stock_threshold_g if s.low_stock_threshold_g is not None else \
        Decimal(str(get_settings().low_stock_threshold_g))
    cpg = inv.cost_per_gram(s)
    return SpoolOut(
        id=s.id, code=s.code, brand=s.brand, material_type=MaterialTypeOut.model_validate(s.material_type),
        color_name=s.color_name, color_hex=s.color_hex, initial_net_weight_g=s.initial_net_weight_g,
        empty_spool_weight_g=s.empty_spool_weight_g, purchase_price=s.purchase_price, currency=s.currency,
        cost_per_g=cpg, purchased_on=s.purchased_on, supplier=s.supplier, location=s.location, status=s.status,
        compatible_printer_ids=[uuid.UUID(str(x)) for x in (s.compatible_printer_ids or [])], notes=s.notes,
        remaining_g=bal.remaining_g, reserved_g=bal.reserved_g, available_g=bal.available_g,
        remaining_value=(bal.remaining_g * cpg).quantize(Decimal("0.01")),
        low_stock_threshold_g=threshold,
        is_low=s.status not in (SpoolStatus.archived, SpoolStatus.empty) and bal.remaining_g < threshold,
        created_at=s.created_at,
    )


def _after_movement(db: Session, s: Spool, mv: InventoryMovement, before_low: bool) -> None:
    """Publica eventos tras confirmar un movimiento (nunca antes del commit)."""
    events.publish("inventario.movimiento", {
        "spool_id": str(s.id), "spool_code": s.code, "movement_id": mv.id, "kind": mv.kind.value,
        "quantity_g": str(mv.quantity_g), "reason": mv.reason})
    out = spool_out(s, inv.balances(db, [s.id])[s.id])
    if out.is_low and not before_low:
        events.publish("inventario.stock_bajo", {
            "spool_id": str(s.id), "spool_code": s.code, "material": s.material_type.code,
            "color_name": s.color_name, "remaining_g": str(out.remaining_g),
            "threshold_g": str(out.low_stock_threshold_g)})


def _is_low(db: Session, s: Spool) -> bool:
    return spool_out(s, inv.balances(db, [s.id])[s.id]).is_low


def _get_spool(db: Session, spool_id: uuid.UUID) -> Spool:
    s = db.scalar(select(Spool).where(Spool.id == spool_id).options(selectinload(Spool.material_type)))
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bobina no encontrada")
    return s


def _check_printers(db: Session, ids: list[uuid.UUID]) -> list[str]:
    if not ids:
        return []
    found = set(db.scalars(select(Printer.id).where(Printer.id.in_(ids))).all())
    missing = [str(i) for i in ids if i not in found]
    if missing:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Impresoras inexistentes: {', '.join(missing)}")
    return [str(i) for i in ids]


# ---------------------------------------------------------------- tipos de material

@router.get("/material-types", response_model=list[MaterialTypeOut])
def list_material_types(actor: Actor = Depends(require(Perm.INVENTORY_VIEW)), db: Session = Depends(get_db)):
    return db.scalars(select(MaterialType).order_by(MaterialType.code)).all()


@router.post("/material-types", response_model=MaterialTypeOut, status_code=201)
def create_material_type(body: MaterialTypeIn, actor: Actor = Depends(require(Perm.MATERIALS_MANAGE)),
                         db: Session = Depends(get_db)):
    mt = MaterialType(**body.model_dump() | {"code": body.code.upper().strip()})
    db.add(mt)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ese código de material ya existe") from None
    audit.record(db, actor=actor, action="material_type.create", entity_type="material_type",
                 entity_id=mt.id, summary=f"Material {mt.code} creado")
    db.commit()
    return mt


# ---------------------------------------------------------------- bobinas

@router.get("/spools", response_model=list[SpoolOut])
def list_spools(material: str | None = None, color: str | None = None, include_archived: bool = False,
                low_only: bool = False, actor: Actor = Depends(require(Perm.INVENTORY_VIEW)),
                db: Session = Depends(get_db)):
    stmt = select(Spool).options(selectinload(Spool.material_type)).order_by(Spool.code)
    if material:
        stmt = stmt.join(MaterialType).where(MaterialType.code == material.upper())
    if color:
        stmt = stmt.where(Spool.color_name.ilike(f"%{color}%"))
    if not include_archived:
        stmt = stmt.where(Spool.status != SpoolStatus.archived)
    spools = db.scalars(stmt).all()
    bals = inv.balances(db, [s.id for s in spools]) if spools else {}
    out = [spool_out(s, bals[s.id]) for s in spools]
    return [o for o in out if o.is_low] if low_only else out


@router.get("/spools/{spool_id}", response_model=SpoolOut)
def get_spool(spool_id: uuid.UUID, actor: Actor = Depends(require(Perm.INVENTORY_VIEW)),
              db: Session = Depends(get_db)):
    s = _get_spool(db, spool_id)
    return spool_out(s, inv.balances(db, [s.id])[s.id])


@router.post("/spools", response_model=SpoolOut, status_code=201)
def create_spool(body: SpoolCreate, actor: Actor = Depends(require(Perm.INVENTORY_MANAGE)),
                 db: Session = Depends(get_db)):
    mt = db.get(MaterialType, body.material_type_id)
    if mt is None or not mt.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Tipo de material inválido")
    data = body.model_dump()
    data["compatible_printer_ids"] = _check_printers(db, body.compatible_printer_ids)
    if data.get("color_hex"):
        data["color_hex"] = data["color_hex"].upper()
    spool = inv.create_spool(db, actor_id=actor.user.id, currency=get_settings().currency, **data)
    audit.record(db, actor=actor, action="spool.create", entity_type="spool", entity_id=spool.id,
                 summary=f"Bobina {spool.code} ({mt.code} {spool.color_name}, {spool.initial_net_weight_g} g) registrada")
    db.commit()
    return get_spool(spool.id, actor, db)


@router.patch("/spools/{spool_id}", response_model=SpoolOut)
def update_spool(spool_id: uuid.UUID, body: SpoolUpdate, actor: Actor = Depends(require(Perm.INVENTORY_MANAGE)),
                 db: Session = Depends(get_db)):
    s = _get_spool(db, spool_id)
    changes = body.model_dump(exclude_unset=True)
    if "compatible_printer_ids" in changes:
        changes["compatible_printer_ids"] = _check_printers(db, body.compatible_printer_ids or [])
    if changes.get("status") == SpoolStatus.archived:
        bal = inv.balances(db, [s.id])[s.id]
        if bal.reserved_g > 0:
            raise HTTPException(status.HTTP_409_CONFLICT, "No se puede archivar una bobina con reservas activas")
    if changes.get("color_hex"):
        changes["color_hex"] = changes["color_hex"].upper()
    for k, v in changes.items():
        setattr(s, k, v)
    audit.record(db, actor=actor, action="spool.update", entity_type="spool", entity_id=s.id,
                 summary=f"Bobina {s.code} actualizada", data={"fields": sorted(changes)})
    db.commit()
    return get_spool(s.id, actor, db)


@router.get("/spools/{spool_id}/movements", response_model=list[MovementOut])
def list_movements(spool_id: uuid.UUID, actor: Actor = Depends(require(Perm.INVENTORY_VIEW)),
                   db: Session = Depends(get_db)):
    _get_spool(db, spool_id)
    return db.scalars(select(InventoryMovement).where(InventoryMovement.spool_id == spool_id)
                      .order_by(InventoryMovement.id.desc())).all()


@router.post("/spools/{spool_id}/movements", response_model=MovementOut, status_code=201)
def add_movement(spool_id: uuid.UUID, body: MovementIn, actor: Actor = Depends(require(Perm.INVENTORY_MANAGE)),
                 db: Session = Depends(get_db)):
    s = _get_spool(db, spool_id)
    was_low = _is_low(db, s)
    try:
        mv = inv.add_movement(db, spool_id=spool_id, kind=body.kind, grams=body.grams, reason=body.reason,
                              actor_id=actor.user.id, reference_type="manual")
    except inv.InventoryError as exc:
        db.rollback()
        raise _http(exc) from None
    audit.record(db, actor=actor, action=f"inventory.{body.kind.value}", entity_type="spool", entity_id=s.id,
                 summary=f"{MOVEMENT_LABEL[body.kind]} de {abs(mv.quantity_g)} g en {s.code}"
                 + (f" ({body.reason})" if body.reason else ""), data={"movement_id": mv.id})
    db.commit()
    _after_movement(db, s, mv, was_low)
    return mv


@router.post("/spools/{spool_id}/weigh", response_model=MovementOut | None)
def weigh(spool_id: uuid.UUID, body: WeighIn, actor: Actor = Depends(require(Perm.INVENTORY_MANAGE)),
          db: Session = Depends(get_db)):
    """Conciliación por báscula: ajusta el libro al peso neto medido."""
    s = _get_spool(db, spool_id)
    if s.empty_spool_weight_g is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Registre primero el peso de la bobina vacía para poder pesar")
    net = inv.q(body.gross_weight_g - s.empty_spool_weight_g)
    if net < 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "El peso bruto es menor que el de la bobina vacía")
    bal = inv.balances(db, [s.id])[s.id]
    was_low = _is_low(db, s)
    delta = inv.q(net - bal.remaining_g)
    if delta == 0:
        return None
    try:
        mv = inv.add_movement(db, spool_id=s.id, kind=MovementKind.adjustment, grams=delta,
                              reason=body.reason or f"Pesaje: {body.gross_weight_g} g brutos, {net} g netos",
                              actor_id=actor.user.id, reference_type="weighing")
    except inv.InventoryError as exc:
        db.rollback()
        raise _http(exc) from None
    audit.record(db, actor=actor, action="inventory.weigh", entity_type="spool", entity_id=s.id,
                 summary=f"Pesaje de {s.code}: ajuste de {delta} g", data={"movement_id": mv.id})
    db.commit()
    _after_movement(db, s, mv, was_low)
    return mv


# ---------------------------------------------------------------- reservas

@router.get("/reservations", response_model=list[ReservationOut])
def list_reservations(status_: ReservationStatus | None = Query(None, alias="status"),
                      spool_id: uuid.UUID | None = None,
                      actor: Actor = Depends(require(Perm.INVENTORY_VIEW)), db: Session = Depends(get_db)):
    stmt = select(MaterialReservation).order_by(MaterialReservation.created_at.desc())
    if status_:
        stmt = stmt.where(MaterialReservation.status == status_)
    if spool_id:
        stmt = stmt.where(MaterialReservation.spool_id == spool_id)
    return db.scalars(stmt.limit(500)).all()


@router.post("/reservations", response_model=ReservationOut, status_code=201)
def create_reservation(body: ReservationIn, actor: Actor = Depends(require(Perm.INVENTORY_MANAGE)),
                       db: Session = Depends(get_db)):
    try:
        r = inv.reserve(db, spool_id=body.spool_id, grams=body.grams, actor_id=actor.user.id,
                        reference_type=body.reference_type, reference_id=body.reference_id, note=body.note)
    except inv.InventoryError as exc:
        db.rollback()
        raise _http(exc) from None
    audit.record(db, actor=actor, action="inventory.reserve", entity_type="spool", entity_id=body.spool_id,
                 summary=f"Reserva de {r.grams} g en {db.get(Spool, body.spool_id).code}",
                 data={"reservation_id": str(r.id)})
    db.commit()
    _reservation_event(r, "creada")
    return r


def _reservation_event(r: MaterialReservation, action: str) -> None:
    events.publish("inventario.reserva", {"reservation_id": str(r.id), "spool_id": str(r.spool_id),
                                          "grams": str(r.grams), "action": action, "status": r.status.value,
                                          "reference_type": r.reference_type, "reference_id": r.reference_id})


@router.post("/reservations/{reservation_id}/release", response_model=ReservationOut)
def release_reservation(reservation_id: uuid.UUID, actor: Actor = Depends(require(Perm.INVENTORY_MANAGE)),
                        db: Session = Depends(get_db)):
    try:
        r = inv.release(db, reservation_id=reservation_id)
    except inv.InventoryError as exc:
        db.rollback()
        raise _http(exc) from None
    audit.record(db, actor=actor, action="inventory.release", entity_type="spool", entity_id=r.spool_id,
                 summary=f"Reserva de {r.grams} g liberada", data={"reservation_id": str(r.id)})
    db.commit()
    _reservation_event(r, "liberada")
    return r


@router.post("/reservations/{reservation_id}/consume", response_model=MovementOut, status_code=201)
def consume_reservation(reservation_id: uuid.UUID, body: ConsumeIn,
                        actor: Actor = Depends(require(Perm.INVENTORY_MANAGE)), db: Session = Depends(get_db)):
    res = db.get(MaterialReservation, reservation_id)
    spool = _get_spool(db, res.spool_id) if res else None
    was_low = _is_low(db, spool) if spool else False
    try:
        mv = inv.consume_reservation(db, reservation_id=reservation_id, actual_grams=body.actual_grams,
                                     actor_id=actor.user.id, reason=body.reason or "Consumo conciliado")
    except inv.InventoryError as exc:
        db.rollback()
        raise _http(exc) from None
    audit.record(db, actor=actor, action="inventory.consume", entity_type="spool", entity_id=mv.spool_id,
                 summary=f"Consumo conciliado de {-mv.quantity_g} g",
                 data={"reservation_id": str(reservation_id), "movement_id": mv.id})
    db.commit()
    r = db.get(MaterialReservation, reservation_id)
    _reservation_event(r, "consumida")
    _after_movement(db, _get_spool(db, mv.spool_id), mv, was_low)
    return mv
