"""Evidence upload, listing, original-document preview and hash re-verification."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Chunk, EvidenceFile, utcnow
from ..services.audit import log_action, touch_case
from ..services.integrity import verify_file
from ..services.parsers import preview_file
from ..services.processing import store_and_process_file
from ..services.serializers import serialize_chunk, serialize_file
from .deps import get_case_or_404, get_file_or_404

router = APIRouter(prefix="/api", tags=["evidence"])

MAX_UPLOAD_BYTES = 60 * 1024 * 1024


@router.post("/cases/{case_id}/upload", status_code=201)
async def upload_evidence(
    case_id: str,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    case = get_case_or_404(db, case_id)
    uploaded: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for up in files:
        filename = up.filename or "untitled"
        try:
            data = await up.read()
        except Exception as exc:
            errors.append({"filename": filename, "error": f"Could not read upload: {exc}"})
            continue
        finally:
            await up.close()
        if len(data) > MAX_UPLOAD_BYTES:
            errors.append({"filename": filename, "error": "File exceeds the 60 MB upload limit."})
            continue
        try:
            ef = store_and_process_file(db, case, filename, data, up.content_type)
        except ValueError as exc:
            errors.append({"filename": filename, "error": str(exc)})
            continue
        except Exception as exc:  # pragma: no cover
            db.rollback()
            errors.append({"filename": filename, "error": f"Unexpected error: {exc}"})
            continue
        chunk_count = db.query(Chunk).filter(Chunk.file_id == ef.id).count()
        uploaded.append(serialize_file(ef, chunk_count=chunk_count))
    db.refresh(case)
    return {"files": uploaded, "errors": errors}


@router.get("/cases/{case_id}/files")
def list_files(case_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    get_case_or_404(db, case_id)
    files = (
        db.query(EvidenceFile)
        .filter(EvidenceFile.case_id == case_id)
        .order_by(EvidenceFile.uploaded_at.desc())
        .all()
    )
    counts = {f.id: len(f.chunks) for f in files}
    items = [serialize_file(f, chunk_count=counts.get(f.id, 0)) for f in files]
    return {
        "files": items,
        "stats": {
            "total": len(items),
            "verified": sum(1 for f in items if f["status"] == "verified"),
            "processing": sum(1 for f in items if f["status"] == "processing"),
            "issues": sum(1 for f in items if f["status"] in ("error", "tampered")),
        },
    }


@router.get("/cases/{case_id}/files/{file_id}")
def get_file(case_id: str, file_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    ef = get_file_or_404(db, case_id, file_id)
    chunks = db.query(Chunk).filter(Chunk.file_id == ef.id).order_by(Chunk.chunk_index).all()
    data = serialize_file(ef)
    data["chunks"] = [serialize_chunk(c, ef.filename) for c in chunks]
    return data


@router.get("/cases/{case_id}/files/{file_id}/content")
def file_content(case_id: str, file_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    ef = get_file_or_404(db, case_id, file_id)
    path = Path(ef.stored_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Original file is missing from storage")
    chunks = db.query(Chunk).filter(Chunk.file_id == ef.id).order_by(Chunk.chunk_index).all()
    try:
        preview = preview_file(path, ef.file_type)
    except Exception as exc:
        preview = {"kind": "error", "message": f"Preview unavailable: {exc}"}
    return {
        "file": serialize_file(ef),
        "preview": preview,
        "chunks": [serialize_chunk(c, ef.filename) for c in chunks],
    }


@router.post("/cases/{case_id}/files/{file_id}/reverify")
def reverify_hash(case_id: str, file_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    case = get_case_or_404(db, case_id)
    ef = get_file_or_404(db, case_id, file_id)
    path = Path(ef.stored_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Original file is missing from storage")
    result = verify_file(path, ef.sha256)
    if result["match"]:
        ef.status = "verified"
        ef.verified_at = utcnow()
    else:
        ef.status = "tampered"
    touch_case(case, db)
    log_action(
        db,
        "hash_reverified" if result["match"] else "hash_mismatch",
        case_id=case.id,
        entity_type="file",
        entity_id=ef.id,
        detail=(
            f"Hash re-verification for {ef.filename}: {'match' if result['match'] else 'MISMATCH'}. "
            f"Recorded {ef.sha256[:16]}… / actual {result['actual'][:16]}…"
        ),
        meta=result,
        commit=False,
    )
    db.commit()
    db.refresh(ef)
    return {
        "match": result["match"],
        "expected": result["expected"],
        "actual": result["actual"],
        "message": result["message"],
        "file": serialize_file(ef),
    }


@router.get("/cases/{case_id}/files/{file_id}/download")
def download_file(case_id: str, file_id: str, db: Session = Depends(get_db)):
    ef = get_file_or_404(db, case_id, file_id)
    path = Path(ef.stored_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Original file is missing from storage")
    return FileResponse(str(path), filename=ef.filename)
