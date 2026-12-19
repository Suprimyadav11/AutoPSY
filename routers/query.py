"""Case-scoped question answering endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import QueryRecord
from ..schemas import QueryRequest
from ..services.query_pipeline import answer_question
from ..services.serializers import serialize_query
from .deps import get_case_or_404

router = APIRouter(prefix="/api", tags=["query"])


@router.post("/cases/{case_id}/query")
def ask_question(case_id: str, payload: QueryRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    case = get_case_or_404(db, case_id)
    question = payload.question.strip()
    record = answer_question(db, case, question)
    return serialize_query(record)


@router.get("/cases/{case_id}/queries")
def list_queries(case_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    get_case_or_404(db, case_id)
    rows = (
        db.query(QueryRecord)
        .filter(QueryRecord.case_id == case_id)
        .order_by(QueryRecord.created_at.asc())
        .all()
    )
    return {"queries": [serialize_query(q) for q in rows]}
