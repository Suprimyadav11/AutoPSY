"""Lightweight text utilities shared by retrieval, reranking and local AI fallbacks.

These helpers are intentionally dependency-free so the local (no API key) mode works
out of the box. They provide tokenisation that preserves identifiers (IPs, badge
numbers, door IDs, timestamps), light stemming, a small synonym table, and
sentence splitting used for extractive answering and verification.
"""
from __future__ import annotations

import re
from functools import lru_cache

TOKEN_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:/\-@]*")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])|(?<=[。！？])\s*")

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "then", "than", "so", "of", "to", "in", "on", "at",
    "by", "for", "with", "about", "against", "between", "into", "through", "during", "before", "after",
    "above", "below", "from", "up", "down", "out", "off", "over", "under", "again", "further", "once",
    "is", "are", "was", "were", "be", "been", "being", "am", "do", "does", "did", "doing", "have", "has",
    "had", "having", "will", "would", "shall", "should", "can", "could", "may", "might", "must", "i",
    "me", "my", "we", "our", "you", "your", "he", "him", "his", "she", "her", "it", "its", "they", "them",
    "their", "this", "that", "these", "those", "there", "here", "what", "which", "who", "whom", "whose",
    "when", "where", "why", "how", "any", "some", "all", "each", "every", "both", "few", "more", "most",
    "other", "such", "no", "nor", "not", "only", "own", "same", "too", "very", "just", "also", "as",
    "tell", "show", "find", "give", "list", "please", "did", "does", "happen", "happened", "regarding",
}

# Synonym groups are stored as stemmed canonical forms.
_SYNONYM_GROUPS = [
    ["enter", "entr", "entered", "entering", "enters", "entry", "access", "accessed", "swipe", "swiped",
     "badge", "tapped", "arriv", "arrive", "arrived", "arrival", "checkin"],
    ["leave", "left", "exit", "exited", "exiting", "depart", "departed", "departure", "leav", "went home"],
    ["say", "said", "tell", "told", "mention", "mentioned", "state", "stated", "claim", "claimed", "wrote", "write"],
    ["vehicle", "car", "truck", "van", "bike", "bicycle", "motorcycle", "drove", "drive", "driven", "ride", "rode", "vehicle"],
    ["stay", "stayed", "staying", "remain", "remained", "late", "overtime"],
    ["work", "working", "job", "shift", "audit", "task"],
    ["building", "facility", "office", "premises", "site"],
    ["location", "place", "area", "room", "zone"],
    ["person", "people", "individual", "suspect", "witness", "employee", "staff", "worker"],
    ["record", "logged", "log", "entry", "event", "recorded"],
    ["talk", "chat", "conversation", "message", "messages", "text", "texted"],
    ["email", "emails", "mail", "correspondence"],
    ["conflict", "contradiction", "inconsistent", "discrepancy", "mismatch"],
    ["use", "used", "using", "utilize", "utilized"],
    ["time", "timestamp", "when", "hour"],
    ["badge", "card", "keycard", "credential"],
]


def stem(word: str) -> str:
    """Very light stemmer good enough for retrieval heuristics."""
    w = word.lower().strip(".,;:!?\"'()[]{}")
    if len(w) <= 3:
        return w
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("sses"):
        w = w[:-2]
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")) and len(w) > 3:
        w = w[:-1]
    for suffix, repl in (
        ("ational", "at"),
        ("ization", "iz"),
        ("fulness", "ful"),
        ("ousness", "ous"),
        ("iveness", "ive"),
        ("tional", "tion"),
        ("ing", ""),
        ("edly", ""),
        ("ed", ""),
        ("ment", ""),
        ("ness", ""),
        ("tion", "t"),
        ("sion", "s"),
        ("able", ""),
        ("ible", ""),
        ("ally", "al"),
        ("ly", ""),
    ):
        if len(w) - len(suffix) >= 3 and w.endswith(suffix):
            w = w[: -len(suffix)] + repl
            break
    if len(w) > 3 and w.endswith("e"):
        w = w[:-1]
    if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "lsz":
        w = w[:-1]
    return w


def _synonym_index() -> dict[str, set[str]]:
    index: dict[str, set[str]] = {}
    for group in _SYNONYM_GROUPS:
        stems = {stem(x) for x in group} | {x for x in group if " " in x}
        for s in stems:
            index.setdefault(s, set()).update(stems)
    return index


SYNONYMS = _synonym_index()


def expand_stem(s: str) -> set[str]:
    return SYNONYMS.get(s, {s}) | {s}


