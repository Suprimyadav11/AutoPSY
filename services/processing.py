"""Evidence ingestion: store original, hash, parse, chunk, index, analyse."""
from __future__ import annotations

import logging
import mimetypes
import re
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Case, EvidenceFile, new_id, utcnow
from .analysis import run_case_analysis
from .audit import log_action, touch_case
from .indexing import index_chunks
from .integrity import sha256_bytes
from .parsers import ParseError, detect_file_type, parse_and_chunk

logger = logging.getLogger("autopsy.processing")


def _safe_name(name: str) -> str:
    base = Path(name or "evidence").name
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._") or "evidence"
    return base[:120]


def store_and_process_file(
    db: Session,
    case: Case,
    filename: str,
    data: bytes,
    content_type: str | None = None,
    *,
    run_analysis: bool = True,
) -> EvidenceFile:
    """Persist an uploaded evidence file and run the full processing pipeline."""
    settings = get_settings()
    file_type = detect_file_type(filename)
    if file_type is None:
        raise ValueError("Unsupported file type. Supported evidence types: PDF, TXT, CSV, JSON, LOG.")
    if len(data) == 0:
        raise ValueError("Uploaded file is empty.")

    file_id = new_id()
    case_dir = settings.uploads_dir / case.id
    case_dir.mkdir(parents=True, exist_ok=True)
    stored_path = case_dir / f"{file_id}__{_safe_name(filename)}"
    stored_path.write_bytes(data)

    sha = sha256_bytes(data)
    mime = content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    ef = EvidenceFile(
        id=file_id,
        case_id=case.id,
        filename=Path(filename).name,
        stored_path=str(stored_path),
        file_type=file_type,
        mime_type=mime,
        size_bytes=len(data),
        sha256=sha,
        status="processing",
        uploaded_at=utcnow(),
    )
    db.add(ef)
    touch_case(case, db)
    log_action(
        db,
        "upload",
        case_id=case.id,
        entity_type="file",
        entity_id=ef.id,
        detail=f"Uploaded {ef.filename} ({len(data):,} bytes). SHA-256 recorded: {sha}",
        meta={"filename": ef.filename, "sha256": sha, "size_bytes": len(data), "file_type": file_type},
        commit=False,
    )
    db.commit()

    # ---- Parse → chunk → embed → index -------------------------------------
    try:
        chunks, warnings = parse_and_chunk(stored_path, file_type)
        _, embedding_provider = index_chunks(db, case.id, ef, chunks)
        ef.verified_at = utcnow()
        ef.error = None
        log_action(
            db,
            "processing_complete",
            case_id=case.id,
            entity_type="file",
            entity_id=ef.id,
            detail=f"Processed {ef.filename}: {len(chunks)} chunk(s) extracted ({file_type}) and indexed for the case.",
            meta={"chunks": len(chunks), "warnings": warnings, "embedding_provider": embedding_provider},
            commit=False,
        )
    except ParseError as exc:
        ef.status = "error"
        ef.error = str(exc)
        log_action(
            db,
            "processing_failed",
            case_id=case.id,
            entity_type="file",
            entity_id=ef.id,
            detail=f"Processing failed for {ef.filename}: {exc}",
            meta={"error": str(exc)},
            commit=False,
        )
        db.commit()
        return ef
    except Exception as exc:  # unexpected processing error
        logger.exception("Unexpected processing failure for %s", ef.filename)
        ef.status = "error"
        ef.error = f"Processing error: {exc}"
        log_action(
            db,
            "processing_failed",
            case_id=case.id,
            entity_type="file",
            entity_id=ef.id,
            detail=f"Processing failed for {ef.filename}: {exc}",
            meta={"error": str(exc)},
            commit=False,
        )
        db.commit()
        return ef

    ef.status = "verified"
    db.flush()
    if run_analysis:
        counts = run_case_analysis(db, case, commit=False)
        log_action(
            db,
            "analysis_complete",
            case_id=case.id,
            detail=(
                f"Background analysis updated: {counts['events']} timeline event(s), "
                f"{counts['entities']} entities, {counts['contradictions']} potential contradiction(s) under review."
            ),
            meta=counts,
            commit=False,
        )
    db.commit()
    db.refresh(ef)
    return ef
