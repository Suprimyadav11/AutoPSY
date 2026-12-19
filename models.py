"""SQLAlchemy ORM models for AutoPSY."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from .database import Base


def utcnow() -> datetime:
    """Naive UTC timestamp (stored consistently, rendered with 'Z' by the API)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id() -> str:
    return uuid.uuid4().hex


class Case(Base):
    __tablename__ = "cases"

    id = Column(String(32), primary_key=True, default=new_id)
    name = Column(String(200), nullable=False)
    description = Column(Text, default="")
    status = Column(String(32), default="In Progress")  # In Progress | Completed | Open
    created_by = Column(String(120), default="Suprit Yadav")
    incident_date = Column(String(32), nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
    last_activity_at = Column(DateTime, default=utcnow)

    files = relationship("EvidenceFile", back_populates="case", cascade="all, delete-orphan")
    chunks = relationship("Chunk", back_populates="case", cascade="all, delete-orphan")
    queries = relationship("QueryRecord", back_populates="case", cascade="all, delete-orphan")
    events = relationship("TimelineEvent", back_populates="case", cascade="all, delete-orphan")
    entities = relationship("Entity", back_populates="case", cascade="all, delete-orphan")
    contradictions = relationship("Contradiction", back_populates="case", cascade="all, delete-orphan")
    reports = relationship("ReportRecord", back_populates="case", cascade="all, delete-orphan")


class EvidenceFile(Base):
    __tablename__ = "evidence_files"

    id = Column(String(32), primary_key=True, default=new_id)
    case_id = Column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True, nullable=False)
    filename = Column(String(300), nullable=False)
    stored_path = Column(Text, nullable=False)
    file_type = Column(String(16), nullable=False)  # PDF | CSV | JSON | TXT | LOG
    mime_type = Column(String(120), default="application/octet-stream")
    size_bytes = Column(Integer, default=0)
    sha256 = Column(String(64), nullable=False)
    uploaded_at = Column(DateTime, default=utcnow)
    status = Column(String(24), default="processing")  # processing | verified | error | tampered
    error = Column(Text, nullable=True)
    verified_at = Column(DateTime, nullable=True)

    case = relationship("Case", back_populates="files")
    chunks = relationship("Chunk", back_populates="file", cascade="all, delete-orphan")


class Chunk(Base):
    __tablename__ = "chunks"

    id = Column(String(32), primary_key=True, default=new_id)
    case_id = Column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True, nullable=False)
    file_id = Column(String(32), ForeignKey("evidence_files.id", ondelete="CASCADE"), index=True, nullable=False)
    chunk_index = Column(Integer, default=0)
    text = Column(Text, nullable=False)
    source_location = Column(String(160), default="")  # e.g. "Page 1", "Line 54", "Row 4", "Record 2"
    page = Column(Integer, nullable=True)
    line_start = Column(Integer, nullable=True)
    line_end = Column(Integer, nullable=True)
    record_id = Column(String(64), nullable=True)
    timestamp = Column(String(64), nullable=True)  # original timestamp text preserved from source
    timestamp_iso = Column(String(32), nullable=True)
    sender = Column(String(160), nullable=True)
    doc_type = Column(String(40), default="document")
    token_count = Column(Integer, default=0)
    embedding = Column(LargeBinary, nullable=True)  # float32 vector (numpy bytes); used as fallback + rebuilds

    case = relationship("Case", back_populates="chunks")
    file = relationship("EvidenceFile", back_populates="chunks")


class QueryRecord(Base):
    __tablename__ = "queries"

    id = Column(String(32), primary_key=True, default=new_id)
    case_id = Column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True, nullable=False)
    question = Column(Text, nullable=False)
    status = Column(String(24), default="answered")  # answered | abstained | rejected
    answer_text = Column(Text, default="")
    message = Column(Text, default="")  # e.g. abstention message
    relevance_score = Column(Float, default=0.0)
    threshold = Column(Float, default=0.35)
    citations = Column(JSON, default=list)
    contradiction = Column(JSON, nullable=True)
    related_evidence = Column(JSON, default=list)
    candidates = Column(JSON, default=list)  # diagnostics: top candidates with scores
    verification = Column(JSON, nullable=True)
    providers = Column(JSON, default=dict)
    latency_ms = Column(Integer, default=0)
    created_at = Column(DateTime, default=utcnow)

    case = relationship("Case", back_populates="queries")


class TimelineEvent(Base):
    __tablename__ = "timeline_events"

    id = Column(String(32), primary_key=True, default=new_id)
    case_id = Column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True, nullable=False)
    timestamp_iso = Column(String(40), nullable=True)  # sortable ISO string, nullable when unknown
    timestamp_display = Column(String(80), default="")
    original_value = Column(String(80), default="")
    title = Column(String(240), default="")
    description = Column(Text, default="")
    actor = Column(String(160), nullable=True)
    location = Column(String(160), nullable=True)
    category = Column(String(40), default="event")
    file_id = Column(String(32), nullable=True)
    file_name = Column(String(300), default="")
    chunk_id = Column(String(32), nullable=True)
    source_location = Column(String(160), default="")
    excerpt = Column(Text, default="")
    verified = Column(Boolean, default=False)
    sort_index = Column(Integer, default=0)

    case = relationship("Case", back_populates="events")


class Entity(Base):
    __tablename__ = "entities"

    id = Column(String(32), primary_key=True, default=new_id)
    case_id = Column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True, nullable=False)
    name = Column(String(200), nullable=False)
    normalized_name = Column(String(200), index=True, nullable=False)
    type = Column(String(32), nullable=False)  # person | location | device | ip | date | email | organization | identifier
    aliases = Column(JSON, default=list)
    mentions = Column(JSON, default=list)  # [{file_id, file_name, chunk_id, source_location, excerpt}]
    mention_count = Column(Integer, default=0)

    case = relationship("Case", back_populates="entities")


class Contradiction(Base):
    __tablename__ = "contradictions"

    id = Column(String(32), primary_key=True, default=new_id)
    case_id = Column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True, nullable=False)
    title = Column(String(240), nullable=False)
    description = Column(Text, default="")
    details = Column(Text, default="")
    status = Column(String(32), default="Open")  # Open | Under Review
    sources = Column(JSON, default=list)  # [{file_id, file_name, chunk_id, source_location, excerpt, label}]
    created_at = Column(DateTime, default=utcnow)

    case = relationship("Case", back_populates="contradictions")


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(String(32), primary_key=True, default=new_id)
    case_id = Column(String(32), nullable=True, index=True)
    action = Column(String(80), nullable=False)
    entity_type = Column(String(40), nullable=True)
    entity_id = Column(String(64), nullable=True)
    detail = Column(Text, default="")
    meta = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utcnow, index=True)


class ReportRecord(Base):
    __tablename__ = "reports"

    id = Column(String(32), primary_key=True, default=new_id)
    case_id = Column(String(32), ForeignKey("cases.id", ondelete="CASCADE"), index=True, nullable=False)
    filename = Column(String(300), nullable=False)
    stored_path = Column(Text, nullable=False)
    sections = Column(JSON, default=list)
    size_bytes = Column(Integer, default=0)
    created_at = Column(DateTime, default=utcnow)

    case = relationship("Case", back_populates="reports")
