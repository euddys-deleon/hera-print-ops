from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..models import AuditLog


def record(db: Session, *, actor, action: str, entity_type: str, entity_id: Any = None,
           summary: str, data: dict | None = None) -> AuditLog:
    """Añade una entrada de auditoría en la misma transacción que la acción."""
    entry = AuditLog(
        user_id=actor.user.id if actor else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        summary=summary[:300],
        data=data,
        ip=getattr(actor, "ip", None),
    )
    db.add(entry)
    return entry
