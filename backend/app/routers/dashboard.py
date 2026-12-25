"""Indicadores del dashboard. Solo datos reales de la base; lo que quien consulta no puede
ver se informa como no disponible, nunca como cero inventado."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..clock import local_date
from ..db import get_db
from ..config import get_settings
from ..deps import Actor, require
from ..models import (
    AuditLog,
    InventoryMovement,
    MaterialType,
    MovementKind,
    Printer,
    PrintRequest,
    RequestStatus,
    Spool,
    SpoolStatus,
)
from ..schemas import AuditOut
from ..security import Perm
from ..services import inventory as inv
from .inventory import spool_out
from .printers import display_state

router = APIRouter(prefix="/api", tags=["dashboard"])

# Lo que cualquiera con acceso al panel puede ver de la bitácora: lo que pasa con máquinas y
# material. Cuentas, claves, conexiones, tarifas y proyectos exigen `audit:view`.
SHOP_ENTITIES = ("printer", "spool", "material_type", "maintenance_task")
# Entrar y salir no es actividad del taller; sigue completo en GET /api/audit.
SESSION_ACTIONS = ("auth.login", "auth.logout")
S = RequestStatus
TO_DECIDE = (S.received, S.reviewing)
QUEUED = (S.approved, S.queued)
IN_PRODUCTION = (S.printing, S.post_processing)


def _activity(db: Session, actor: Actor) -> list[AuditLog]:
    stmt = select(AuditLog).where(AuditLog.action.not_in(SESSION_ACTIONS))
    if not actor.can(Perm.AUDIT_VIEW):
        entities = SHOP_ENTITIES
        if actor.can(Perm.REQUESTS_WORK):
            entities += ("print_request",)
        # El costo de una solicitud es privado aunque la solicitud no lo sea.
        stmt = stmt.where(AuditLog.entity_type.in_(entities), AuditLog.action.not_in(("request.cost", "request.internal")))
    return list(db.scalars(stmt.order_by(AuditLog.id.desc()).limit(12)))


def _queue(db: Session, actor: Actor) -> dict:
    """Estado real de la cola, para quien trabaja con ella."""
    if not (actor.can(Perm.REQUESTS_WORK) or actor.can(Perm.REQUESTS_MANAGE)):
        return {"available": False, "reason": "La cola la ve el equipo de producción"}
    n = dict(db.execute(select(PrintRequest.status, func.count()).group_by(PrintRequest.status)).all())
    late = db.scalar(select(func.count()).select_from(PrintRequest).where(
        PrintRequest.needed_by < local_date(), PrintRequest.status.in_((*TO_DECIDE, *QUEUED, *IN_PRODUCTION))))
    running = db.scalars(select(PrintRequest).where(PrintRequest.status.in_(IN_PRODUCTION))
                         .options(selectinload(PrintRequest.printer))
                         .order_by(PrintRequest.internal_priority.desc(), PrintRequest.created_at).limit(6)).all()
    return {
        "available": True,
        "to_decide": sum(n.get(s, 0) for s in TO_DECIDE), "queued": sum(n.get(s, 0) for s in QUEUED),
        "in_production": sum(n.get(s, 0) for s in IN_PRODUCTION), "ready": n.get(S.ready, 0), "late": late or 0,
        "running": [{"id": str(r.id), "code": f"S-{r.number:04d}", "title": r.title, "status": r.status.value,
                     "process": r.process.value, "progress_pct": r.progress_pct,
                     "printer_name": r.printer.name if r.printer else None} for r in running],
    }


def _money(x: Decimal) -> str:
    return str(Decimal(x).quantize(Decimal("0.01")))


@router.get("/dashboard")
def dashboard(actor: Actor = Depends(require(Perm.DASHBOARD_VIEW)), db: Session = Depends(get_db)):
    now = datetime.now(UTC)

    printers = db.scalars(select(Printer)).all()
    by_state: dict[str, int] = defaultdict(int)
    for p in printers:
        by_state[display_state(p)] += 1
    active_total = sum(v for k, v in by_state.items() if k != "inactive")

    spools = db.scalars(select(Spool).options(selectinload(Spool.material_type))
                        .where(Spool.status != SpoolStatus.archived)).all()
    bals = inv.balances(db, [s.id for s in spools]) if spools else {}
    outs = [spool_out(s, bals[s.id]) for s in spools]

    by_material: dict[str, dict] = {}
    by_color: dict[str, dict] = {}
    totals = {"remaining_g": Decimal(0), "reserved_g": Decimal(0), "available_g": Decimal(0), "value": Decimal(0)}
    for o in outs:
        m = by_material.setdefault(o.material_type.code, {"code": o.material_type.code, "remaining_g": Decimal(0),
                                                          "spools": 0, "min_stock_g": o.material_type.min_stock_g})
        m["remaining_g"] += o.remaining_g
        m["spools"] += 1 if o.remaining_g > 0 else 0
        key = f"{o.material_type.code}|{o.color_name.lower()}"
        c = by_color.setdefault(key, {"material": o.material_type.code, "color_name": o.color_name,
                                      "color_hex": o.color_hex, "remaining_g": Decimal(0)})
        c["remaining_g"] += o.remaining_g
        totals["remaining_g"] += o.remaining_g
        totals["reserved_g"] += o.reserved_g
        totals["available_g"] += o.available_g
        totals["value"] += o.remaining_value
    for m in by_material.values():
        m["below_minimum"] = m["min_stock_g"] is not None and m["remaining_g"] < m["min_stock_g"]

    since = now - timedelta(days=30)
    cost_rows = db.execute(
        select(InventoryMovement.kind, func.sum(-InventoryMovement.quantity_g * InventoryMovement.unit_cost),
               func.sum(-InventoryMovement.quantity_g))
        .where(InventoryMovement.created_at >= since,
               InventoryMovement.kind.in_([MovementKind.consumption, MovementKind.loss, MovementKind.waste]))
        .group_by(InventoryMovement.kind)).all()
    cost = {k.value: {"grams": str(Decimal(g).quantize(Decimal('0.01'))), "cost": _money(c)} for k, c, g in cost_rows}

    activity = _activity(db, actor)
    movements = db.execute(
        select(InventoryMovement, Spool.code).join(Spool).order_by(InventoryMovement.id.desc()).limit(10)).all()

    return {
        "generated_at": now.isoformat(),
        "printers": {"registered": active_total, "by_state": dict(by_state),
                     "unverified_note": "Una impresora sin prueba de conexión no se cuenta como disponible"},
        "requests": _queue(db, actor),
        "materials": {
            "spools_active": sum(1 for o in outs if o.remaining_g > 0),
            "remaining_g": str(totals["remaining_g"]),
            "reserved_g": str(totals["reserved_g"]),
            "available_g": str(totals["available_g"]),
            "by_material": [{**m, "remaining_g": str(m["remaining_g"]),
                             "min_stock_g": str(m["min_stock_g"]) if m["min_stock_g"] is not None else None}
                            for m in sorted(by_material.values(), key=lambda m: -m["remaining_g"])],
            "by_color": [{**c, "remaining_g": str(c["remaining_g"])}
                         for c in sorted(by_color.values(), key=lambda c: -c["remaining_g"])],
            "low_spools": [{"id": str(o.id), "code": o.code, "material": o.material_type.code,
                            "color_name": o.color_name, "color_hex": o.color_hex, "remaining_g": str(o.remaining_g),
                            "threshold_g": str(o.low_stock_threshold_g)} for o in outs if o.is_low],
            "material_types": db.scalar(select(func.count()).select_from(MaterialType)),
        },
        "economics": {
            "currency": spools[0].currency if spools else get_settings().currency,
            "inventory_value": _money(totals["value"]),
            "last_30_days": cost,
        },
        "activity": [AuditOut.model_validate(a).model_dump(mode="json") for a in activity],
        "recent_movements": [{"id": m.id, "spool_code": code, "kind": m.kind.value, "quantity_g": str(m.quantity_g),
                              "reason": m.reason, "created_at": m.created_at.isoformat()} for m, code in movements],
    }


@router.get("/audit", response_model=list[AuditOut])
def audit_log(limit: int = 100, entity_type: str | None = None,
              actor: Actor = Depends(require(Perm.AUDIT_VIEW)), db: Session = Depends(get_db)):
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(max(limit, 1), 500))
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    return db.scalars(stmt).all()
