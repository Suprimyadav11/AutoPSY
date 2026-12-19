"""Question-answering pipeline: the single entry point for POST /query."""
from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import Case, Contradiction, QueryRecord
from .answering import generate_answer, verify_answer
from .audit import log_action, touch_case
from .retrieval import (
    expand_query,
    hybrid_retrieve,
    related_evidence_item,
    rerank_candidates,
    summarize_candidate,
)

logger = logging.getLogger("autopsy.query")

ABSTAIN_MESSAGE = "Insufficient evidence in the case file."
UNVERIFIED_MESSAGE = "The generated answer could not be verified against the cited evidence, so AutoPSY abstained."


def _enrich_citations(citations: list[dict[str, Any]], chunks_by_label: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for cit in citations:
        ch = chunks_by_label.get(cit["id"], {})
        item = dict(cit)
        item.update(
            {
                "file": ch.get("filename", cit.get("file", "")),
                "page_or_line": ch.get("source_location", cit.get("page_or_line", "")),
                "source_location": ch.get("source_location", ""),
                "chunk_id": ch.get("id"),
                "file_id": ch.get("file_id"),
                "page": ch.get("page"),
                "line_start": ch.get("line_start"),
                "line_end": ch.get("line_end"),
                "record_id": ch.get("record_id"),
                "timestamp": ch.get("timestamp"),
                "sender": ch.get("sender"),
                "doc_type": ch.get("doc_type"),
                "score": ch.get("score"),
                "verified": True,
            }
        )
        out.append(item)
    return out


def _resolve_contradiction(
    contradiction: dict[str, Any],
    citations: list[dict[str, Any]],
    chunks_by_label: dict[str, dict[str, Any]],
    db_contradictions: list[Contradiction],
) -> dict[str, Any]:
    if not contradiction or not contradiction.get("flag"):
        return {"flag": False, "explanation": "", "sources": []}
    label_to_chunk = {c["id"]: chunks_by_label.get(c["id"], {}) for c in citations}
    cited_chunk_ids = {ch.get("id") for ch in label_to_chunk.values() if ch}
    matched: Contradiction | None = None
    for con in db_contradictions:
        src_ids = {s.get("chunk_id") for s in (con.sources or [])}
        if src_ids & cited_chunk_ids:
            matched = con
            break
    result = {
        "flag": True,
        "explanation": contradiction.get("explanation") or "",
        "sources": contradiction.get("sources") or [],
        "label": "Potential contradiction — investigative lead, not proof",
    }
    if matched is not None:
        result["title"] = matched.title
        result["contradiction_id"] = matched.id
        if not result["explanation"]:
            result["explanation"] = matched.details or matched.description
    else:
        result.setdefault("title", "Potential conflict between sources")
    return result


def answer_question(db: Session, case: Case, question: str, settings: Settings | None = None) -> QueryRecord:
    """Run retrieval → rerank → abstention gate → generation → verification."""
    t0 = time.perf_counter()
    settings = settings or get_settings()
    question = question.strip()

    expanded_query, expansions = expand_query(db, case.id, question)
    candidates, retrieval_meta = hybrid_retrieve(db, case.id, question, expanded_query, settings)
    candidates, rerank_provider = rerank_candidates(question, expanded_query, candidates, settings)

    threshold = float(settings.abstention_threshold)
    top_score = float(candidates[0]["score"]) if candidates else 0.0
    providers: dict[str, Any] = {
        "embedding": retrieval_meta["embedding_provider"],
        "rerank": rerank_provider,
        "reasoning": None,
        "verification": None,
        "query_expansion": expansions,
    }
    diagnostics = [summarize_candidate(c) for c in candidates[:10]]
    db_contradictions = db.query(Contradiction).filter(Contradiction.case_id == case.id).all()

    def finish(record: QueryRecord) -> QueryRecord:
        record.latency_ms = int((time.perf_counter() - t0) * 1000)
        record.candidates = diagnostics
        db.add(record)
        touch_case(case, db)
        log_action(
            db,
            "query",
            case_id=case.id,
            entity_type="query",
            entity_id=record.id,
            detail=f"Question asked ({record.status}, relevance {record.relevance_score:.2f}; threshold {record.threshold:.2f})",
            meta={"question": question, "status": record.status, "relevance_score": record.relevance_score},
            commit=False,
        )
        db.commit()
        db.refresh(record)
        return record

    # ---- Abstention gate: stop before calling the reasoning LLM ------------
    if not candidates or top_score < threshold:
        related = [related_evidence_item(c) for c in candidates[: settings.related_evidence_limit]]
        record = QueryRecord(
            case_id=case.id,
            question=question,
            status="abstained",
            answer_text="",
            message=ABSTAIN_MESSAGE,
            relevance_score=round(top_score, 4),
            threshold=threshold,
            citations=[],
            contradiction={"flag": False, "explanation": "", "sources": []},
            related_evidence=related,
            verification={
                "executed": False,
                "reason": "Abstention gate: top reranker relevance score is below the configured threshold; the reasoning LLM was not called.",
                "gate_passed": False,
            },
            providers=providers,
        )
        return finish(record)

    # ---- Gate passed: only the top 5–6 chunks are sent forward -------------
    selected = candidates[: settings.top_k_final]
    for i, c in enumerate(selected, start=1):
        c["label"] = f"C{i}"
    chunks_by_label = {c["label"]: c for c in selected}

    known_for_llm: list[dict[str, Any]] = []
    for con in db_contradictions:
        labels: list[str] = []
        chunk_ids: list[str] = []
        source_refs: list[dict[str, Any]] = []
        for src in con.sources or []:
            cid = src.get("chunk_id")
            chunk_ids.append(cid)
            for c in selected:
                if c["id"] == cid:
                    if c["label"] not in labels:
                        labels.append(c["label"])
                    source_refs.append(
                        {
                            "label": c["label"],
                            "chunk_id": cid,
                            "excerpt": src.get("excerpt") or "",
                        }
                    )
                    break
        if labels:
            known_for_llm.append(
                {
                    "title": con.title,
                    "details": con.details or con.description,
                    "labels": labels,
                    "chunk_ids": chunk_ids,
                    "source_refs": source_refs,
                }
            )

    draft, answer_provider = generate_answer(question, selected, expanded_query, known_for_llm, settings)
    providers["reasoning"] = answer_provider

    verification = verify_answer(question, draft, chunks_by_label, settings)
    providers["verification"] = verification.get("provider", "deterministic")

    verification_summary = {
        "executed": True,
        "gate_passed": True,
        "provider": verification.get("provider"),
        "ok": verification.get("ok", False),
        "verdict": verification.get("verdict"),
        "claims_checked": verification.get("claims_checked", 0),
        "claims_kept": verification.get("claims_kept", 0),
        "issues": verification.get("issues", []),
        "removed_claims": verification.get("removed_claims", []),
        "checks": [
            "citation_ids_exist",
            "source_metadata_corresponds",
            "excerpts_verbatim_in_source_chunk",
            "claims_supported_by_cited_chunks",
            "contradiction_tied_to_sources",
        ],
    }

    if not verification.get("ok"):
        related = [related_evidence_item(c) for c in selected[: settings.related_evidence_limit]]
        record = QueryRecord(
            case_id=case.id,
            question=question,
            status="abstained",
            answer_text="",
            message=UNVERIFIED_MESSAGE,
            relevance_score=round(top_score, 4),
            threshold=threshold,
            citations=[],
            contradiction={"flag": False, "explanation": "", "sources": []},
            related_evidence=related,
            verification=verification_summary,
            providers=providers,
        )
        return finish(record)

    citations = _enrich_citations(verification.get("citations", []), chunks_by_label)
    contradiction = _resolve_contradiction(
        verification.get("contradiction") or {}, citations, chunks_by_label, db_contradictions
    )
    record = QueryRecord(
        case_id=case.id,
        question=question,
        status="answered",
        answer_text=verification.get("answer", ""),
        message="",
        relevance_score=round(top_score, 4),
        threshold=threshold,
        citations=citations,
        contradiction=contradiction,
        related_evidence=[],
        verification=verification_summary,
        providers=providers,
    )
    return finish(record)
