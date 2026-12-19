"""File parsers for PDF, TXT, CSV, JSON and LOG evidence.

Each parser preserves source location metadata and returns ParsedUnits which the
chunker turns into ChunkData. Original files are never modified here.
"""
from __future__ import annotations

import csv
import json
import logging
import re
from pathlib import Path

from ..ai.text_utils import split_sentences
from .chunking import ChunkData, ParsedUnit, chunk_units
from .ocr import ocr_pdf_page
from .timeparse import ISO_DT_RE, parse_datetime_string

logger = logging.getLogger("autopsy.parsers")

EXTENSION_TYPES = {"pdf": "PDF", "txt": "TXT", "csv": "CSV", "json": "JSON", "log": "LOG"}
SUPPORTED_TYPES = {"PDF", "TXT", "CSV", "JSON", "LOG"}


class ParseError(Exception):
    """Raised when an evidence file cannot be parsed."""


def detect_file_type(filename: str) -> str | None:
    ext = Path(filename).suffix.lower().lstrip(".")
    return EXTENSION_TYPES.get(ext)


# --------------------------------------------------------------------------- #
# PDF
# --------------------------------------------------------------------------- #
def _parse_pdf(path: Path, warnings: list[str]) -> list[ParsedUnit]:
    try:
        import pymupdf
    except Exception:  # pragma: no cover
        try:
            import fitz as pymupdf  # type: ignore
        except Exception as exc:
            raise ParseError(f"PDF parser unavailable: {exc}") from exc

    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:
        raise ParseError(f"Unable to open PDF: {exc}") from exc

    units: list[ParsedUnit] = []
    try:
        for pno, page in enumerate(doc, start=1):
            text = ""
            try:
                text = page.get_text("text") or ""
            except Exception as exc:
                warnings.append(f"Page {pno}: text extraction failed ({exc})")
            if len(text.strip()) < 10:
                ocr_text = ocr_pdf_page(page)
                if ocr_text and ocr_text.strip():
                    text = ocr_text
                    warnings.append(f"Page {pno}: OCR was used (no extractable text layer)")
                elif not text.strip():
                    warnings.append(f"Page {pno}: no extractable text — OCR unavailable")
                    continue
            # Each extracted line is a unit boundary; sentences within a line are split.
            for raw_line in text.splitlines():
                line = re.sub(r"\s+", " ", raw_line).strip()
                if not line:
                    continue
                for sentence in split_sentences(line):
                    s = sentence.strip()
                    if s:
                        units.append(ParsedUnit(text=s, doc_type="prose", structured=False, page=pno))
    finally:
        doc.close()
    if not units:
        raise ParseError("No extractable text found in PDF (the file may be an image-only scan and OCR is unavailable)")
    return units


# --------------------------------------------------------------------------- #
# TXT / LOG (and chat-like text)
# --------------------------------------------------------------------------- #
def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


CHAT_LINE_RE = re.compile(
    r"^\[?(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?|\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM)?)\]?\s*"
    r"(?:[-–—]\s*)?(?P<sender>[A-Z][A-Za-z .'\-]{0,30}?):\s*(?P<msg>.+)$",
    re.IGNORECASE,
)


def _parse_chat_or_txt(path: Path) -> list[ParsedUnit]:
    text = _read_text(path).replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    non_empty = [(i + 1, ln.strip()) for i, ln in enumerate(lines) if ln.strip()]
    if not non_empty:
        raise ParseError("Text file is empty")
    chat_hits = [ln for _, ln in non_empty if CHAT_LINE_RE.match(ln)]
    if len(chat_hits) / len(non_empty) >= 0.4:
        units: list[ParsedUnit] = []
        for line_no, raw in non_empty:
            m = CHAT_LINE_RE.match(raw)
            sender = m.group("sender").strip() if m else None
            ts_raw = m.group("ts").strip() if m else None
            iso = parse_datetime_string(ts_raw) if ts_raw else None
            if iso and len(iso) == 10:
                iso = None
            units.append(
                ParsedUnit(
                    text=raw,
                    doc_type="chat",
                    structured=True,
                    line_start=line_no,
                    line_end=line_no,
                    record_id=f"L{line_no}",
                    timestamp=ts_raw,
                    timestamp_iso=iso,
                    sender=sender,
                    source_location=f"Line {line_no}",
                )
            )
        return units

    # Prose TXT: paragraphs of consecutive non-empty lines → sentence units.
    units = []
    para_lines: list[tuple[int, str]] = []

    def flush_para() -> None:
        if not para_lines:
            return
        start, end = para_lines[0][0], para_lines[-1][0]
        joined = re.sub(r"\s+", " ", " ".join(t for _, t in para_lines)).strip()
        para_lines.clear()
        if not joined:
            return
        for sentence in split_sentences(joined):
            s = sentence.strip()
            if s:
                units.append(
                    ParsedUnit(text=s, doc_type="prose", structured=False, line_start=start, line_end=end)
                )

    for i, ln in enumerate(lines, start=1):
        if ln.strip():
            para_lines.append((i, ln.strip()))
        else:
            flush_para()
    flush_para()
    if not units:
        raise ParseError("Text file is empty")
    return units


