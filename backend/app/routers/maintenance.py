"""Mantenimiento: tareas periódicas por máquina y registro de lo hecho.

El vencimiento se calcula por días desde el último registro (o desde que se creó la tarea).
No se usan horas de impresión: HERA aún no las lee de las máquinas.
"""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..deps import Actor, require
from ..models import MaintenanceLog, MaintenanceTask, Printer
from ..schemas import (
    MaintenanceLogIn,
    MaintenanceLogOut,
    MaintenanceTaskIn,
    MaintenanceTaskOut,
    MaintenanceTaskUpdate,
)
from ..security import Perm
from ..services import audit

router = APIRouter(prefix="/api/maintenance", tags=["maintenance"])
VIEW = require(Perm.PRINTERS_VIEW)
LOG = require(Perm.MAINTENANCE_LOG, human_only=True)
MANAGE = require(Perm.MAINTENANCE_MANAGE, human_only=True)
SOON_DAYS = 3


def _last_done(db: Session) -> dict[uuid.UUID, datetime]:
    return dict(db.execute(select(MaintenanceLog.task_id, func.max(MaintenanceLog.done_at))
                           .where(MaintenanceLog.task_id.is_not(None)).group_by(MaintenanceLog.task_id)).all())


def task_out(t: MaintenanceTask, last: datetime | None, now: datetime | None = None) -> MaintenanceTaskOut:
    now = now or datetime.now(UTC)
    base = last or t.created_at
    due = base + timedelta(days=t.interval_days)
    left = (due - now).total_seconds() / 86400
    # Días que faltan redondeados hacia arriba (tarea recién creada de 7 días = 7).
    days_left = math.ceil(left) if left >= 0 else math.floor(left)
    state = "overdue" if left < 0 else "soon" if left <= SOON_DAYS else "ok"
    return MaintenanceTaskOut(id=t.id, printer_id=t.printer_id, printer_name=t.printer.name, name=t.name,
                              instructions=t.instructions, interval_days=t.interval_days, is_active=t.is_active,
                              last_done_at=last, due_at=due, days_left=days_left, state=state)


def tasks_status(db: Session, include_inactive: bool = False) -> list[MaintenanceTaskOut]:
    stmt = select(MaintenanceTask).options(selectinload(MaintenanceTask.printer))
    if not include_inactive:
        stmt = stmt.where(MaintenanceTask.is_active.is_(True))
    last = _last_done(db)
    out = [task_out(t, last.get(t.id)) for t in db.scalars(stmt).all()]
    return sorted(out, key=lambda x: x.due_at)


def _log_out(entry: MaintenanceLog) -> MaintenanceLogOut:
    return MaintenanceLogOut(id=entry.id, printer_id=entry.printer_id, printer_name=entry.printer.name,
                             task_id=entry.task_id, task_name=entry.task.name if entry.task else None,
                             kind=entry.kind, done_at=entry.done_at, summary=entry.summary, notes=entry.notes,
                             cost=entry.cost, downtime_hours=entry.downtime_hours, by=entry.by_user.full_name)


@router.get("/tasks", response_model=list[MaintenanceTaskOut])
def list_tasks(include_inactive: bool = False, actor: Actor = Depends(VIEW), db: Session = Depends(get_db)):
    return tasks_status(db, include_inactive)


@router.post("/tasks", response_model=MaintenanceTaskOut, status_code=201)
def create_task(body: MaintenanceTaskIn, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    if db.get(Printer, body.printer_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Impresora no encontrada")
    t = MaintenanceTask(**body.model_dump())
    db.add(t)
    db.flush()
    db.refresh(t)
    audit.record(db, actor=actor, action="maintenance.task_create", entity_type="maintenance_task", entity_id=t.id,
                 summary=f"Tarea de mantenimiento «{t.name}» cada {t.interval_days} días en {t.printer.name}")
    db.commit()
    return task_out(t, None)


@router.patch("/tasks/{task_id}", response_model=MaintenanceTaskOut)
def update_task(task_id: uuid.UUID, body: MaintenanceTaskUpdate, actor: Actor = Depends(MANAGE),
                db: Session = Depends(get_db)):
    t = db.get(MaintenanceTask, task_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tarea no encontrada")
    ch = body.model_dump(exclude_unset=True)
    for k, v in ch.items():
        setattr(t, k, v)
    audit.record(db, actor=actor, action="maintenance.task_update", entity_type="maintenance_task", entity_id=t.id,
                 summary=f"Tarea «{t.name}» actualizada", data={"fields": sorted(ch)})
    db.commit()
    return task_out(t, _last_done(db).get(t.id))


@router.get("/logs", response_model=list[MaintenanceLogOut])
def list_logs(printer_id: uuid.UUID | None = None, limit: int = 100, actor: Actor = Depends(VIEW),
              db: Session = Depends(get_db)):
    stmt = select(MaintenanceLog).options(selectinload(MaintenanceLog.printer), selectinload(MaintenanceLog.task),
                                          selectinload(MaintenanceLog.by_user))
    if printer_id:
        stmt = stmt.where(MaintenanceLog.printer_id == printer_id)
    rows = db.scalars(stmt.order_by(MaintenanceLog.done_at.desc()).limit(max(1, min(limit, 500)))).all()
    return [_log_out(x) for x in rows]


@router.post("/logs", response_model=MaintenanceLogOut, status_code=201)
def create_log(body: MaintenanceLogIn, actor: Actor = Depends(LOG), db: Session = Depends(get_db)):
    if db.get(Printer, body.printer_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Impresora no encontrada")
    if body.task_id is not None:
        t = db.get(MaintenanceTask, body.task_id)
        if t is None or t.printer_id != body.printer_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "La tarea no corresponde a esa impresora")
    now = datetime.now(UTC)
    if body.done_at is not None and body.done_at > now + timedelta(minutes=5):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "La fecha no puede estar en el futuro")
    data = body.model_dump(exclude={"done_at"})
    entry = MaintenanceLog(**data, done_at=body.done_at or now, by_user_id=actor.user.id)
    db.add(entry)
    db.flush()
    db.refresh(entry)
    audit.record(db, actor=actor, action="maintenance.log", entity_type="printer", entity_id=entry.printer_id,
                 summary=f"Mantenimiento en {entry.printer.name}: {entry.summary}"[:300])
    db.commit()
    return _log_out(entry)
