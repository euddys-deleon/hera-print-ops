"""Fecha del taller. La base guarda UTC; las fechas que ve o elige una persona
(«para cuándo lo necesita», entregado a tiempo) se comparan en la zona del departamento."""

from __future__ import annotations

from datetime import UTC, date, datetime, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .config import get_settings


def local_tz() -> tzinfo:
    try:
        return ZoneInfo(get_settings().timezone)
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def local_date(at: datetime | None = None) -> date:
    return (at or datetime.now(UTC)).astimezone(local_tz()).date()
