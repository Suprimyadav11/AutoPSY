"""Investigation report generation/download endpoints."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import ReportRecord
from ..schemas import ReportRequest
from ..services.reports import generate_report
from ..services.serializers import serialize_report
from .deps import get_case_or_404

router = APIRouter(prefix="/api", tags=["reports"])


@router.post("/cases/{case_id}/report", status_code=201)
def create_report(
    case_id: str,
    payload: ReportRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    case = get_case_or_404(db, case_id)
    report = generate_report(
        db,
        case,
        sections=payload.sections if payload else None,
        query_ids=payload.query_ids if payload else None,
    )
    data = serialize_report(report)
    data["download_url"] = f"/api/cases/{case_id}/reports/{report.id}/download"
    return data


@router.get("/cases/{case_id}/reports")
def list_reports(case_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    get_case_or_404(db, case_id)
    rows = (
        db.query(ReportRecord)
        .filter(ReportRecord.case_id == case_id)
        .order_by(ReportRecord.created_at.desc())
        .all()
    )
    items = []
    for r in rows:
        d = serialize_report(r)
        d["download_url"] = f"/api/cases/{case_id}/reports/{r.id}/download"
        items.append(d)
    return {"reports": items, "total": len(items)}


@router.get("/cases/{case_id}/reports/{report_id}/download")
def download_report(case_id: str, report_id: str, db: Session = Depends(get_db)):
    get_case_or_404(db, case_id)
    report = (
        db.query(ReportRecord)
        .filter(ReportRecord.case_id == case_id, ReportRecord.id == report_id)
        .first()
    )
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found in this case")
    path = Path(report.stored_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Report file is missing from storage")
    return FileResponse(str(path), media_type="application/pdf", filename=report.filename)
