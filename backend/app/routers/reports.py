"""Informes: resumen del periodo a partir de datos registrados (nada se estima aquí
salvo los costos, que se marcan como tales)."""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..clock import local_date
from ..db import get_db
from ..deps import Actor, require
from ..models import (
    InventoryMovement,
    MaintenanceLog,
    MovementKind,
    PrintRequest,
    PrintRequestEvent,
    RequestStatus,
)
from ..security import Perm
from ..services import costs
from .maintenance import tasks_status
from .requests import STATUS_LABEL, code_of

router = APIRouter(prefix="/api/reports", tags=["reports"])
VIEW = require(Perm.REPORTS_VIEW)
S = RequestStatus
Days = Query(default=30, ge=1, le=730)


def _since(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


def _delivered_at(db: Session, ids: list) -> dict:
    if not ids:
        return {}
    return dict(db.execute(select(PrintRequestEvent.request_id, func.max(PrintRequestEvent.at))
                           .where(PrintRequestEvent.status == S.delivered, PrintRequestEvent.request_id.in_(ids))
                           .group_by(PrintRequestEvent.request_id)).all())


@router.get("/summary")
def summary(days: int = Days, actor: Actor = Depends(VIEW), db: Session = Depends(get_db)):
    since = _since(days)
    reqs = db.scalars(select(PrintRequest).where(PrintRequest.created_at >= since)
                      .options(selectinload(PrintRequest.requester), selectinload(PrintRequest.cost_spool))).all()
    delivered_in = db.scalars(select(PrintRequest).join(PrintRequestEvent, PrintRequestEvent.request_id == PrintRequest.id)
                              .where(PrintRequestEvent.status == S.delivered, PrintRequestEvent.at >= since)
                              .options(selectinload(PrintRequest.requester), selectinload(PrintRequest.cost_spool))
                              .distinct()).all()
    d_at = _delivered_at(db, [r.id for r in delivered_in])

    lead = [(d_at[r.id] - r.created_at).total_seconds() / 86400 for r in delivered_in if r.id in d_at]
    with_due = [r for r in delivered_in if r.needed_by and r.id in d_at]
    on_time = sum(1 for r in with_due if local_date(d_at[r.id]) <= r.needed_by)

    by_status = Counter(r.status.value for r in reqs)
    by_process = Counter(r.process.value for r in reqs)
    colors = Counter(r.color.strip().capitalize() for r in reqs).most_common(6)
    materials = Counter((r.material or "Sin indicar") for r in reqs).most_common(6)

    companies: dict[str, dict] = defaultdict(lambda: {"created": 0, "delivered": 0, "pieces": 0})
    for r in reqs:
        c = companies[r.requester.company or "Sin empresa"]
        c["created"] += 1
        c["pieces"] += r.quantity
    for r in delivered_in:
        companies[r.requester.company or "Sin empresa"]["delivered"] += 1
    company_rows = sorted(({"company": k, **v} for k, v in companies.items()), key=lambda x: -x["created"])[:15]

    # Serie semanal de solicitudes creadas y entregadas.
    weeks: dict[str, dict] = defaultdict(lambda: {"created": 0, "delivered": 0})
    for r in reqs:
        weeks[r.created_at.strftime("%G-S%V")]["created"] += 1
    for r in delivered_in:
        if r.id in d_at:
            weeks[d_at[r.id].strftime("%G-S%V")]["delivered"] += 1
    series = [{"week": k, **v} for k, v in sorted(weeks.items())]

    mov = dict(db.execute(select(InventoryMovement.kind, func.sum(InventoryMovement.quantity_g))
                          .where(InventoryMovement.created_at >= since).group_by(InventoryMovement.kind)).all())
    material_use = {k.value: float(-(mov.get(k) or 0)) for k in (MovementKind.consumption, MovementKind.loss, MovementKind.waste)}

    logs = db.scalars(select(MaintenanceLog).where(MaintenanceLog.done_at >= since)).all()
    tasks = tasks_status(db)

    out = {
        "days": days,
        "since": since,
        "requests": {
            "created": len(reqs), "delivered": len(delivered_in),
            "rejected": by_status.get("rejected", 0), "cancelled": by_status.get("cancelled", 0),
            "open": sum(1 for r in reqs if r.status not in (S.delivered, S.rejected, S.cancelled)),
            "pieces_delivered": sum(r.quantity for r in delivered_in),
            "avg_lead_days": round(sum(lead) / len(lead), 1) if lead else None,
            "on_time": on_time, "with_due_date": len(with_due),
            "by_status": [{"status": k, "label": STATUS_LABEL[S(k)], "count": v} for k, v in by_status.most_common()],
            "by_process": dict(by_process),
            "top_colors": [{"name": k, "count": v} for k, v in colors],
            "top_materials": [{"name": k, "count": v} for k, v in materials],
        },
        "companies": company_rows if actor.can(Perm.REQUESTS_MANAGE) else None,
        "weekly": series,
        "material_g": material_use,
        "maintenance": {
            "done": len(logs), "corrective": sum(1 for x in logs if x.kind.value == "corrective"),
            "cost": float(sum((x.cost or Decimal(0)) for x in logs)),
            "downtime_hours": float(sum((x.downtime_hours or Decimal(0)) for x in logs)),
            "overdue": sum(1 for t in tasks if t.state == "overdue"),
            "soon": sum(1 for t in tasks if t.state == "soon"),
        },
        "costs": None,
    }
    if actor.can(Perm.COSTS_MANAGE):
        cs = costs.settings(db)
        averages: costs.Averages = {}
        actual = [costs.cost_of(db, r, cs, averages).actual.total for r in delivered_in]
        known = [t for t in actual if t is not None]
        out["costs"] = {"delivered_actual_total": float(sum(known, Decimal(0))), "with_actual": len(known),
                        "without_actual": len(actual) - len(known)}
    return out


@router.get("/requests.csv")
def requests_csv(days: int = Days, actor: Actor = Depends(VIEW), db: Session = Depends(get_db)):
    """Exportación para hoja de cálculo. Empresa y puesto solo con permiso de gestión."""
    rows = db.scalars(select(PrintRequest).where(PrintRequest.created_at >= _since(days))
                      .options(selectinload(PrintRequest.requester), selectinload(PrintRequest.cost_spool),
                               selectinload(PrintRequest.project))
                      .order_by(PrintRequest.number)).all()
    private = actor.can(Perm.REQUESTS_MANAGE)
    see_costs = actor.can(Perm.COSTS_MANAGE)
    d_at = _delivered_at(db, [r.id for r in rows])
    cs = costs.settings(db) if see_costs else None
    averages: costs.Averages = {}
    buf = io.StringIO()
    w = csv.writer(buf)
    head = ["codigo", "titulo", "proceso", "estado", "cantidad", "color", "material", "prioridad", "creada", "entregada",
            "proyecto", "solicitante"]
    if private:
        head += ["empresa", "puesto", "departamento", "prioridad_interna"]
    if see_costs:
        head += ["costo_estimado", "costo_real"]
    w.writerow(head)
    for r in rows:
        row = [code_of(r.number), r.title, "laser" if r.process.value == "laser" else "3d", STATUS_LABEL[r.status],
               r.quantity, r.color, r.material or "", r.priority.value, r.created_at.isoformat(timespec="minutes"),
               d_at[r.id].isoformat(timespec="minutes") if r.id in d_at else "",
               r.project.name if r.project else "", r.requester.full_name]
        if private:
            row += [r.requester.company or "", r.requester.job_title or "", r.requester.department or "", r.internal_priority]
        if see_costs:
            c = costs.cost_of(db, r, cs, averages)
            row += [c.estimated.total if c.estimated.total is not None else "",
                    c.actual.total if c.actual.total is not None else ""]
        # Evita fórmulas al abrir en Excel (inyección CSV).
        w.writerow([f"'{v}" if isinstance(v, str) and v[:1] in "=+-@\t\r" else v for v in row])
    db.commit()
    return Response(content="﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="hera-solicitudes-{days}d.csv"'})
