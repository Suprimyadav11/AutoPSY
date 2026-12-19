"""Case management, dashboard and demo-case endpoints."""
from __future__ import annotations

import shutil
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import (
    AuditLog,
    Case,
    Contradiction,
    Entity,
    EvidenceFile,
    QueryRecord,
    TimelineEvent,
    new_id,
    utcnow,
)
from ..schemas import CaseCreate, CaseUpdate, DemoCaseCreate
from ..services.analysis import run_case_analysis
from ..services.audit import log_action, touch_case
from ..services.demo import create_demo_case
from ..services.indexing import delete_case_index, invalidate_bm25
from ..services.serializers import serialize_audit, serialize_case
from .deps import get_case_or_404

router = APIRouter(prefix="/api", tags=["cases"])


def _counts_by_case(db: Session, model, key: str = "case_id") -> dict[str, int]:
    col = getattr(model, key)
    rows = db.query(col, func.count()).group_by(col).all()
    return {r[0]: r[1] for r in rows if r[0]}


def serialize_case_with_counts(db: Session, case: Case) -> dict[str, Any]:
    file_count = db.query(func.count(EvidenceFile.id)).filter(EvidenceFile.case_id == case.id).scalar() or 0
    query_count = db.query(func.count(QueryRecord.id)).filter(QueryRecord.case_id == case.id).scalar() or 0
    return serialize_case(case, file_count=int(file_count), query_count=int(query_count))


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)) -> dict[str, Any]:
    cases = db.query(Case).order_by(Case.last_activity_at.desc()).all()
    files = db.query(EvidenceFile).all()
    queries = db.query(QueryRecord).all()
    recent = [serialize_case_with_counts(db, c) for c in cases[:6]]
    total_size = sum(f.size_bytes or 0 for f in files)
    return {
        "case_count": len(cases),
        "file_count": len(files),
        "verified_files": sum(1 for f in files if f.status == "verified"),
        "processing_files": sum(1 for f in files if f.status == "processing"),
        "issue_files": sum(1 for f in files if f.status in ("error", "tampered")),
        "storage_bytes": total_size,
        "queries_total": len(queries),
        "queries_answered": sum(1 for q in queries if q.status == "answered"),
        "queries_abstained": sum(1 for q in queries if q.status != "answered"),
        "recent_cases": recent,
        "recent_activity": [serialize_audit(a) for a in db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(8).all()],
    }


@router.get("/cases")
def list_cases(search: str | None = None, status: str | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    q = db.query(Case)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter(Case.name.ilike(like) | Case.description.ilike(like))
    if status and status.lower() not in ("all", "all status", "all statuses"):
        q = q.filter(func.lower(Case.status) == status.lower())
    cases = q.order_by(Case.last_activity_at.desc()).all()
    file_counts = _counts_by_case(db, EvidenceFile)
    query_counts = _counts_by_case(db, QueryRecord)
    items = [
        serialize_case(c, file_count=file_counts.get(c.id, 0), query_count=query_counts.get(c.id, 0)) for c in cases
    ]
    return {"cases": items, "total": len(items)}


@router.post("/cases", status_code=201)
def create_case(payload: CaseCreate, db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Case name is required")
    case = Case(
        id=new_id(),
        name=name,
        description=(payload.description or "").strip(),
        status=payload.status or "In Progress",
        created_by=(payload.created_by or settings.default_investigator).strip() or settings.default_investigator,
        incident_date=(payload.incident_date or None),
        created_at=utcnow(),
        updated_at=utcnow(),
        last_activity_at=utcnow(),
    )
    db.add(case)
    db.flush()
    log_action(
        db,
        "case_created",
        case_id=case.id,
        entity_type="case",
        entity_id=case.id,
        detail=f"Case '{case.name}' created.",
        meta={"name": case.name},
        commit=False,
    )
    db.commit()
    db.refresh(case)
    return serialize_case_with_counts(db, case)


@router.post("/cases/demo", status_code=201)
def create_demo(payload: DemoCaseCreate | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    name = (payload.name if payload else None) or None
    if name:
        name = name.strip() or None
    case = create_demo_case(db, name=name)
    return serialize_case_with_counts(db, case)


@router.get("/cases/{case_id}")
def get_case(case_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    case = get_case_or_404(db, case_id)
    data = serialize_case_with_counts(db, case)
    files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case.id).all()
    data["stats"] = {
        "files_total": len(files),
        "verified": sum(1 for f in files if f.status == "verified"),
        "processing": sum(1 for f in files if f.status == "processing"),
        "issues": sum(1 for f in files if f.status in ("error", "tampered")),
        "queries": int(db.query(func.count(QueryRecord.id)).filter(QueryRecord.case_id == case.id).scalar() or 0),
        "timeline_events": int(db.query(func.count(TimelineEvent.id)).filter(TimelineEvent.case_id == case.id).scalar() or 0),
        "entities": int(db.query(func.count(Entity.id)).filter(Entity.case_id == case.id).scalar() or 0),
        "contradictions": int(db.query(func.count(Contradiction.id)).filter(Contradiction.case_id == case.id).scalar() or 0),
    }
    return data


@router.patch("/cases/{case_id}")
def update_case(case_id: str, payload: CaseUpdate, db: Session = Depends(get_db)) -> dict[str, Any]:
    case = get_case_or_404(db, case_id)
    changes: list[str] = []
    if payload.name is not None and payload.name.strip() and payload.name.strip() != case.name:
        case.name = payload.name.strip()
        changes.append("name")
    if payload.description is not None and payload.description != case.description:
        case.description = payload.description
        changes.append("description")
    if payload.status is not None and payload.status != case.status:
        case.status = payload.status
        changes.append("status")
    if payload.incident_date is not None and payload.incident_date != case.incident_date:
        case.incident_date = payload.incident_date or None
        changes.append("incident_date")
    if changes:
        touch_case(case, db)
        log_action(
            db,
            "case_updated",
            case_id=case.id,
            entity_type="case",
            entity_id=case.id,
            detail=f"Case updated ({', '.join(changes)}).",
            commit=False,
        )
        db.commit()
    db.refresh(case)
    return serialize_case_with_counts(db, case)


@router.delete("/cases/{case_id}")
def delete_case(case_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    case = get_case_or_404(db, case_id)
    name = case.name
    settings = get_settings()
    delete_case_index(case.id)
    invalidate_bm25(case.id)
    shutil.rmtree(settings.uploads_dir / case.id, ignore_errors=True)
    shutil.rmtree(settings.reports_dir / case.id, ignore_errors=True)
    db.query(AuditLog).filter(AuditLog.case_id == case.id).delete()
    db.delete(case)
    db.commit()
    log_action(db, "case_deleted", detail=f"Case '{name}' and its derived data were deleted.")
    return {"deleted": True, "id": case_id}


@router.post("/cases/{case_id}/analysis/run")
def rerun_analysis(case_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    case = get_case_or_404(db, case_id)
    counts = run_case_analysis(db, case)
    touch_case(case, db)
    log_action(
        db,
        "analysis_complete",
        case_id=case.id,
        detail=(
            f"Background analysis re-run: {counts['events']} timeline event(s), {counts['entities']} entities, "
            f"{counts['contradictions']} potential contradiction(s)."
        ),
        meta=counts,
        commit=False,
    )
    db.commit()
    return {"ok": True, **counts}
