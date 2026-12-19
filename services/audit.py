"""Audit log helper."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import AuditLog, utcnow


def log_action(
    db: Session,
    action: str,
    *,
    case_id: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    detail: str = "",
    meta: dict | None = None,
    commit: bool = True,
) -> AuditLog:
    entry = AuditLog(
        case_id=case_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=detail,
        meta=meta or {},
        created_at=utcnow(),
    )
    db.add(entry)
    if commit:
        db.commit()
    return entry


def touch_case(case, db: Session) -> None:
    """Update the case's last activity timestamp."""
    from ..models import utcnow as _now

    case.last_activity_at = _now()
    db.add(case)
