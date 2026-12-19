"""Local, dependency-light AI fallbacks so AutoPSY works without API keys.

* LocalEmbeddings  – sentence-transformer MiniLM (ONNX, via ChromaDB) with a
                     deterministic hashed bag-of-ngrams fallback.
* LocalReranker    – semantic cosine blended with IDF-weighted query-term coverage
                     (with stemming, synonyms and entity-expanded terms).
* build_local_answer – extractive, strictly grounded answer composer.
* local_verify     – deterministic claim/citation/excerpt verification.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
import warnings
from typing import Any

import numpy as np

from .base import EmbeddingProvider
from .text_utils import (
    STOPWORDS,
    content_terms,
    doc_term_index,
    expand_stem,
    extract_temporal_constraints,
    is_identifier,
    normalize_ws,
    split_sentences,
    stem,
    term_in_doc,
    time_satisfies,
    times_in_text,
    tokenize,
)

logger = logging.getLogger("autopsy.local")

FRAMING_TERMS = {
    "based", "available", "evidence", "addition", "additionally", "according", "source", "sources",
    "record", "records", "case", "file", "files", "also", "furthermore", "moreover", "however",
    "note", "notes", "conflict", "conflicts", "apparent", "statement", "statements", "shows", "show",
    "indicate", "indicates", "suggest", "suggests", "found", "following", "related", "answer",
    "quote", "quoted", "excerpt", "excerpts", "cited", "cite", "reference", "references",
}
CITATION_RE = re.compile(r"\[C(\d+)\]")
QUOTE_RE = re.compile(r"[\"“”]([^\"“”]+)[\"“”]")


# --------------------------------------------------------------------------- #
# Local embeddings
# --------------------------------------------------------------------------- #
class LocalEmbeddings(EmbeddingProvider):
    name = "local"
    model = "all-MiniLM-L6-v2"

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim
        self._ef = None
        self._mode = "unloaded"
        self._lock = threading.Lock()
        self._cache: dict[str, list[float]] = {}
        self._cache_max = 6000

    def _load(self) -> None:
        if self._mode != "unloaded":
            return
        with self._lock:
            if self._mode != "unloaded":
                return
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

                    ef = ONNXMiniLM_L6_V2()
                    probe = ef(["warmup"])
                    if probe and len(probe[0]) > 0:
                        self._ef = ef
                        self._mode = "onnx"
                        logger.info("Local embedding model ready (MiniLM ONNX, %d dims)", len(probe[0]))
                        return
            except Exception as exc:  # pragma: no cover - environment dependent
                logger.warning("MiniLM ONNX embeddings unavailable (%s); using hashed embeddings", exc)
            self._mode = "hash"

    @property
    def active_model(self) -> str:
        self._load()
        return "all-MiniLM-L6-v2" if self._mode == "onnx" else "hashed-ngrams-512"

    def _hash_embed_one(self, text: str) -> list[float]:
        vec = np.zeros(self.dim, dtype=np.float32)
        tokens = tokenize(text)
        grams: list[str] = []
        grams.extend(tokens)
        grams.extend(f"{a}_{b}" for a, b in zip(tokens, tokens[1:]))
        for tok in tokens:
            for i in range(len(tok) - 2):
                grams.append("c:" + tok[i : i + 3])
        counts: dict[str, int] = {}
        for g in grams:
            counts[g] = counts.get(g, 0) + 1
        for g, c in counts.items():
            digest = hashlib.md5(g.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vec[idx] += sign * (1.0 + math.log(c))
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec.tolist()

    def embed(self, texts: list[str], input_type: str = "document") -> list[list[float]]:
        if not texts:
            return []
        self._load()
        mode = self._mode
        keys = [hashlib.md5(f"{mode}:{t}".encode("utf-8", errors="ignore")).hexdigest() for t in texts]
        missing_idx = [i for i, k in enumerate(keys) if k not in self._cache]
        if missing_idx:
            missing_texts = [texts[i] for i in missing_idx]
            computed: list[list[float]] = []
            if mode == "onnx" and self._ef is not None:
                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        raw = self._ef(missing_texts)
                    computed = [list(map(float, v)) for v in raw]
                except Exception as exc:  # pragma: no cover
                    logger.warning("ONNX embedding failed (%s); switching to hashed embeddings", exc)
                    self._mode = "hash"
                    computed = [self._hash_embed_one(t) for t in missing_texts]
            else:
                computed = [self._hash_embed_one(t) for t in missing_texts]
            if len(self._cache) + len(computed) > self._cache_max:
                self._cache.clear()
            for i, vec in zip(missing_idx, computed):
                self._cache[hashlib.md5(f"{mode}:{texts[i]}".encode("utf-8", errors="ignore")).hexdigest()] = vec
        return [self._cache.get(k) or self._hash_embed_one(t) for k, t in zip(keys, texts)]


def cosine(a: list[float] | np.ndarray, b: list[float] | np.ndarray) -> float:
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    if va.size == 0 or vb.size == 0 or va.shape != vb.shape:
        return 0.0
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0:
        return 0.0
    return float(np.dot(va, vb) / denom)


# --------------------------------------------------------------------------- #
# Local reranker
# --------------------------------------------------------------------------- #
class LocalReranker:
    """Relevance score in [0, 1] = semantic cosine blended with IDF-weighted term coverage."""

    name = "local-heuristic"
    SEMANTIC_WEIGHT = 0.56
    COVERAGE_WEIGHT = 0.44

    def __init__(self, embedder: LocalEmbeddings) -> None:
        self.embedder = embedder

    @staticmethod
    def _terms(text: str) -> list[str]:
        """Stemmed content terms + raw identifier tokens for exact matching."""
        stems = content_terms(text)
        id_terms: list[str] = []
        for t in tokenize(text):
            if t in STOPWORDS:
                continue
            if is_identifier(t) and stem(t) not in stems and t not in stems and t not in id_terms:
                id_terms.append(t)
        return list(dict.fromkeys(stems + [stem(t) for t in id_terms]))

    def score(self, query: str, documents: list[str], expanded_query: str | None = None) -> list[float]:
        if not documents:
            return []
        exp = expanded_query or query
        full_terms = self._terms(exp)
        base_set = set(self._terms(query))
        if not full_terms:
            full_terms = base_set = set()
        id_terms = {t for t in full_terms if is_identifier(t)}

        doc_indexes = [doc_term_index(d) for d in documents]
        n_docs = len(documents)

        # Document frequency per term across the candidate pool (for IDF weighting).
        matched: list[set[str]] = []
        for raw, stems in doc_indexes:
            matched.append({t for t in full_terms if term_in_doc(t, raw, stems)})

        idf: dict[str, float] = {}
        for t in full_terms:
            df = sum(1 for h in matched if t in h)
            base = math.log(1.0 + n_docs / (1.0 + df))
            # Rare exact identifiers (badge numbers, door codes) get extra weight.
            boost = 1.6 if t in id_terms else 1.0
            idf[t] = base * boost
        full_total = sum(idf.values()) or 1.0
        base_terms = [t for t in full_terms if t in base_set]
        base_total = sum(idf[t] for t in base_terms)

        try:
            # Semantic similarity always uses the original question, so appended
            # identifiers cannot inflate relevance for unrelated questions.
            q_vec = self.embedder.embed([query])[0]
            d_vecs = self.embedder.embed(documents)
        except Exception:  # pragma: no cover
            q_vec, d_vecs = None, []

        scores: list[float] = []
        for i, doc in enumerate(documents):
            semantic = max(0.0, min(1.0, cosine(q_vec, d_vecs[i]))) if q_vec is not None else 0.0
            hits = matched[i]
            full_cov = sum(idf[t] for t in hits) / full_total
            base_cov = (sum(idf[t] for t in hits if t in base_set) / base_total) if base_total > 0 else full_cov
            # Half the coverage weight tracks the investigator's actual question terms;
            # a missing topic term (e.g. "vehicle") therefore lowers the score.
            coverage = 0.5 * base_cov + 0.5 * full_cov
            # Small length penalty for huge chunks so concise records are not drowned out.
            length_tokens = len(tokenize(doc))
            length_factor = 1.0 if length_tokens <= 140 else max(0.82, 1.0 - (length_tokens - 140) / 2000)
            score = (self.SEMANTIC_WEIGHT * semantic + self.COVERAGE_WEIGHT * coverage) * length_factor
            scores.append(round(max(0.0, min(1.0, score)), 4))
        return scores


# --------------------------------------------------------------------------- #
# Extractive grounded answer builder (local reasoning fallback)
# --------------------------------------------------------------------------- #
def _candidate_units(chunk: dict[str, Any]) -> list[str]:
    """Atomic units that may be quoted: records for structured data, sentences for prose."""
    text = (chunk.get("text") or "").strip()
    if not text:
        return []
    doc_type = chunk.get("doc_type") or "document"
    if doc_type in {"csv", "log", "json", "chat", "structured"}:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        # Skip pure header lines for CSV chunks
        units = [ln for ln in lines if not ln.lower().startswith("columns:")]
        return units or [text]
    sentences = split_sentences(text)
    # Merge tiny fragments such as "9:00 PM." with neighbours
    merged: list[str] = []
    for s in sentences:
        if merged and len(s) < 12:
            merged[-1] = merged[-1] + " " + s
        else:
            merged.append(s)
    return merged


def _unit_score(
    unit: str,
    q_terms: list[str],
    raw_ids: list[str],
    idf: dict[str, float],
    total_w: float,
    constraints: list[tuple[str, int]] | None = None,
) -> float:
    raw, stems = doc_term_index(unit)
    matched = {t for t in q_terms if term_in_doc(t, raw, stems)}
    matched_ids = {t for t in raw_ids if t in raw or t in stems}
    if not matched and not matched_ids:
        return 0.0
    score = sum(idf.get(t, 0.0) for t in matched | matched_ids) / total_w
    if len(unit) > 420:
        score *= 0.9
    if constraints:
        times = times_in_text(unit)
        if times:
            if any(time_satisfies(t, constraints) for t in times):
                score *= 1.25
            elif all(not time_satisfies(t, constraints) for t in times):
                score *= 0.6
    return min(1.0, score)


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def build_local_answer(
    question: str,
    chunks: list[dict[str, Any]],
    contradictions: list[dict[str, Any]] | None = None,
    expanded_query: str | None = None,
) -> dict[str, Any]:
    """Compose a strictly extractive, citation-tagged answer from the selected chunks.

    ``chunks`` must be the post-gate evidence chunks (already limited to top 5-6),
    each with ``label`` (C1..), ``text``, ``filename``, ``source_location``, ``doc_type``.
    """
    if not chunks:
        return {"answer": "", "citations": [], "contradiction": {"flag": False, "explanation": "", "sources": []}}

    eq = expanded_query or question
    q_terms = content_terms(eq)
    raw_ids = [t for t in tokenize(eq) if is_identifier(t) and t not in STOPWORDS]
    q_terms_all = list(dict.fromkeys(q_terms + [t for t in raw_ids if t not in q_terms]))

    # IDF across selected chunks + their units
    unit_bank: list[tuple[int, str, str]] = []  # (chunk_idx, label, unit)
    for idx, ch in enumerate(chunks):
        for unit in _candidate_units(ch):
            unit_bank.append((idx, ch.get("label", f"C{idx + 1}"), unit))
    n_units = max(1, len(unit_bank))
    idf: dict[str, float] = {}
    for t in q_terms_all:
        df = 0
        for _, _, unit in unit_bank:
            raw, stems = doc_term_index(unit)
            if term_in_doc(t, raw, stems):
                df += 1
        base = math.log(1.0 + n_units / (1.0 + df))
        idf[t] = base * (1.5 if is_identifier(t) else 1.0)
    total_w = sum(idf.values()) or 1.0

    constraints = extract_temporal_constraints(eq)

    # Map chunk id / label → statement excerpt for chunks that are part of a known
    # potential contradiction, so the quoted sentence is the conflicting statement.
    contradiction_excerpt: dict[str, str] = {}
    for c in contradictions or []:
        for src in c.get("sources") or []:
            if not isinstance(src, dict):
                continue
            excerpt = src.get("excerpt") or ""
            if not excerpt:
                continue
            for key in (src.get("chunk_id"), src.get("label")):
                if key:
                    contradiction_excerpt.setdefault(str(key), excerpt)

    # Best unit per chunk
    best_per_chunk: list[tuple[float, int, str]] = []
    for idx, ch in enumerate(chunks):
        units = _candidate_units(ch)
        best: tuple[float, int, str] | None = None
        for unit in units:
            s = _unit_score(unit, q_terms_all, raw_ids, idf, total_w, constraints)
            if best is None or s > best[0]:
                best = (s, idx, unit)
        preferred_excerpt = contradiction_excerpt.get(str(ch.get("id"))) or contradiction_excerpt.get(
            str(ch.get("label", ""))
        )
        if best is not None and preferred_excerpt:
            pref_norm = _norm_text(preferred_excerpt)
            pref_unit = next(
                (u for u in units if _norm_text(u) and (_norm_text(u) in pref_norm or pref_norm in _norm_text(u))),
                None,
            )
            if pref_unit is not None:
                # The conflicting statement is directly relevant to the question.
                best = (max(best[0], 0.62), idx, pref_unit)
        if best is not None:
            # Small blend of the chunk's rerank relevance as a tie-breaker.
            score = 0.85 * best[0] + 0.15 * float(ch.get("score") or 0.0)
            best_per_chunk.append((score, idx, best[2]))
    best_per_chunk.sort(key=lambda x: -x[0])

    chosen: list[tuple[int, str]] = []
    seen_chunk_idx: set[int] = set()
    # Always include the best-matching unit; then add the best units from other chunks.
    for score, idx, unit in best_per_chunk:
        if idx in seen_chunk_idx:
            continue
        if not chosen:
            chosen.append((idx, unit))
            seen_chunk_idx.add(idx)
        elif len(chosen) < 3 and (score >= 0.14 or len(chosen) < 2) and len(unit) > 3:
            chosen.append((idx, unit))
            seen_chunk_idx.add(idx)
        if len(chosen) >= 3:
            break

    citations: list[dict[str, Any]] = []
    sentences: list[str] = []
    for n, (idx, unit) in enumerate(chosen):
        ch = chunks[idx]
        label = ch.get("label", f"C{idx + 1}")
        excerpt = unit.strip()
        sentences.append(f"“{excerpt}” [{label}]")
        citations.append(
            {
                "id": label,
                "file": ch.get("filename", ""),
                "page_or_line": ch.get("source_location", ""),
                "excerpt": excerpt,
                "chunk_id": ch.get("id"),
                "file_id": ch.get("file_id"),
                "source_location": ch.get("source_location", ""),
            }
        )

    if not sentences:
        return {"answer": "", "citations": [], "contradiction": {"flag": False, "explanation": "", "sources": []}}

    answer = "Based on the available evidence: " + sentences[0] + "."
    for extra in sentences[1:]:
        answer += " In addition: " + extra + "."

    contradiction = {"flag": False, "explanation": "", "sources": []}
    chosen_labels = [chunks[idx].get("label") for idx, _ in chosen]
    for c in contradictions or []:
        src_labels = {s.get("label") for s in (c.get("sources") or []) if s.get("label")}
        overlap = [lbl for lbl in chosen_labels if lbl in src_labels]
        if overlap:
            contradiction = {
                "flag": True,
                "explanation": c.get("details") or c.get("description") or c.get("title", ""),
                "sources": overlap,
                "title": c.get("title", "Potential contradiction"),
            }
            break

    return {"answer": answer, "citations": citations, "contradiction": contradiction}


# --------------------------------------------------------------------------- #
# Deterministic verification helpers
# --------------------------------------------------------------------------- #
def _claim_support(claim: str, chunk_texts: list[str]) -> float:
    """Fraction of claim content terms (excluding framing words) found in cited chunks."""
    terms = [t for t in tokenize(claim) if t not in STOPWORDS and t not in FRAMING_TERMS and len(t) > 1]
    terms = [t for t in terms if not t.isdigit() or len(t) > 1]
    if not terms:
        return 1.0
    raw, stems = doc_term_index(" \n ".join(chunk_texts))
    hits = sum(1 for t in terms if term_in_doc(stem(t), raw, stems) or term_in_doc(t, raw, stems))
    return hits / len(terms)


def strip_citations(text: str) -> str:
    return CITATION_RE.sub("", text or "").strip()


def split_claims(answer: str) -> list[str]:
    """Split an answer into claim sentences, keeping citation markers attached.

    Sentence boundaries inside quoted material are ignored so that a verbatim
    quote containing several sentences stays attached to its citation marker.
    """
    text = re.sub(r"\s+", " ", answer or "").strip()
    if not text:
        return []
    claims: list[str] = []
    buf: list[str] = []
    quote_close: str | None = None
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        buf.append(ch)
        if quote_close is None and ch in ("“", '"'):
            quote_close = "”" if ch == "“" else '"'
        elif quote_close is not None and ch == quote_close:
            quote_close = None
        elif quote_close is None and ch in ".!?":
            j = i + 1
            while j < n and text[j] == " ":
                j += 1
            if j >= n:
                pass
            elif text[j] in "[“\"(" or text[j].isupper() or text[j].isdigit() or text[j] == "]":
                claims.append("".join(buf).strip())
                buf = []
                i = j
                continue
        i += 1
    if buf:
        claims.append("".join(buf).strip())
    claims = [c for c in claims if c]
    # Merge fragments that carry no citation into the previous claim
    merged: list[str] = []
    for p in claims:
        if merged and not CITATION_RE.search(p):
            merged[-1] = merged[-1] + " " + p
        else:
            merged.append(p)
    return merged


def local_verify(
    answer: str,
    citations: list[dict[str, Any]],
    contradiction: dict[str, Any] | None,
    chunks_by_label: dict[str, dict[str, Any]],
    question: str = "",
) -> dict[str, Any]:
    """Deterministic faithfulness verification.

    Checks citation validity, source-metadata correspondence, verbatim excerpts,
    and per-claim support. Unsupported claims are removed; an answer with no
    remaining supported claim is rejected.
    """
    issues: list[dict[str, Any]] = []
    valid_citations: dict[str, dict[str, Any]] = {}

    for cit in citations or []:
        cid = (cit.get("id") or "").strip().upper()
        if not cid.startswith("C"):
            cid = "C" + cid
        chunk = chunks_by_label.get(cid)
        if chunk is None:
            issues.append({"type": "invalid_citation", "citation": cid, "detail": "Citation ID is not in the selected evidence set."})
            continue
        excerpt = (cit.get("excerpt") or "").strip().strip("“”\"'")
        if not excerpt or normalize_ws(excerpt).strip(" .…") not in normalize_ws(chunk.get("text", "")):
            issues.append({"type": "excerpt_not_verbatim", "citation": cid, "detail": "Quoted excerpt does not appear verbatim in the cited chunk."})
            continue
        claimed_file = (cit.get("file") or "").strip()
        if claimed_file and claimed_file != chunk.get("filename"):
            issues.append({"type": "source_mismatch", "citation": cid, "detail": f"Cited file '{claimed_file}' does not match source metadata '{chunk.get('filename')}'."})
            continue
        valid_citations[cid] = {
            "id": cid,
            "file": chunk.get("filename", ""),
            "page_or_line": chunk.get("source_location", ""),
            "source_location": chunk.get("source_location", ""),
            "excerpt": excerpt,
            "chunk_id": chunk.get("id"),
            "file_id": chunk.get("file_id"),
            "page": chunk.get("page"),
            "line_start": chunk.get("line_start"),
            "line_end": chunk.get("line_end"),
            "record_id": chunk.get("record_id"),
            "timestamp": chunk.get("timestamp"),
            "sender": chunk.get("sender"),
        }

    kept_claims: list[str] = []
    removed: list[str] = []
    claims = split_claims(answer)
    for claim in claims:
        ids = [f"C{n}" for n in CITATION_RE.findall(claim)]
        clean = strip_citations(claim).strip()
        if not ids:
            # Framing-only fragment (no factual content) is allowed to merge into next claim.
            content = [t for t in tokenize(clean) if t not in STOPWORDS and t not in FRAMING_TERMS]
            if content:
                removed.append(claim)
                issues.append({"type": "uncited_claim", "detail": f"Claim without citation removed: {clean[:120]}"})
            continue
        missing = [cid for cid in ids if cid not in valid_citations]
        if missing:
            removed.append(claim)
            issues.append({"type": "unsupported_claim", "detail": f"Claim cites unknown/invalid citation(s) {', '.join(missing)}; removed."})
            continue
        cited_texts = [chunks_by_label[cid].get("text", "") for cid in ids]
        # Quoted excerpts inside the claim must appear verbatim in the cited chunks.
        quote_ok = True
        for q in QUOTE_RE.findall(clean):
            q_norm = normalize_ws(q).strip(" .…")
            if q_norm and not any(q_norm in normalize_ws(t) for t in cited_texts):
                quote_ok = False
                break
        support = _claim_support(clean, cited_texts)
        if not quote_ok and support < 0.9:
            removed.append(claim)
            issues.append({"type": "quote_not_supported", "detail": f"Quotation not found in cited source; claim removed: {clean[:120]}"})
            continue
        if support < 0.45:
            removed.append(claim)
            issues.append({"type": "unsupported_claim", "detail": f"Claim not sufficiently supported by its cited passage (support={support:.2f}); removed."})
            continue
        kept_claims.append(claim)

    final_answer = " ".join(kept_claims).strip()
    used_ids = []
    for cid in CITATION_RE.findall(final_answer):
        key = f"C{cid}"
        if key in valid_citations and key not in used_ids:
            used_ids.append(key)
    final_citations = [valid_citations[cid] for cid in used_ids]

    final_contradiction = {"flag": False, "explanation": "", "sources": []}
    if contradiction and contradiction.get("flag"):
        srcs = contradiction.get("sources") or []
        ok_srcs = []
        for s in srcs:
            key = s if isinstance(s, str) else str(s)
            if not key.upper().startswith("C"):
                key = "C" + key
            key = key.upper()
            if key in valid_citations:
                ok_srcs.append(key)
        if ok_srcs:
            final_contradiction = {
                "flag": True,
                "explanation": contradiction.get("explanation", ""),
                "sources": ok_srcs,
                **({"title": contradiction["title"]} if contradiction.get("title") else {}),
            }
        else:
            issues.append({"type": "contradiction_unsupported", "detail": "Contradiction flag dropped: sources are not tied to valid citations."})

    ok = bool(final_answer) and bool(final_citations)
    return {
        "ok": ok,
        "answer": final_answer,
        "citations": final_citations,
        "contradiction": final_contradiction,
        "issues": issues,
        "removed_claims": removed,
        "claims_checked": len(claims),
        "claims_kept": len(kept_claims),
    }
