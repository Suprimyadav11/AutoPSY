"""Format-aware chunking.

Structured units (CSV rows, JSON records, log lines, chat messages) are already
chunk-sized and are never split. Prose units (PDF / TXT sentences) are grouped
into ~300-400 word chunks with overlap, never crossing PDF page boundaries.
"""
from __future__ import annotations

from dataclasses import dataclass, field

TARGET_WORDS = 340
OVERLAP_WORDS = 60
MAX_WORDS = 430


@dataclass
class ParsedUnit:
    text: str
    doc_type: str = "prose"  # prose | chat | log | csv | json
    structured: bool = False
    page: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    record_id: str | None = None
    timestamp: str | None = None
    timestamp_iso: str | None = None
    sender: str | None = None
    source_location: str | None = None


@dataclass
class ChunkData:
    chunk_index: int
    text: str
    source_location: str
    doc_type: str
    page: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    record_id: str | None = None
    timestamp: str | None = None
    timestamp_iso: str | None = None
    sender: str | None = None
    token_count: int = 0


def _wc(text: str) -> int:
    return len((text or "").split())


def _prose_location(units: list[ParsedUnit]) -> str:
    first, last = units[0], units[-1]
    if first.page is not None:
        return f"Page {first.page}"
    ls, le = first.line_start, last.line_end or last.line_start
    if ls is not None and le is not None:
        return f"Line {ls}" if ls == le else f"Lines {ls}–{le}"
    return "Document"


def chunk_units(units: list[ParsedUnit]) -> list[ChunkData]:
    """Turn parsed units into chunks: structured pass-through, prose grouping."""
    chunks: list[ChunkData] = []

    def add_chunk(text: str, *, doc_type: str, source_location: str, **kw) -> None:
        text = (text or "").strip()
        if not text:
            return
        chunks.append(
            ChunkData(
                chunk_index=len(chunks),
                text=text,
                source_location=source_location,
                doc_type=doc_type,
                token_count=len(text.split()),
                **kw,
            )
        )

    # Preserve source order while grouping consecutive prose units.
    i = 0
    n = len(units)
    while i < n:
        unit = units[i]
        if unit.structured:
            add_chunk(
                unit.text,
                doc_type=unit.doc_type,
                source_location=unit.source_location or _prose_location([unit]),
                page=unit.page,
                line_start=unit.line_start,
                line_end=unit.line_end,
                record_id=unit.record_id,
                timestamp=unit.timestamp,
                timestamp_iso=unit.timestamp_iso,
                sender=unit.sender,
            )
            i += 1
            continue

        # Group prose units into ~TARGET_WORDS chunk (same page only).
        cur: list[ParsedUnit] = [unit]
        words = _wc(unit.text)
        j = i + 1
        while j < n and not units[j].structured and words < TARGET_WORDS:
            if unit.page is not None and units[j].page != unit.page:
                break
            cur.append(units[j])
            words += _wc(units[j].text)
            j += 1

        add_chunk(
            "\n".join(u.text for u in cur),
            doc_type="prose",
            source_location=_prose_location(cur),
            page=cur[0].page,
            line_start=cur[0].line_start,
            line_end=cur[-1].line_end or cur[-1].line_start,
        )

        if j >= n or units[j].structured:
            i = j
            break
        # Overlap: carry the trailing sentences (<= OVERLAP_WORDS) into the next chunk.
        k = j
        ov = 0
        while k - 1 > i:
            prev = units[k - 1]
            if unit.page is not None and prev.page != unit.page:
                break
            w = _wc(prev.text)
            if ov + w > OVERLAP_WORDS:
                break
            ov += w
            k -= 1
        # A sentence longer than the chunk itself cannot be overlapped.
        i = k if k < j else j

    return chunks
