"""Inventario por bobina con libro de movimientos y reservas.

Invariantes:
- restante(bobina) = suma(movimientos.quantity_g) >= 0
- reservado(bobina) = suma(reservas activas) <= restante
- disponible = restante - reservado
Toda operación que cambia restante o reservado bloquea la fila de la bobina
(SELECT ... FOR UPDATE) para que dos operaciones concurrentes no tomen los mismos gramos.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    MOVEMENT_SIGN,
    InventoryMovement,
    MaterialReservation,
    MovementKind,
    ReservationStatus,
    Spool,
    SpoolStatus,
)

G = Decimal("0.01")


class InventoryError(Exception):
    pass


class InsufficientMaterial(InventoryError):
    def __init__(self, spool_code: str, requested: Decimal, available: Decimal):
        self.spool_code = spool_code
        self.requested = requested
        self.available = available
        self.shortfall = (requested - available).quantize(G)
        super().__init__(
            f"Material insuficiente en {spool_code}: se piden {requested} g, "
            f"disponibles {available} g, faltan {self.shortfall} g"
        )


def q(value) -> Decimal:
    return Decimal(str(value)).quantize(G, rounding=ROUND_HALF_UP)


def cost_per_gram(spool: Spool) -> Decimal:
    return (Decimal(spool.purchase_price) / Decimal(spool.initial_net_weight_g)).quantize(
        Decimal("0.000001"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Balance:
    remaining_g: Decimal
    reserved_g: Decimal

    @property
    def available_g(self) -> Decimal:
        return (self.remaining_g - self.reserved_g).quantize(G)


def balances(db: Session, spool_ids: list[uuid.UUID] | None = None) -> dict[uuid.UUID, Balance]:
    mv = select(InventoryMovement.spool_id, func.coalesce(func.sum(InventoryMovement.quantity_g), 0)) \
        .group_by(InventoryMovement.spool_id)
    rs = select(MaterialReservation.spool_id, func.coalesce(func.sum(MaterialReservation.grams), 0)) \
        .where(MaterialReservation.status == ReservationStatus.active) \
        .group_by(MaterialReservation.spool_id)
    if spool_ids is not None:
        mv = mv.where(InventoryMovement.spool_id.in_(spool_ids))
        rs = rs.where(MaterialReservation.spool_id.in_(spool_ids))
    remaining = {sid: q(v) for sid, v in db.execute(mv)}
    reserved = {sid: q(v) for sid, v in db.execute(rs)}
    ids = set(remaining) | set(reserved) | set(spool_ids or [])
    return {sid: Balance(remaining.get(sid, q(0)), reserved.get(sid, q(0))) for sid in ids}


def _lock(db: Session, spool_id: uuid.UUID) -> Spool:
    spool = db.scalar(select(Spool).where(Spool.id == spool_id).with_for_update())
    if spool is None:
        raise InventoryError("Bobina no encontrada")
    return spool


def _balance(db: Session, spool_id: uuid.UUID) -> Balance:
    return balances(db, [spool_id])[spool_id]


def next_spool_code(db: Session) -> str:
    # Bloqueo consultivo de transacción para que dos altas simultáneas no repitan código.
    db.execute(select(func.pg_advisory_xact_lock(7700001)))
    last = db.scalar(select(func.max(Spool.code)))
    n = int(last.split("-")[1]) + 1 if last else 1
    return f"SPL-{n:06d}"


def create_spool(db: Session, *, actor_id: uuid.UUID | None, **fields) -> Spool:
    spool = Spool(code=next_spool_code(db), **fields)
    db.add(spool)
    db.flush()
    db.add(InventoryMovement(
        spool_id=spool.id, kind=MovementKind.receipt, quantity_g=q(spool.initial_net_weight_g),
        unit_cost=cost_per_gram(spool), reason="Entrada de bobina", created_by=actor_id,
    ))
    db.flush()
    return spool


def add_movement(db: Session, *, spool_id: uuid.UUID, kind: MovementKind, grams, reason: str | None,
                 actor_id: uuid.UUID | None, reference_type: str | None = None,
                 reference_id: str | None = None) -> InventoryMovement:
    """Registra un movimiento. `grams` es positivo salvo en ajustes, donde lleva signo."""
    grams = q(grams)
    if grams == 0:
        raise InventoryError("La cantidad no puede ser cero")
    if kind == MovementKind.receipt:
        raise InventoryError("Las entradas se registran creando una bobina nueva")
    sign = MOVEMENT_SIGN[kind]
    if sign != 0:
        if grams < 0:
            raise InventoryError("Indique la cantidad en positivo; el tipo de movimiento define el signo")
        signed = grams * sign
    else:
        signed = grams
        if not reason:
            raise InventoryError("Un ajuste requiere motivo")

    spool = _lock(db, spool_id)
    if spool.status == SpoolStatus.archived:
        raise InventoryError("La bobina está archivada")
    bal = _balance(db, spool_id)
    new_remaining = bal.remaining_g + signed
    if new_remaining < 0:
        raise InsufficientMaterial(spool.code, -signed, bal.remaining_g)
    if signed < 0 and new_remaining < bal.reserved_g:
        raise InventoryError(
            f"El movimiento dejaría {new_remaining} g, menos que lo reservado ({bal.reserved_g} g). "
            "Libere o ajuste las reservas primero.")
    if kind == MovementKind.recovery and new_remaining > Decimal(spool.initial_net_weight_g) * 2:
        raise InventoryError("La recuperación supera un límite razonable para esta bobina")

    mv = InventoryMovement(
        spool_id=spool_id, kind=kind, quantity_g=signed, unit_cost=cost_per_gram(spool), reason=reason,
        reference_type=reference_type, reference_id=reference_id, created_by=actor_id,
    )
    db.add(mv)
    _update_status(spool, new_remaining)
    db.flush()
    return mv


def _update_status(spool: Spool, remaining: Decimal) -> None:
    if remaining <= 0:
        spool.status = SpoolStatus.empty
    elif spool.status in (SpoolStatus.sealed, SpoolStatus.empty) and remaining < Decimal(spool.initial_net_weight_g):
        spool.status = SpoolStatus.in_use


def reserve(db: Session, *, spool_id: uuid.UUID, grams, actor_id: uuid.UUID | None,
            reference_type: str | None = None, reference_id: str | None = None,
            note: str | None = None) -> MaterialReservation:
    grams = q(grams)
    if grams <= 0:
        raise InventoryError("La reserva debe ser mayor que cero")
    spool = _lock(db, spool_id)
    if spool.status in (SpoolStatus.archived, SpoolStatus.empty):
        raise InventoryError("La bobina no está disponible para reservas")
    bal = _balance(db, spool_id)
    if grams > bal.available_g:
        raise InsufficientMaterial(spool.code, grams, bal.available_g)
    r = MaterialReservation(spool_id=spool_id, grams=grams, reference_type=reference_type,
                            reference_id=reference_id, note=note, created_by=actor_id)
    db.add(r)
    db.flush()
    return r


def release(db: Session, *, reservation_id: uuid.UUID) -> MaterialReservation:
    r = db.get(MaterialReservation, reservation_id)
    if r is None:
        raise InventoryError("Reserva no encontrada")
    _lock(db, r.spool_id)
    db.refresh(r)
    if r.status != ReservationStatus.active:
        raise InventoryError("La reserva ya está cerrada")
    r.status = ReservationStatus.released
    r.closed_at = datetime.now(UTC)
    db.flush()
    return r


def consume_reservation(db: Session, *, reservation_id: uuid.UUID, actual_grams, actor_id,
                        reason: str = "Consumo conciliado") -> InventoryMovement:
    """Cierra una reserva registrando el consumo real conciliado (puede diferir del reservado)."""
    r = db.get(MaterialReservation, reservation_id)
    if r is None:
        raise InventoryError("Reserva no encontrada")
    _lock(db, r.spool_id)
    db.refresh(r)
    if r.status != ReservationStatus.active:
        raise InventoryError("La reserva ya está cerrada")
    r.status = ReservationStatus.consumed
    r.closed_at = datetime.now(UTC)
    db.flush()  # libera lo reservado antes de validar el consumo
    return add_movement(db, spool_id=r.spool_id, kind=MovementKind.consumption, grams=actual_grams,
                        reason=reason, actor_id=actor_id, reference_type=r.reference_type,
                        reference_id=r.reference_id)
