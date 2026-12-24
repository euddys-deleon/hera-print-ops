"""Proyectos: agrupan solicitudes de un mismo encargo o cliente (solo gestión)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..deps import Actor, require
from ..models import CostSettings, PrintRequest, Project, RequestStatus
from ..schemas import ProjectIn, ProjectOut
from ..security import Perm
from ..services import audit, costs
from .requests import overall_pct

router = APIRouter(prefix="/api/projects", tags=["projects"])
MANAGE = require(Perm.REQUESTS_MANAGE, human_only=True)
CLOSED = (RequestStatus.delivered, RequestStatus.rejected, RequestStatus.cancelled)


def _summaries(db: Session, projects: Sequence[Project], actor: Actor) -> list[ProjectOut]:
    """Resumen de varios proyectos con una sola consulta de solicitudes."""
    by_project: dict[uuid.UUID, list[PrintRequest]] = defaultdict(list)
    if projects:
        for r in db.scalars(select(PrintRequest).where(PrintRequest.project_id.in_([p.id for p in projects]))
                            .options(selectinload(PrintRequest.cost_spool))):
            by_project[r.project_id].append(r)
    cs = costs.settings(db) if actor.can(Perm.COSTS_MANAGE) else None
    averages: costs.Averages = {}
    return [_summary(db, p, by_project[p.id], cs, averages) for p in projects]


def _one(db: Session, p: Project, actor: Actor) -> ProjectOut:
    return _summaries(db, [p], actor)[0]


def _summary(db: Session, p: Project, rows: list[PrintRequest], cs: CostSettings | None,
             averages: costs.Averages) -> ProjectOut:
    live = [r for r in rows if r.status not in (RequestStatus.rejected, RequestStatus.cancelled)]
    pcts = [overall_pct(r) or 0 for r in live]
    out = ProjectOut.model_validate(p)
    out.requests_total = len(rows)
    out.requests_open = sum(1 for r in rows if r.status not in CLOSED)
    out.progress_pct = round(sum(pcts) / len(pcts)) if pcts else None
    if cs is not None and live:
        totals = [costs.cost_of(db, r, cs, averages).estimated.total for r in live]
        known = [t for t in totals if t is not None]
        out.est_total = sum(known, Decimal(0)) if known else None
        out.est_incomplete = len(known) < len(totals)
    return out


def _get(db: Session, project_id: uuid.UUID) -> Project:
    p = db.get(Project, project_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Proyecto no encontrado")
    return p


@router.get("", response_model=list[ProjectOut])
def list_projects(actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    rows = db.scalars(select(Project).order_by(Project.status, Project.created_at.desc())).all()
    return _summaries(db, rows, actor)


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectIn, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    p = Project(**body.model_dump(), created_by=actor.user.id)
    db.add(p)
    db.flush()
    audit.record(db, actor=actor, action="project.create", entity_type="project", entity_id=p.id,
                 summary=f"Proyecto creado: {p.name}")
    db.commit()
    return _one(db, p, actor)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: uuid.UUID, actor: Actor = Depends(MANAGE), db: Session = Depends(get_db)):
    return _one(db, _get(db, project_id), actor)


@router.put("/{project_id}", response_model=ProjectOut)
def update_project(project_id: uuid.UUID, body: ProjectIn, actor: Actor = Depends(MANAGE),
                   db: Session = Depends(get_db)):
    p = _get(db, project_id)
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    audit.record(db, actor=actor, action="project.update", entity_type="project", entity_id=p.id,
                 summary=f"Proyecto actualizado: {p.name}")
    db.commit()
    return _one(db, p, actor)
