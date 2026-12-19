"""Audit log endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AuditLog
from ..services.serializers import serialize_audit
from .deps import get_case_or_404

router = APIRouter(prefix="/api", tags=["audit"])


@router.get("/cases/{case_id}/audit")
def case_audit(case_id: str, limit: int = Query(default=100, ge=1, le=500), db: Session = Depends(get_db)) -> dict[str, Any]:
    get_case_or_404(db, case_id)
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.case_id == case_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .all()
    )
    return {"entries": [serialize_audit(a) for a in rows], "total": len(rows)}


@router.get("/audit")
def global_audit(limit: int = Query(default=100, ge=1, le=500), db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
    return {"entries": [serialize_audit(a) for a in rows], "total": len(rows)}
