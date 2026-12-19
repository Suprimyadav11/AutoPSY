"""Grounded answer generation and mandatory faithfulness verification."""
from __future__ import annotations

import logging
import re
from typing import Any

from ..ai.base import LLMProvider, ProviderError, extract_json
from ..ai.local import build_local_answer, local_verify, split_claims
from ..ai.registry import reasoning_llm, verification_llm
from ..ai.text_utils import truncate
from ..config import Settings, get_settings

logger = logging.getLogger("autopsy.answering")

ANSWER_SYSTEM = """You are AutoPSY's evidence-grounded reasoning assistant for investigators.
Answer the investigator's question using ONLY the supplied evidence chunks.

Rules:
1. Use only the supplied evidence. Do not add outside facts, assumptions or guesses.
2. Attach citation IDs such as [C1] or [C2] to every factual claim.
3. Every quote in "excerpt" must be a verbatim substring of the cited chunk's text.
4. If two supplied sources appear to conflict, set contradiction.flag to true, explain the apparent conflict and list the citation IDs involved. A conflict is a lead, not proof.
5. Do not treat a record associated with an ID as conclusive proof of the identity or physical presence of a person unless the evidence establishes that link.
6. If the supplied evidence does not answer the question, leave citations empty and say the evidence is insufficient.

Return STRICT JSON only, with this schema:
{"answer": "text with citations like [C1]", "citations": [{"id": "C1", "file": "filename", "page_or_line": "location", "excerpt": "verbatim text"}], "contradiction": {"flag": false, "explanation": "", "sources": []}}"""

VERIFY_SYSTEM = """You are AutoPSY's faithfulness verifier. You check whether an answer is fully supported by its cited evidence chunks.
For each claim sentence in the answer:
- Check that every citation ID it uses exists in the evidence set.
- Check that the cited chunk(s) actually support the claim (not merely that a citation exists).
- Check that quoted excerpts appear verbatim in the cited chunk.
Return STRICT JSON only:
{"claims": [{"claim": "exact claim sentence from the answer", "supported": true, "supported_by": ["C1"], "reason": "short reason"}], "unsupported_claims": ["exact claim sentence text that is not supported"], "verdict": "pass" | "revise" | "reject"}
Use "pass" when all claims are supported, "revise" when some claims must be removed, "reject" when no claim is supported."""


