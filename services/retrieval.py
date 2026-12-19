"""Hybrid retrieval: entity-aware query expansion, semantic + BM25 candidates,
merge/deduplicate, then reranking."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from ..ai.registry import rerank_scores
from ..ai.text_utils import extract_temporal_constraints, time_satisfies, truncate
from ..config import Settings, get_settings
from ..models import Entity
from .indexing import bm25_search, semantic_search

EXPANDABLE_TYPES = {"person", "location", "device", "organization", "identifier"}


def expand_query(db: Session, case_id: str, question: str) -> tuple[str, list[str]]:
    """Append case-entity aliases (e.g. badge ID, door code) to the query.

    Example: "Was John recorded entering?" with entity John Doe ↔ 7843 becomes
    "... 7843", so exact-identifier retrieval (BM25) and reranking can connect
    the name to the access-log rows that only contain the badge number.
    """
    entities = db.query(Entity).filter(Entity.case_id == case_id).all()
    q_low = question.lower()
    expansions: list[str] = []
    for ent in entities:
        if ent.type not in EXPANDABLE_TYPES:
            continue
        names = [ent.name] + list(ent.aliases or [])
        matched = False
        for n in names:
            n_low = str(n).lower().strip()
            if not n_low or (len(n_low) < 3 and not n_low.isdigit()):
                continue
            if re.search(r"(?<![a-z0-9_])" + re.escape(n_low) + r"(?![a-z0-9_])", q_low):
                matched = True
                break
        if not matched:
            continue
        for alias in names:
            alias = str(alias).strip()
            a_low = alias.lower()
            if not alias or len(alias) < 2:
                continue
            if a_low in q_low or alias in expansions:
                continue
            # Only identifier-style aliases (badge IDs, door codes) are appended;
            # plain name variants would inflate relevance for unrelated questions.
            if not re.search(r"\d", alias):
                continue
            expansions.append(alias)
    # Prefer identifier-style expansions first (badge IDs, door codes)
    expansions.sort(key=lambda a: (0 if re.search(r"\d", a) else 1, len(a)))
    expansions = expansions[:8]
    expanded = question if not expansions else f"{question} {' '.join(expansions)}"
    return expanded, expansions


def hybrid_retrieve(
    db: Session,
    case_id: str,
    question: str,
    expanded_query: str,
    settings: Settings | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run semantic (top 15) and BM25 (top 15) retrieval and merge/deduplicate."""
    settings = settings or get_settings()
    sem_results, embedding_provider = semantic_search(db, case_id, question, settings.top_k_semantic)
    bm25_results = bm25_search(db, case_id, expanded_query, settings.top_k_bm25)

    merged: dict[str, dict[str, Any]] = {}
    for rank, item in enumerate(sem_results, start=1):
        c = dict(item)
        c["provenance"] = ["semantic"]
        c["semantic_rank"] = rank
        merged[c["id"]] = c
    for rank, item in enumerate(bm25_results, start=1):
        cid = item["id"]
        if cid in merged:
            merged[cid]["provenance"].append("bm25")
            merged[cid]["bm25_rank"] = rank
            merged[cid]["bm25_score"] = item.get("bm25_score")
        else:
            c = dict(item)
            c["provenance"] = ["bm25"]
            c["bm25_rank"] = rank
            merged[cid] = c

    meta = {
        "embedding_provider": embedding_provider,
        "semantic_count": len(sem_results),
        "bm25_count": len(bm25_results),
        "merged_count": len(merged),
    }
    return list(merged.values()), meta


def _apply_temporal_constraints(
    query: str, scores: list[float], candidates: list[dict[str, Any]]
) -> list[float]:
    """Boost candidates whose record timestamp satisfies the question's time constraint
    and demote candidates whose timestamp clearly contradicts it. Chunks without a
    timestamp (e.g. prose) are left unchanged."""
    constraints = extract_temporal_constraints(query)
    if not constraints:
        return scores
    adjusted: list[float] = []
    for score, c in zip(scores, candidates):
        iso = c.get("timestamp_iso") or ""
        if "T" in iso and len(iso) >= 16 and iso[11:13].isdigit() and iso[14:16].isdigit():
            minutes = int(iso[11:13]) * 60 + int(iso[14:16])
            if time_satisfies(minutes, constraints):
                score = min(1.0, score * 1.15)
            else:
                score = score * 0.55
        adjusted.append(round(float(score), 4))
    return adjusted


def rerank_candidates(
    question: str,
    expanded_query: str,
    candidates: list[dict[str, Any]],
    settings: Settings | None = None,
) -> tuple[list[dict[str, Any]], str]:
    settings = settings or get_settings()
    if not candidates:
        return [], "none"
    docs = [c["text"] for c in candidates]
    scores, provider = rerank_scores(question, docs, settings, expanded_query=expanded_query)
    scores = _apply_temporal_constraints(expanded_query, list(scores), candidates)
    for c, s in zip(candidates, scores):
        c["score"] = round(float(s), 4)
    ordered = sorted(candidates, key=lambda c: -c["score"])
    for i, c in enumerate(ordered, start=1):
        c["rerank_rank"] = i
    return ordered, provider


def summarize_candidate(c: dict[str, Any]) -> dict[str, Any]:
    """Compact candidate diagnostics stored with the query."""
    return {
        "chunk_id": c.get("id"),
        "file_id": c.get("file_id"),
        "file": c.get("filename", ""),
        "source_location": c.get("source_location", ""),
        "score": c.get("score"),
        "rerank_rank": c.get("rerank_rank"),
        "semantic_score": c.get("semantic_score"),
        "bm25_score": c.get("bm25_score"),
        "provenance": c.get("provenance", []),
        "excerpt": truncate(c.get("text", ""), 220),
    }


def related_evidence_item(c: dict[str, Any]) -> dict[str, Any]:
    return {
        "chunk_id": c.get("id"),
        "file_id": c.get("file_id"),
        "file": c.get("filename", ""),
        "source_location": c.get("source_location", ""),
        "page": c.get("page"),
        "line_start": c.get("line_start"),
        "record_id": c.get("record_id"),
        "timestamp": c.get("timestamp"),
        "excerpt": truncate(c.get("text", ""), 320),
        "full_excerpt": c.get("text", ""),
        "score": c.get("score"),
        "label": "Related evidence — not an answer",
    }
