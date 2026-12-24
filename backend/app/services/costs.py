"""Costeo de solicitudes. Nunca inventa datos: si falta un insumo, esa parte queda vacía
y se informa en `missing`; el total solo se da cuando todas las partes existen."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import CostSettings, MaterialType, PrintRequest, RequestProcess, Spool
from ..schemas import CostBreakdown, CostOut

CENT = Decimal("0.01")
# Promedio por material ya consultado; se comparte al costear una lista completa.
Averages = dict[str, Decimal | None]


def settings(db: Session) -> CostSettings:
    s = db.get(CostSettings, 1)
    if s is None:
        s = CostSettings(id=1, machine_hour_rate=Decimal(0), laser_hour_rate=Decimal(0),
                         labor_hour_rate=Decimal(0), overhead_pct=Decimal(0))
        db.add(s)
        db.flush()
    return s


def _money(v: Decimal) -> Decimal:
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


def _material_average(db: Session, name: str) -> Decimal | None:
    price, grams = db.execute(
        select(func.sum(Spool.purchase_price), func.sum(Spool.initial_net_weight_g))
        .join(MaterialType, Spool.material_type_id == MaterialType.id)
        .where(or_(func.upper(MaterialType.code) == name, func.upper(MaterialType.name) == name))).one()
    return price / grams if price is not None and grams else None


def cost_per_gram(db: Session, r: PrintRequest, averages: Averages | None = None) -> tuple[Decimal | None, str | None]:
    """Precio por gramo de la bobina elegida o, si no hay, el promedio de las bobinas
    del mismo material (precio de compra / peso neto inicial)."""
    if r.cost_spool is not None:
        sp = r.cost_spool
        if sp.initial_net_weight_g and sp.initial_net_weight_g > 0:
            return sp.purchase_price / sp.initial_net_weight_g, f"bobina {sp.code}"
    if r.material and r.material.strip():
        name = r.material.split()[0].upper()
        averages = {} if averages is None else averages
        if name not in averages:
            averages[name] = _material_average(db, name)
        if averages[name] is not None:
            return averages[name], f"promedio de bobinas {name}"
    return None, None


def _breakdown(cpg: Decimal | None, grams, mh, lh, s: CostSettings, laser: bool) -> CostBreakdown:
    missing: list[str] = []
    rate = s.laser_hour_rate if laser else s.machine_hour_rate
    material = None
    if laser:
        pass  # la plancha de madera/acrílico no está en el inventario: no se costea aquí
    elif grams is None:
        missing.append("gramos")
    elif cpg is None:
        missing.append("precio por gramo (elija una bobina o registre bobinas de ese material)")
    else:
        material = _money(grams * cpg)
    machine = _money(mh * rate) if mh is not None else None
    if mh is None:
        missing.append("horas de máquina")
    labor = _money(lh * s.labor_hour_rate) if lh is not None else None
    if lh is None:
        missing.append("horas de trabajo")
    parts = [machine, labor] if laser else [material, machine, labor]
    overhead = total = None
    if all(p is not None for p in parts):
        sub = sum(parts, Decimal(0))
        overhead = _money(sub * s.overhead_pct / 100)
        total = sub + overhead
    return CostBreakdown(grams=grams, machine_hours=mh, labor_hours=lh, material=material, machine=machine,
                         labor=labor, overhead=overhead, total=total, missing=missing)


def cost_of(db: Session, r: PrintRequest, s: CostSettings | None = None,
            averages: Averages | None = None) -> CostOut:
    s = s or settings(db)
    laser = r.process == RequestProcess.laser
    cpg, src = cost_per_gram(db, r, averages)
    return CostOut(
        cost_per_gram=cpg.quantize(Decimal("0.0001")) if cpg is not None else None, cost_per_gram_source=src,
        cost_spool_id=r.cost_spool_id,
        estimated=_breakdown(cpg, r.est_grams, r.est_machine_hours, r.est_labor_hours, s, laser),
        actual=_breakdown(cpg, r.actual_grams, r.actual_machine_hours, r.actual_labor_hours, s, laser),
    )