def tokenize(text: str) -> list[str]:
    """Tokenise preserving identifiers and dates/timestamps."""
    text = text or ""
    tokens: list[str] = []
    for raw in TOKEN_RE.findall(text):
        tok = raw.strip("._-/:@").lower()
        if not tok:
            continue
        tokens.append(tok)
        # Add sub-tokens for identifiers such as DOOR_LAB_4, 2025-04-12, 10:30
        if any(sep in tok for sep in ("_", "-", ".", "/", ":", "@")):
            parts = re.split(r"[_\-./:@]+", tok)
            for p in parts:
                if p and p != tok and len(p) >= 1:
                    tokens.append(p)
        # Split alpha-numeric mixes such as user7843 or 7843a
        if re.search(r"[a-z]", tok) and re.search(r"\d", tok):
            for p in re.findall(r"[a-z]+|\d+", tok):
                if p != tok:
                    tokens.append(p)
    return tokens


def content_terms(text: str) -> list[str]:
    """Distinct stemmed content terms for a query (stopwords removed, order preserved)."""
    seen: set[str] = set()
    out: list[str] = []
    for tok in tokenize(text):
        if tok in STOPWORDS or len(tok) < 2 and not tok.isdigit():
            continue
        if tok in {"pm", "am"}:
            # keep am/pm attached to adjacent numbers is complex; treat as non-content
            continue
        s = stem(tok)
        if not s or s in STOPWORDS:
            continue
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


def is_identifier(tok: str) -> bool:
    """True for rare, exact-match style tokens (IDs, numbers, IPs, door codes)."""
    return bool(re.search(r"\d", tok)) or "_" in tok or "." in tok or ":" in tok


def doc_term_index(text: str) -> tuple[set[str], set[str]]:
    """Return (raw token set, expanded stem set) for a document."""
    toks = set(tokenize(text))
    stems: set[str] = set()
    for t in toks:
        s = stem(t)
        stems.update(expand_stem(s))
    return toks, stems


def term_in_doc(term: str, raw: set[str], stems: set[str]) -> bool:
    if is_identifier(term) or len(term) <= 2:
        # exact matching for identifiers; also accept stem-expanded form
        return term in raw or term in stems
    return term in stems or any(v in stems for v in expand_stem(term)) or term in raw


def split_sentences(text: str) -> list[str]:
    """Split into sentences; line breaks are treated as unit boundaries (PDF/TXT lines)."""
    text = (text or "").strip()
    if not text:
        return []
    out: list[str] = []
    for line in re.split(r"\n+", text):
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in SENTENCE_RE.split(line) if p and p.strip()]
        out.extend(parts or [line])
    return out or [text]


def truncate(text: str, length: int = 240) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= length:
        return text
    return text[: length - 1].rstrip() + "…"


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def verbatim_in(excerpt: str, source: str) -> bool:
    """Whitespace/case-insensitive containment used for verbatim excerpt checks."""
    if not excerpt:
        return False
    return normalize_ws(excerpt).strip(" .…\"'") in normalize_ws(source)


@lru_cache(maxsize=8192)
def _cached_stem(word: str) -> str:
    return stem(word)


# --------------------------------------------------------------------------- #
# Simple temporal constraints ("after 10 PM", "before 9 AM", "prior to 8 pm")
# --------------------------------------------------------------------------- #
TEMPORAL_RE = re.compile(r"\b(after|before|prior to|by)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", re.IGNORECASE)
ISO_TIME_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}[ T](\d{2}):(\d{2})")
CLOCK_TIME_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)\b", re.IGNORECASE)


def _to_minutes(hour: int, minute: int, meridiem: str) -> int | None:
    if not (1 <= hour <= 12) or not (0 <= minute <= 59):
        return None
    m = meridiem.lower().replace(".", "")
    if m == "am":
        h = 0 if hour == 12 else hour
    else:
        h = 12 if hour == 12 else hour + 12
    return h * 60 + minute


def extract_temporal_constraints(query: str) -> list[tuple[str, int]]:
    """Extract simple time constraints → list of (op, minutes since midnight)."""
    out: list[tuple[str, int]] = []
    for m in TEMPORAL_RE.finditer(query or ""):
        op_raw = m.group(1).lower()
        total = _to_minutes(int(m.group(2)), int(m.group(3) or 0), m.group(4))
        if total is None:
            continue
        out.append(("after" if op_raw == "after" else "before", total))
    return out


def time_satisfies(minutes: int, constraints: list[tuple[str, int]]) -> bool:
    for op, target in constraints:
        if op == "after" and not (minutes > target):
            return False
        if op == "before" and not (minutes < target):
            return False
    return True


def times_in_text(text: str) -> list[int]:
    """All clock times in text as minutes since midnight (ISO datetimes + 12h clock times)."""
    out: list[int] = []
    for m in ISO_TIME_RE.finditer(text or ""):
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            out.append(h * 60 + mi)
    for m in CLOCK_TIME_RE.finditer(text or ""):
        total = _to_minutes(int(m.group(1)), int(m.group(2) or 0), m.group(3))
        if total is not None:
            out.append(total)
    return out