def _format_chunks_for_prompt(chunks: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for ch in chunks:
        meta = [f"File: {ch.get('filename', '')}", f"Location: {ch.get('source_location', '')}"]
        if ch.get("timestamp"):
            meta.append(f"Timestamp: {ch['timestamp']}")
        if ch.get("sender"):
            meta.append(f"Sender: {ch['sender']}")
        if ch.get("doc_type"):
            meta.append(f"Type: {ch['doc_type']}")
        lines.append(f"[{ch['label']}] {' | '.join(meta)}\nText: {ch.get('text', '')}")
    return "\n\n".join(lines)


def _normalize_draft(parsed: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(parsed, dict):
        return None
    answer = parsed.get("answer")
    if not isinstance(answer, str):
        return None
    citations_raw = parsed.get("citations") or []
    citations: list[dict[str, Any]] = []
    if isinstance(citations_raw, list):
        for cit in citations_raw:
            if not isinstance(cit, dict):
                continue
            cid = str(cit.get("id") or "").strip()
            m = re.search(r"C?\s*(\d+)", cid, re.IGNORECASE)
            cid = f"C{m.group(1)}" if m else cid.upper()
            citations.append(
                {
                    "id": cid,
                    "file": str(cit.get("file") or ""),
                    "page_or_line": str(cit.get("page_or_line") or cit.get("source_location") or ""),
                    "excerpt": str(cit.get("excerpt") or ""),
                }
            )
    contra = parsed.get("contradiction") or {}
    if not isinstance(contra, dict):
        contra = {}
    sources = contra.get("sources") or []
    if isinstance(sources, str):
        sources = [sources]
    sources = [f"C{m.group(1)}" if (m := re.search(r"C?\s*(\d+)", str(s), re.IGNORECASE)) else str(s) for s in sources]
    contradiction = {
        "flag": bool(contra.get("flag", False)),
        "explanation": str(contra.get("explanation") or ""),
        "sources": sources,
    }
    return {"answer": answer.strip(), "citations": citations, "contradiction": contradiction}


def generate_answer(
    question: str,
    selected_chunks: list[dict[str, Any]],
    expanded_query: str,
    known_contradictions: list[dict[str, Any]] | None = None,
    settings: Settings | None = None,
) -> tuple[dict[str, Any], str]:
    """Produce a grounded draft answer. Falls back to the local extractive generator."""
    settings = settings or get_settings()
    llm: LLMProvider | None = reasoning_llm(settings)
    if llm is not None:
        hint = ""
        if known_contradictions:
            lines = []
            for c in known_contradictions:
                lines.append(
                    f"- {c.get('title', 'Potential contradiction')}: {c.get('details', '')} (chunks: {', '.join(c.get('chunk_ids', []))})"
                )
            hint = "\n\nKnown potential contradictions detected in this case (investigative leads — confirm against the chunks):\n" + "\n".join(lines)
        user = f"QUESTION: {question}\n\nEVIDENCE CHUNKS:\n{_format_chunks_for_prompt(selected_chunks)}{hint}\n\nReturn the JSON object now."
        try:
            raw = llm.generate(ANSWER_SYSTEM, user, json_mode=True, max_tokens=1800, temperature=0.0)
            draft = _normalize_draft(extract_json(raw))
            if draft is not None and draft.get("answer"):
                return draft, f"{llm.name}:{llm.model}"
            logger.warning("Reasoning LLM returned unparseable output; falling back to local extractive answer")
        except ProviderError as exc:
            logger.warning("Reasoning LLM failed (%s); falling back to local extractive answer", exc)

    local_contradictions: list[dict[str, Any]] = []
    for c in known_contradictions or []:
        local_contradictions.append(
            {
                "title": c.get("title"),
                "details": c.get("details"),
                "sources": c.get("source_refs")
                or [{"label": lbl} for lbl in c.get("labels", [])],
            }
        )
    local = build_local_answer(question, selected_chunks, local_contradictions, expanded_query)
    return local, "local:extractive"


def _llm_verify(
    llm: LLMProvider,
    question: str,
    answer: str,
    citations: list[dict[str, Any]],
    chunks_by_label: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    user = (
        f"QUESTION: {question}\n\nANSWER TO VERIFY:\n{answer}\n\n"
        f"CITED METADATA:\n" + "\n".join(f"[{c['id']}] {c['file']} — {c['page_or_line']}" for c in citations) + "\n\n"
        f"EVIDENCE CHUNKS:\n{_format_chunks_for_prompt([dict(chunks_by_label[c['id']], label=c['id']) for c in citations if c['id'] in chunks_by_label])}\n\n"
        "Return the JSON verdict now."
    )
    try:
        raw = llm.generate(VERIFY_SYSTEM, user, json_mode=True, max_tokens=1400, temperature=0.0)
        parsed = extract_json(raw)
        if isinstance(parsed, dict):
            return parsed
    except ProviderError as exc:
        logger.warning("Verification LLM failed (%s); keeping deterministic verification result", exc)
    return None


def verify_answer(
    question: str,
    draft: dict[str, Any],
    chunks_by_label: dict[str, dict[str, Any]],
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Mandatory verification pass. Deterministic checks always run; an optional
    verification LLM adds claim-level support review on top."""
    settings = settings or get_settings()
    deterministic = local_verify(
        draft.get("answer", ""),
        draft.get("citations") or [],
        draft.get("contradiction"),
        chunks_by_label,
        question,
    )
    provider_label = "deterministic"
    if not deterministic["ok"]:
        return {**deterministic, "provider": provider_label, "verdict": "reject"}

    llm = verification_llm(settings)
    if llm is None:
        return {**deterministic, "provider": provider_label, "verdict": "pass" if not deterministic["removed_claims"] else "revise"}

    verdict = _llm_verify(llm, question, deterministic["answer"], deterministic["citations"], chunks_by_label)
    provider_label = f"{llm.name}:{llm.model}+deterministic"
    if verdict is None:
        return {**deterministic, "provider": provider_label, "verdict": "pass" if not deterministic["removed_claims"] else "revise"}

    unsupported = {str(x).strip() for x in (verdict.get("unsupported_claims") or []) if str(x).strip()}
    claims = split_claims(deterministic["answer"])
    kept = [c for c in claims if c.strip() not in unsupported]
    llm_verdict = str(verdict.get("verdict") or "").lower()
    if llm_verdict == "reject" and not kept:
        return {
            **deterministic,
            "ok": False,
            "answer": "",
            "citations": [],
            "verdict": "reject",
            "provider": provider_label,
            "issues": deterministic["issues"] + [{"type": "llm_rejected", "detail": "Verification model rejected every claim as unsupported."}],
        }
    if len(kept) != len(claims):
        rechecked = local_verify(" ".join(kept), deterministic["citations"], deterministic["contradiction"], chunks_by_label, question)
        rechecked["issues"] = deterministic["issues"] + rechecked["issues"] + [
            {"type": "llm_removed_claim", "detail": f"Removed by verification model: {c[:140]}"} for c in claims if c not in kept
        ]
        rechecked["provider"] = provider_label
        rechecked["verdict"] = "revise" if rechecked["ok"] else "reject"
        return rechecked
    return {**deterministic, "provider": provider_label, "verdict": "pass" if not deterministic["removed_claims"] else "revise"}
