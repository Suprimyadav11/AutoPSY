"""Dual indexing and retrieval primitives: ChromaDB (semantic) + BM25 (keyword)."""
from __future__ import annotations

import logging
import threading
from typing import Any

import numpy as np
from rank_bm25 import BM25Okapi
from sqlalchemy.orm import Session

from ..ai.local import cosine
from ..ai.registry import embed_texts
from ..ai.text_utils import tokenize
from ..config import get_settings
from ..models import Case, Chunk, EvidenceFile
from .chunking import ChunkData

logger = logging.getLogger("autopsy.indexing")

_chroma_lock = threading.Lock()
_chroma_client = None
_bm25_lock = threading.Lock()
_bm25_cache: dict[str, dict[str, Any]] = {}


# --------------------------------------------------------------------------- #
# ChromaDB helpers
# --------------------------------------------------------------------------- #
def _get_chroma_client():
    global _chroma_client
    if _chroma_client is not None:
        return _chroma_client
    with _chroma_lock:
        if _chroma_client is None:
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            settings = get_settings()
            settings.ensure_dirs()
            _chroma_client = chromadb.PersistentClient(
                path=str(settings.chroma_dir),
                settings=ChromaSettings(anonymized_telemetry=False, allow_reset=False),
            )
    return _chroma_client


def _collection_name(case_id: str) -> str:
    return f"case_{case_id}"


def _get_collection(case_id: str):
    client = _get_chroma_client()
    name = _collection_name(case_id)
    try:
        return client.get_or_create_collection(
            name=name, metadata={"hnsw:space": "cosine"}, embedding_function=None
        )
    except Exception:
        return client.get_or_create_collection(name=name)


def _delete_collection(case_id: str) -> None:
    try:
        _get_chroma_client().delete_collection(name=_collection_name(case_id))
    except Exception:
        pass


def delete_case_index(case_id: str) -> None:
    """Remove the case's ChromaDB collection (case deletion)."""
    _delete_collection(case_id)


def chroma_available() -> bool:
    try:
        _get_chroma_client()
        return True
    except Exception as exc:  # pragma: no cover
        logger.warning("ChromaDB unavailable (%s); using in-database vector fallback", exc)
        return False


def embed_text_for_chunk(filename: str, text: str) -> str:
    """Text sent to the embedding model: filename context + chunk text."""
    return f"{filename}\n{text}"


def index_chunks(
    db: Session,
    case_id: str,
    evidence_file: EvidenceFile,
    chunks_data: list[ChunkData],
) -> tuple[list[Chunk], str]:
    """Embed chunks, persist them with metadata, and add them to ChromaDB."""
    if not chunks_data:
        return [], "none"
    texts = [embed_text_for_chunk(evidence_file.filename, c.text) for c in chunks_data]
    vectors, provider_label = embed_texts(texts, input_type="document")

    chunk_rows: list[Chunk] = []
    for cd, vec in zip(chunks_data, vectors):
        arr = np.asarray(vec, dtype=np.float32)
        row = Chunk(
            case_id=case_id,
            file_id=evidence_file.id,
            chunk_index=cd.chunk_index,
            text=cd.text,
            source_location=cd.source_location,
            page=cd.page,
            line_start=cd.line_start,
            line_end=cd.line_end,
            record_id=cd.record_id,
            timestamp=cd.timestamp,
            timestamp_iso=cd.timestamp_iso,
            sender=cd.sender,
            doc_type=cd.doc_type,
            token_count=cd.token_count,
            embedding=arr.tobytes(),
        )
        chunk_rows.append(row)
    db.add_all(chunk_rows)
    db.flush()

    try:
        collection = _get_collection(case_id)
        collection.upsert(
            ids=[c.id for c in chunk_rows],
            embeddings=vectors,
            documents=[c.text for c in chunk_rows],
            metadatas=[
                {
                    "file_id": evidence_file.id,
                    "filename": evidence_file.filename,
                    "chunk_index": int(c.chunk_index),
                }
                for c in chunk_rows
            ],
        )
    except Exception as exc:  # pragma: no cover - fallback path
        logger.warning("ChromaDB upsert failed (%s); semantic search will use the DB fallback", exc)

    invalidate_bm25(case_id)
    return chunk_rows, provider_label


