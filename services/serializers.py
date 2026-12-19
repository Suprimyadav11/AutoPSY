"""ORM → JSON serializers shared by the API routers."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from ..models import (
    AuditLog,
    Case,
    Chunk,
    Contradiction,
    Entity,
    EvidenceFile,
    QueryRecord,
    ReportRecord,
    TimelineEvent,
)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.isoformat(timespec="seconds") + "Z"


def serialize_case(case: Case, file_count: int | None = None, query_count: int | None = None) -> dict[str, Any]:
    files = case.files if file_count is None else None
    return {
        "id": case.id,
        "name": case.name,
        "description": case.description or "",
        "status": case.status,
        "created_by": case.created_by,
        "incident_date": case.incident_date,
        "created_at": iso(case.created_at),
        "updated_at": iso(case.updated_at),
        "last_activity_at": iso(case.last_activity_at),
        "file_count": file_count if file_count is not None else len(files or []),
        "query_count": query_count or 0,
    }


def serialize_file(f: EvidenceFile, chunk_count: int | None = None) -> dict[str, Any]:
    return {
        "id": f.id,
        "case_id": f.case_id,
        "filename": f.filename,
        "file_type": f.file_type,
        "mime_type": f.mime_type,
        "size_bytes": f.size_bytes,
        "sha256": f.sha256,
        "uploaded_at": iso(f.uploaded_at),
        "status": f.status,
        "error": f.error,
        "verified_at": iso(f.verified_at),
        "chunk_count": chunk_count if chunk_count is not None else len(f.chunks or []),
    }


def serialize_chunk(c: Chunk, filename: str = "") -> dict[str, Any]:
    return {
        "id": c.id,
        "file_id": c.file_id,
        "filename": filename,
        "chunk_index": c.chunk_index,
        "text": c.text,
        "source_location": c.source_location,
        "page": c.page,
        "line_start": c.line_start,
        "line_end": c.line_end,
        "record_id": c.record_id,
        "timestamp": c.timestamp,
        "timestamp_iso": c.timestamp_iso,
        "sender": c.sender,
        "doc_type": c.doc_type,
    }


def serialize_query(q: QueryRecord) -> dict[str, Any]:
    return {
        "id": q.id,
        "case_id": q.case_id,
        "question": q.question,
        "status": q.status,
        "answer": q.answer_text or "",
        "message": q.message or "",
        "relevance_score": q.relevance_score,
        "threshold": q.threshold,
        "citations": q.citations or [],
        "contradiction": q.contradiction or {"flag": False, "explanation": "", "sources": []},
        "related_evidence": q.related_evidence or [],
        "verification": q.verification or {},
        "providers": q.providers or {},
        "candidates": q.candidates or [],
        "latency_ms": q.latency_ms,
        "created_at": iso(q.created_at),
    }


def serialize_event(e: TimelineEvent) -> dict[str, Any]:
    return {
        "id": e.id,
        "timestamp_iso": e.timestamp_iso,
        "timestamp_display": e.timestamp_display,
        "original_value": e.original_value,
        "title": e.title,
        "description": e.description,
        "actor": e.actor,
        "location": e.location,
        "category": e.category,
        "file_id": e.file_id,
        "file_name": e.file_name,
        "chunk_id": e.chunk_id,
        "source_location": e.source_location,
        "excerpt": e.excerpt,
        "verified": bool(e.verified),
    }


def serialize_entity(e: Entity) -> dict[str, Any]:
    return {
        "id": e.id,
        "name": e.name,
        "type": e.type,
        "aliases": e.aliases or [],
        "mentions": e.mentions or [],
        "mention_count": e.mention_count or 0,
    }


def serialize_contradiction(c: Contradiction) -> dict[str, Any]:
    return {
        "id": c.id,
        "title": c.title,
        "description": c.description,
        "details": c.details,
        "status": c.status,
        "sources": c.sources or [],
        "label": "Investigative lead — not proof of wrongdoing",
        "created_at": iso(c.created_at),
    }


def serialize_audit(a: AuditLog) -> dict[str, Any]:
    return {
        "id": a.id,
        "case_id": a.case_id,
        "action": a.action,
        "entity_type": a.entity_type,
        "entity_id": a.entity_id,
        "detail": a.detail,
        "meta": a.meta or {},
        "created_at": iso(a.created_at),
    }


def serialize_report(r: ReportRecord) -> dict[str, Any]:
    return {
        "id": r.id,
        "case_id": r.case_id,
        "filename": r.filename,
        "sections": r.sections or [],
        "size_bytes": r.size_bytes,
        "created_at": iso(r.created_at),
    }
