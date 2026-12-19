"""Shared router dependencies/helpers."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import Case, EvidenceFile


def get_case_or_404(db: Session, case_id: str) -> Case:
    case = db.query(Case).filter(Case.id == case_id).first()
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


def get_file_or_404(db: Session, case_id: str, file_id: str) -> EvidenceFile:
    ef = (
        db.query(EvidenceFile)
        .filter(EvidenceFile.case_id == case_id, EvidenceFile.id == file_id)
        .first()
    )
    if ef is None:
        raise HTTPException(status_code=404, detail="Evidence file not found in this case")
    return ef