# --------------------------------------------------------------------------- #
# Semantic retrieval
# --------------------------------------------------------------------------- #
def _chunk_from_row(c: Chunk, filename: str | None = None) -> dict[str, Any]:
    return {
        "id": c.id,
        "file_id": c.file_id,
        "filename": filename or (c.file.filename if c.file else ""),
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
        "chunk_index": c.chunk_index,
    }


def semantic_search(db: Session, case_id: str, query: str, top_k: int = 15) -> tuple[list[dict[str, Any]], str]:
    """Return [(chunk_dict, similarity)] for the case only."""
    chunks = db.query(Chunk).filter(Chunk.case_id == case_id).all()
    if not chunks:
        return [], "none"
    by_id = {c.id: c for c in chunks}
    files = {f.id: f.filename for f in db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()}
    vectors, provider_label = embed_texts([query], input_type="query")
    qvec = vectors[0]

    # Primary: ChromaDB
    try:
        collection = _get_collection(case_id)
        if collection.count() > 0:
            res = collection.query(
                query_embeddings=[qvec],
                n_results=min(top_k, collection.count()),
                include=["distances"],
            )
            ids = (res.get("ids") or [[]])[0]
            distances = (res.get("distances") or [[]])[0]
            results: list[dict[str, Any]] = []
            for cid, dist in zip(ids, distances):
                row = by_id.get(cid)
                if row is None:
                    continue  # never leak chunks that are not in this case
                item = _chunk_from_row(row, files.get(row.file_id))
                item["semantic_score"] = round(float(max(0.0, 1.0 - float(dist))), 4)
                results.append(item)
            if results:
                return results[:top_k], provider_label
    except Exception as exc:  # pragma: no cover
        logger.warning("ChromaDB query failed (%s); using numpy fallback", exc)

    # Fallback: cosine similarity over persisted embeddings
    scored: list[tuple[float, dict[str, Any]]] = []
    q = np.asarray(qvec, dtype=np.float32)
    for row in chunks:
        if not row.embedding:
            continue
        vec = np.frombuffer(row.embedding, dtype=np.float32)
        if vec.shape != q.shape:
            continue
        scored.append((cosine(q, vec), _chunk_from_row(row, files.get(row.file_id))))
    scored.sort(key=lambda x: -x[0])
    results = []
    for sim, item in scored[:top_k]:
        item = dict(item)
        item["semantic_score"] = round(float(sim), 4)
        results.append(item)
    return results, provider_label


# --------------------------------------------------------------------------- #
# BM25 keyword retrieval
# --------------------------------------------------------------------------- #
def invalidate_bm25(case_id: str | None = None) -> None:
    with _bm25_lock:
        if case_id is None:
            _bm25_cache.clear()
        else:
            _bm25_cache.pop(case_id, None)


def _get_bm25(db: Session, case_id: str) -> dict[str, Any] | None:
    rows = (
        db.query(Chunk)
        .filter(Chunk.case_id == case_id)
        .order_by(Chunk.file_id, Chunk.chunk_index)
        .all()
    )
    if not rows:
        return None
    key = (len(rows), rows[0].id, rows[-1].id)
    with _bm25_lock:
        cached = _bm25_cache.get(case_id)
        if cached and cached["key"] == key:
            return cached
    files = {f.id: f.filename for f in db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()}
    corpus = [tokenize(c.text) for c in rows]
    # Tokenize filename too for every chunk so file-name mentions can match.
    for i, c in enumerate(rows):
        fname = files.get(c.file_id, "")
        corpus[i] = corpus[i] + tokenize(fname)
    bm25 = BM25Okapi(corpus)
    entry = {
        "key": (len(rows), rows[0].id, rows[-1].id),
        "bm25": bm25,
        "rows": rows,
        "files": files,
        "tokens": corpus,
    }
    with _bm25_lock:
        _bm25_cache[case_id] = entry
    return entry


def bm25_search(db: Session, case_id: str, query: str, top_k: int = 15) -> list[dict[str, Any]]:
    entry = _get_bm25(db, case_id)
    if not entry:
        return []
    q_tokens = tokenize(query)
    if not q_tokens:
        return []
    scores = entry["bm25"].get_scores(q_tokens)
    order = np.argsort(-scores)
    results: list[dict[str, Any]] = []
    for idx in order[:top_k]:
        score = float(scores[idx])
        if score <= 0:
            continue
        row: Chunk = entry["rows"][int(idx)]
        item = _chunk_from_row(row, entry["files"].get(row.file_id))
        item["bm25_score"] = round(score, 4)
        results.append(item)
    return results