def _parse_log(path: Path) -> list[ParsedUnit]:
    text = _read_text(path).replace("\r\n", "\n").replace("\r", "\n")
    units: list[ParsedUnit] = []
    for line_no, ln in enumerate(text.split("\n"), start=1):
        raw = ln.strip()
        if not raw:
            continue
        ts_raw = None
        iso = None
        m = ISO_DT_RE.search(raw)
        if m:
            ts_raw = m.group(0)
            iso = parse_datetime_string(ts_raw)
        units.append(
            ParsedUnit(
                text=raw,
                doc_type="log",
                structured=True,
                line_start=line_no,
                line_end=line_no,
                record_id=f"L{line_no}",
                timestamp=ts_raw,
                timestamp_iso=iso,
                source_location=f"Line {line_no}",
            )
        )
    if not units:
        raise ParseError("Log file is empty")
    return units


# --------------------------------------------------------------------------- #
# CSV
# --------------------------------------------------------------------------- #
TIMESTAMP_HEADER_HINTS = ("timestamp", "datetime", "date_time", "date/time", "time", "date", "ts")
SENDER_HEADERS = {"sender", "author", "from", "name", "user_name", "username", "user"}


def _parse_csv(path: Path) -> list[ParsedUnit]:
    text = _read_text(path)
    try:
        rows = list(csv.reader(text.splitlines()))
    except Exception as exc:
        raise ParseError(f"Unable to parse CSV: {exc}") from exc
    rows = [r for r in rows if any((c or "").strip() for c in r)]
    if len(rows) < 2:
        raise ParseError("CSV must contain a header row and at least one data row")
    header = [h.strip() for h in rows[0]]
    lower = [h.lower() for h in header]
    ts_idx = None
    for hint in TIMESTAMP_HEADER_HINTS:
        for idx, h in enumerate(lower):
            if h == hint or hint in h:
                ts_idx = idx
                break
        if ts_idx is not None:
            break
    sender_idx = next((i for i, h in enumerate(lower) if h in SENDER_HEADERS), None)
    date_idx = next((i for i, h in enumerate(lower) if "date" in h and i != ts_idx), None)

    units: list[ParsedUnit] = []
    for row_no, row in enumerate(rows[1:], start=1):
        pairs = []
        for h, v in zip(header, row):
            v = (v or "").strip()
            if v:
                pairs.append(f"{h}: {v}")
        if not pairs:
            continue
        text_line = " | ".join(pairs)
        ts_raw = None
        iso = None
        date_ctx = None
        if date_idx is not None and date_idx < len(row):
            ctx = parse_datetime_string(row[date_idx])
            if ctx and len(ctx) >= 10:
                date_ctx = ctx[:10]
        if ts_idx is not None and ts_idx < len(row):
            ts_raw = (row[ts_idx] or "").strip() or None
            if ts_raw:
                iso = parse_datetime_string(ts_raw, default_date=date_ctx)
                if iso is None and ts_raw:
                    iso = parse_datetime_string(ts_raw)
        if iso is None:
            iso = parse_datetime_string(text_line)
        sender = None
        if sender_idx is not None and sender_idx < len(row):
            sender = (row[sender_idx] or "").strip() or None
        units.append(
            ParsedUnit(
                text=text_line,
                doc_type="csv",
                structured=True,
                line_start=row_no + 1,
                line_end=row_no + 1,
                record_id=f"row-{row_no}",
                timestamp=ts_raw,
                timestamp_iso=iso,
                sender=sender,
                source_location=f"Row {row_no}",
            )
        )
    if not units:
        raise ParseError("CSV contains no data rows")
    return units


