"""Timeline, entities and potential-contradiction endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Contradiction, Entity, TimelineEvent
from ..schemas import ContradictionUpdate
from ..services.analysis import run_case_analysis
from ..services.audit import log_action, touch_case
from ..services.serializers import serialize_contradiction, serialize_entity, serialize_event
from .deps import get_case_or_404

router = APIRouter(prefix="/api", tags=["analysis"])


@router.get("/cases/{case_id}/timeline")
def get_timeline(case_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    get_case_or_404(db, case_id)
    events = (
        db.query(TimelineEvent)
        .filter(TimelineEvent.case_id == case_id)
        .order_by(TimelineEvent.sort_index.asc())
        .all()
    )
    return {"events": [serialize_event(e) for e in events], "total": len(events)}


@router.get("/cases/{case_id}/entities")
def get_entities(case_id: str, type: str | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    get_case_or_404(db, case_id)
    q = db.query(Entity).filter(Entity.case_id == case_id)
    if type:
        q = q.filter(Entity.type == type)
    rows = q.order_by(Entity.mention_count.desc(), Entity.name.asc()).all()
    counts: dict[str, int] = {}
    for e in db.query(Entity).filter(Entity.case_id == case_id).all():
        counts[e.type] = counts.get(e.type, 0) + 1
    return {"entities": [serialize_entity(e) for e in rows], "counts": counts, "total": sum(counts.values())}


@router.get("/cases/{case_id}/contradictions")
def get_contradictions(case_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    get_case_or_404(db, case_id)
    rows = (
        db.query(Contradiction)
        .filter(Contradiction.case_id == case_id)
        .order_by(Contradiction.created_at.asc())
        .all()
    )
    return {
        "contradictions": [serialize_contradiction(c) for c in rows],
        "total": len(rows),
        "note": "Potential contradictions are investigative leads, not proof of wrongdoing.",
    }


@router.post("/cases/{case_id}/contradictions")
def analyze_contradictions(case_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    case = get_case_or_404(db, case_id)
    counts = run_case_analysis(db, case)
    touch_case(case, db)
    log_action(
        db,
        "contradictions_analyzed",
        case_id=case.id,
        detail=f"Potential contradiction analysis run: {counts['contradictions']} lead(s) identified.",
        meta=counts,
        commit=False,
    )
    db.commit()
    rows = (
        db.query(Contradiction)
        .filter(Contradiction.case_id == case_id)
        .order_by(Contradiction.created_at.asc())
        .all()
    )
    return {
        "contradictions": [serialize_contradiction(c) for c in rows],
        "total": len(rows),
        "note": "Potential contradictions are investigative leads, not proof of wrongdoing.",
    }


@router.patch("/cases/{case_id}/contradictions/{contradiction_id}")
def update_contradiction(
    case_id: str, contradiction_id: str, payload: ContradictionUpdate, db: Session = Depends(get_db)
) -> dict[str, Any]:
    case = get_case_or_404(db, case_id)
    row = (
        db.query(Contradiction)
        .filter(Contradiction.case_id == case_id, Contradiction.id == contradiction_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Contradiction not found in this case")
    row.status = payload.status
    touch_case(case, db)
    log_action(
        db,
        "contradiction_updated",
        case_id=case.id,
        entity_type="contradiction",
        entity_id=row.id,
        detail=f"Potential contradiction '{row.title}' marked as {payload.status}.",
        commit=False,
    )
    db.commit()
    db.refresh(row)
    return serialize_contradiction(row)
