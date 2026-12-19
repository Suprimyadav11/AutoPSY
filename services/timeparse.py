"""Timestamp extraction and normalisation.

Original timestamp text is always preserved; normalised ISO strings are added
where possible for sorting/search. Unparseable values are kept as-is.
"""
from __future__ import annotations

import re
from datetime import datetime

MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9,
    "sept": 9, "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}

ISO_DT_RE = re.compile(
    r"\b(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?(?:Z|\s*UTC|\s*GMT)?\b"
)
ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
MONTH_DATE_RE = re.compile(
    r"\b(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b",
    re.IGNORECASE,
)
DAY_MONTH_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?,?\s+(\d{4})\b",
    re.IGNORECASE,
)
SLASH_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
CLOCK_RE = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?|\b(\d{1,2})\s*(a\.?m\.?|p\.?m\.?)\b",
    re.IGNORECASE,
)


def _to_24h(hour: int, minute: int, meridiem: str | None) -> tuple[int, int] | None:
    if not (0 <= minute <= 59):
        return None
    if meridiem:
        m = meridiem.lower().replace(".", "")
        if not (1 <= hour <= 12):
            return None
        if m == "am":
            hour = 0 if hour == 12 else hour
        else:
            hour = 12 if hour == 12 else hour + 12
    elif not (0 <= hour <= 23):
        return None
    return hour, minute


def find_dates(text: str) -> list[str]:
    """Return ISO dates (YYYY-MM-DD) found in the text, in order of appearance."""
    found: list[tuple[int, str]] = []
    for m in ISO_DATE_RE.finditer(text or ""):
        try:
            datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            found.append((m.start(), f"{m.group(1)}-{m.group(2)}-{m.group(3)}"))
        except ValueError:
            pass
    for m in MONTH_DATE_RE.finditer(text or ""):
        month = MONTHS[m.group(1).lower()]
        day, year = int(m.group(2)), int(m.group(3))
        try:
            datetime(year, month, day)
            found.append((m.start(), f"{year:04d}-{month:02d}-{day:02d}"))
        except ValueError:
            pass
    for m in DAY_MONTH_RE.finditer(text or ""):
        month = MONTHS[m.group(2).lower()]
        day, year = int(m.group(1)), int(m.group(3))
        try:
            datetime(year, month, day)
            found.append((m.start(), f"{year:04d}-{month:02d}-{day:02d}"))
        except ValueError:
            pass
    for m in SLASH_DATE_RE.finditer(text or ""):
        month, day, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            datetime(year, month, day)
            found.append((m.start(), f"{year:04d}-{month:02d}-{day:02d}"))
        except ValueError:
            pass
    found.sort(key=lambda x: x[0])
    seen: list[str] = []
    for _, d in found:
        if d not in seen:
            seen.append(d)
    return seen


def parse_datetime_string(value: str, default_date: str | None = None) -> str | None:
    """Parse a structured timestamp/date cell into ISO ``YYYY-MM-DDTHH:MM:SS``.

    Returns a date-only ISO (``YYYY-MM-DD``) when no time is present, else None.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    m = ISO_DT_RE.search(text)
    if m:
        y, mo, d, h, mi, s = m.groups()
        try:
            dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
            return dt.strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            pass
    dates = find_dates(text)
    date_part = dates[0] if dates else default_date
    # explicit clock time within the cell
    clock = _extract_clock(text)
    if date_part and clock:
        hour, minute, _ = clock
        y, mo, d = (int(x) for x in date_part.split("-"))
        return datetime(y, mo, d, hour, minute, 0).strftime("%Y-%m-%dT%H:%M:%S")
    if dates:
        return dates[0]
    return None


def _extract_clock(text: str) -> tuple[int, int, str] | None:
    """First clock time in text → (24h hour, minute, original raw)."""
    for m in CLOCK_RE.finditer(text or ""):
        raw = m.group(0).strip()
        try:
            if m.group(1) is not None:
                hour_s, minute_s, _, meridiem = m.group(1), m.group(2), m.group(3), m.group(4)
                if meridiem is None and int(hour_s) > 23:
                    continue
                hm = _to_24h(int(hour_s), int(minute_s), meridiem)
            else:
                hm = _to_24h(int(m.group(5)), 0, m.group(6))
        except (TypeError, ValueError):
            continue
        if hm:
            return hm[0], hm[1], raw
    return None


def find_time_mentions(text: str, default_date: str | None = None) -> list[dict]:
    """Find clock times in prose (e.g. "9:00 PM") and normalise using a date context."""
    results: list[dict] = []
    for m in CLOCK_RE.finditer(text or ""):
        raw = m.group(0).strip()
        try:
            if m.group(1) is not None:
                hour_s, minute_s, meridiem = m.group(1), m.group(2), m.group(4)
                if meridiem is None and int(hour_s) > 23:
                    continue
                hm = _to_24h(int(hour_s), int(minute_s), meridiem)
            else:
                hm = _to_24h(int(m.group(5)), 0, m.group(6))
        except (TypeError, ValueError):
            continue
        if not hm:
            continue
        hour, minute = hm
        iso = None
        if default_date:
            iso = f"{default_date}T{hour:02d}:{minute:02d}:00"
        results.append({"raw": raw, "hour": hour, "minute": minute, "iso": iso, "date": default_date, "pos": m.start()})
    return results


def iso_to_display(iso: str | None) -> str:
    """'2025-04-12T22:32:00' → 'Apr 12, 2025 · 10:32 PM'."""
    if not iso:
        return ""
    try:
        if len(iso) == 10:
            dt = datetime.strptime(iso, "%Y-%m-%d")
            return dt.strftime("%b %d, %Y")
        dt = datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")
        return dt.strftime("%b %d, %Y · %I:%M %p").replace(" 0", " ")
    except ValueError:
        return iso


def iso_time_display(iso: str | None) -> str:
    """'2025-04-12T22:32:00' → '10:32 PM'."""
    if not iso:
        return ""
    try:
        dt = datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")
        return dt.strftime("%I:%M %p").lstrip("0")
    except ValueError:
        return iso