# --------------------------------------------------------------------------- #
# JSON
# --------------------------------------------------------------------------- #
def _fmt_scalar(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _flatten_json(obj, prefix: str = "") -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            pairs.extend(_flatten_json(v, key))
    elif isinstance(obj, list):
        if all(not isinstance(x, (dict, list)) for x in obj):
            joined = ", ".join(_fmt_scalar(x) for x in obj if _fmt_scalar(x))
            if joined:
                pairs.append((prefix, joined))
        else:
            for i, item in enumerate(obj):
                key = f"{prefix}[{i}]"
                if isinstance(item, dict):
                    inner = _flatten_json(item)
                    text = "; ".join(f"{k}: {v}" for k, v in inner)
                    if text:
                        pairs.append((key, text))
                elif isinstance(item, list):
                    inner = _flatten_json(item)
                    text = "; ".join(f"{k}: {v}" for k, v in inner)
                    if text:
                        pairs.append((key, text))
                else:
                    pairs.append((key, _fmt_scalar(item)))
    else:
        val = _fmt_scalar(obj)
        if val:
            pairs.append((prefix, val))
    return [(k, v) for k, v in pairs if v != ""]


def _parse_json(path: Path) -> list[ParsedUnit]:
    text = _read_text(path)
    try:
        data = json.loads(text)
    except Exception as exc:
        raise ParseError(f"Invalid JSON: {exc}") from exc

    records: list[tuple[str, list[tuple[str, str]]]] = []
    if isinstance(data, dict):
        base: list[tuple[str, str]] = []
        nested_lists: list[tuple[str, list]] = []
        for k, v in data.items():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                nested_lists.append((str(k), v))
            else:
                base.extend(_flatten_json(v, str(k)))
        if base:
            records.append(("overview", base))
        for key, items in nested_lists:
            for i, item in enumerate(items):
                records.append((f"{key}[{i}]", _flatten_json(item)))
    elif isinstance(data, list):
        for i, item in enumerate(data):
            records.append((f"[{i}]", _flatten_json(item)))
    else:
        records.append(("overview", _flatten_json(data, "value")))

    records = [(p, pairs) for p, pairs in records if pairs]
    if not records:
        raise ParseError("JSON file contains no readable fields")

    units: list[ParsedUnit] = []
    for idx, (rec_path, pairs) in enumerate(records, start=1):
        line = " | ".join(f"{k}: {v}" for k, v in pairs)
        ts_raw = None
        iso = None
        for k, v in pairs:
            kl = k.lower()
            if any(h in kl for h in ("timestamp", "datetime", "date_time", "created_at", "occurred_at", ".time", ".date")):
                parsed = parse_datetime_string(v)
                if parsed:
                    ts_raw = v
                    iso = parsed
                    break
        if iso is None:
            iso = parse_datetime_string(line)
        location = f"Record {idx}" if rec_path == "overview" else f"Record {idx} · {rec_path}"
        units.append(
            ParsedUnit(
                text=line,
                doc_type="json",
                structured=True,
                record_id=rec_path,
                timestamp=ts_raw,
                timestamp_iso=iso,
                source_location=location,
            )
        )
    return units


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def parse_and_chunk(path: str | Path, file_type: str) -> tuple[list[ChunkData], list[str]]:
    """Parse an evidence file and return (chunks, warnings)."""
    path = Path(path)
    file_type = file_type.upper()
    warnings: list[str] = []
    if file_type == "PDF":
        units = _parse_pdf(path, warnings)
    elif file_type == "TXT":
        units = _parse_chat_or_txt(path)
    elif file_type == "LOG":
        units = _parse_log(path)
    elif file_type == "CSV":
        units = _parse_csv(path)
    elif file_type == "JSON":
        units = _parse_json(path)
    else:
        raise ParseError(f"Unsupported file type: {file_type}")
    chunks = chunk_units(units)
    if not chunks:
        raise ParseError("No content could be extracted from the file")
    return chunks, warnings


def preview_file(path: str | Path, file_type: str) -> dict:
    """Return a structured preview for the original-document viewer.

    The viewer uses this to render the original document with highlightable
    excerpts (PDF page text grouped by page, CSV as a table, JSON pretty, logs
    and text with line numbers, chats grouped by line).
    """
    path = Path(path)
    file_type = file_type.upper()
    if file_type == "PDF":
        try:
            import pymupdf
        except Exception:  # pragma: no cover
            import fitz as pymupdf  # type: ignore
        doc = pymupdf.open(str(path))
        pages = []
        try:
            for pno, page in enumerate(doc, start=1):
                pages.append({"page": pno, "text": page.get_text("text") or ""})
        finally:
            doc.close()
        return {"kind": "pages", "pages": pages}
    text = _read_text(path).replace("\r\n", "\n").replace("\r", "\n")
    if file_type == "CSV":
        rows = list(csv.reader(text.splitlines()))
        rows = [r for r in rows if any((c or "").strip() for c in r)]
        header = rows[0] if rows else []
        return {
            "kind": "csv",
            "columns": [h.strip() for h in header],
            "rows": [{"row": i + 1, "line": i + 2, "cells": r} for i, r in enumerate(rows[1:])],
        }
    if file_type == "JSON":
        try:
            data = json.loads(text)
            pretty = json.dumps(data, indent=2, ensure_ascii=False)
        except Exception:
            pretty = text
        return {"kind": "code", "lines": pretty.split("\n")}
    return {"kind": "lines", "lines": text.split("\n")}
