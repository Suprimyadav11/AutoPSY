"""Background case analysis: timeline extraction, entity extraction and
potential contradiction detection.

All results are source-linked (file, page/line/record, chunk, excerpt) and stored
per case. Contradictions are always described as investigative leads, never proof.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from ..ai.text_utils import truncate
from ..config import get_settings
from ..models import Case, Chunk, Contradiction, Entity, EvidenceFile, TimelineEvent
from .timeparse import find_dates, find_time_mentions, iso_time_display, iso_to_display

DOOR_RE = re.compile(r"\bDOOR_[A-Z0-9_]+\b")
IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
FROM_ORG_RE = re.compile(r"\bFrom:\s*([A-Z][A-Za-z .&'\-]{2,40}?)\s*<")
LEAVE_RE = re.compile(r"\b(left|leave|leaving|departed|depart|departure|went home|gone home|exited|checked out)\b", re.IGNORECASE)

LOCATION_KEYS = {"location", "room", "building", "location.room", "location.building", "area", "zone", "place"}
ORG_KEYS = {"reported_by", "organization", "department", "company", "agency", "unit"}
DOOR_KEY_HINTS = ("door", "reader", "device", "gate")
ID_KEYS = ("user_id", "employee_id", "badge_id", "person_id", "userid", "emp_id")
NAME_KEYS = ("name", "person_name", "full_name", "employee_name", "user_name")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def _parse_pairs(text: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for part in (text or "").split(" | "):
        if ": " in part:
            k, v = part.split(": ", 1)
            pairs.append((k.strip(), v.strip()))
    return pairs


def _mention(ch: dict[str, Any]) -> dict[str, Any]:
    return {
        "file_id": ch.get("file_id"),
        "file_name": ch.get("filename", ""),
        "chunk_id": ch.get("id"),
        "source_location": ch.get("source_location", ""),
        "excerpt": truncate(ch.get("text", ""), 220),
    }


class _EntityBuilder:
    def __init__(self) -> None:
        self.entities: dict[tuple[str, str], dict[str, Any]] = {}
        self.alias_to_person: dict[str, tuple[str, str]] = {}

    def add(self, etype: str, name: str, aliases: list[str] | None = None, mention: dict | None = None) -> dict[str, Any]:
        name = re.sub(r"\s+", " ", (name or "").strip()).strip(" .,;:")
        if not name or len(name) < 2:
            return {}
        norm = _norm(name)
        key = (etype, norm)
        ent = self.entities.get(key)
        if ent is None:
            ent = {
                "name": name,
                "type": etype,
                "normalized_name": norm,
                "aliases": [name],
                "_alias_lower": {norm},
                "mentions": [],
                "_chunk_ids": set(),
            }
            self.entities[key] = ent
        for alias in [name] + (aliases or []):
            alias = re.sub(r"\s+", " ", (alias or "").strip()).strip(" .,;:")
            if not alias or len(alias) < 2:
                continue
            low = _norm(alias)
            if low not in ent["_alias_lower"]:
                ent["_alias_lower"].add(low)
                ent["aliases"].append(alias)
        if etype == "person":
            for alias in ent["aliases"]:
                self.alias_to_person.setdefault(_norm(alias), key)
        if mention:
            self.add_mention(ent, mention)
        return ent

    def add_mention(self, ent: dict[str, Any], mention: dict[str, Any]) -> None:
        cid = mention.get("chunk_id")
        if cid in ent["_chunk_ids"]:
            return
        if len(ent["mentions"]) >= 40:
            return
        ent["_chunk_ids"].add(cid)
        ent["mentions"].append(mention)

    def find_person(self, alias: str) -> dict[str, Any] | None:
        key = self.alias_to_person.get(_norm(alias))
        if key is None:
            return None
        return self.entities.get(key)


def extract_entities(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    b = _EntityBuilder()

    # ---- Pass 1: structured records (JSON first so name ↔ ID mappings are
    # known before CSV/log rows mention the bare identifiers) ----------------
    ordered = [ch for ch in chunks if ch.get("doc_type") == "json"] + [
        ch for ch in chunks if ch.get("doc_type") == "csv"
    ]
    for ch in ordered:
        pairs = _parse_pairs(ch.get("text", ""))
        if not pairs:
            continue
        kv = {k.lower(): v for k, v in pairs}
        mention = _mention(ch)
        doors: list[str] = []
        room_locs: list[str] = []

        if ch.get("doc_type") == "json":
            name = next((kv[k] for k in NAME_KEYS if kv.get(k)), None)
            pid = next((kv[k] for k in ID_KEYS if kv.get(k)), None)
            if name and (pid or "role" in kv or "statement" in kv or "employee_id" in kv):
                aliases = [name]
                if pid:
                    aliases.append(pid)
                first = name.split()[0]
                if len(first) >= 3:
                    aliases.append(first)
                b.add("person", name, aliases, mention)

        for k, v in pairs:
            kl = k.lower()
            if not v or len(v) > 90:
                continue
            if DOOR_RE.fullmatch(v.strip()) or (any(h in kl for h in DOOR_KEY_HINTS) and re.search(r"[A-Z0-9_]{3,}", v)):
                b.add("device", v, [v], mention)
                doors.append(v)
            elif kl in LOCATION_KEYS:
                b.add("location", v, [v], mention)
                # Only room-level locations are cross-linked with doors; a
                # building alias on a door reader would create false matches.
                if kl not in ("building", "location.building"):
                    room_locs.append(v)
            elif kl in ORG_KEYS and len(v) <= 60:
                b.add("organization", v, [v], mention)
            elif kl in ID_KEYS and v.strip():
                person = b.find_person(v)
                if person:
                    b.add_mention(person, mention)
                else:
                    b.add("identifier", v.strip(), [v.strip()], mention)
            elif kl in ("sender", "author", "from") and v and len(v) <= 60:
                person = b.find_person(v)
                if person:
                    b.add_mention(person, mention)
                else:
                    b.add("person", v, [v], mention)
        # Cross-link doors and room-level locations that co-occur in the same record.
        for loc in room_locs:
            for door in doors:
                loc_ent = b.entities.get(("location", _norm(loc)))
                door_ent = b.entities.get(("device", _norm(door)))
                if loc_ent and door_ent:
                    if _norm(door) not in loc_ent["_alias_lower"]:
                        loc_ent["_alias_lower"].add(_norm(door))
                        loc_ent["aliases"].append(door)
                    if _norm(loc) not in door_ent["_alias_lower"]:
                        door_ent["_alias_lower"].add(_norm(loc))
                        door_ent["aliases"].append(loc)

    # ---- Chat senders ------------------------------------------------------
    for ch in chunks:
        if ch.get("doc_type") == "chat" and ch.get("sender"):
            sender = ch["sender"].strip()
            person = b.find_person(sender)
            if person:
                b.add_mention(person, _mention(ch))
            else:
                b.add("person", sender, [sender], _mention(ch))

    # ---- Pass 2: scan every chunk for patterns and known aliases ----------
    for ch in chunks:
        text = ch.get("text", "") or ""
        mention = _mention(ch)

        for m in IP_RE.finditer(text):
            ip = m.group(0)
            if all(0 <= int(p) <= 255 for p in ip.split(".")):
                b.add("ip", ip, [ip], mention)
        for m in EMAIL_RE.finditer(text):
            b.add("email", m.group(0).lower(), [m.group(0).lower()], mention)
        for m in DOOR_RE.finditer(text):
            b.add("device", m.group(0), [m.group(0)], mention)
        for m in FROM_ORG_RE.finditer(text):
            org = m.group(1).strip()
            if len(org) >= 3 and not b.find_person(org):
                b.add("organization", org, [org], mention)

        # Known aliases (names, IDs, locations, devices, organisations)
        lower_text = text.lower()
        for key, ent in list(b.entities.items()):
            if ent["type"] in ("identifier", "email", "ip"):
                continue
            for alias in list(ent["aliases"]):
                a_low = alias.lower()
                if len(a_low) < 3 and not a_low.isdigit():
                    continue
                if len(a_low) > 60:
                    continue
                pattern = r"(?<![a-z0-9_])" + re.escape(a_low) + r"(?![a-z0-9_])"
                if re.search(pattern, lower_text):
                    b.add_mention(ent, mention)
                    break

    results: list[dict[str, Any]] = []
    for ent in b.entities.values():
        if not ent["mentions"]:
            continue
        results.append(
            {
                "name": ent["name"],
                "normalized_name": ent["normalized_name"],
                "type": ent["type"],
                "aliases": ent["aliases"],
                "mentions": ent["mentions"],
                "mention_count": len(ent["mentions"]),
            }
        )
    type_order = {"person": 0, "location": 1, "device": 2, "ip": 3, "organization": 4, "email": 5, "identifier": 6}
    results.sort(key=lambda e: (type_order.get(e["type"], 9), -e["mention_count"], e["name"].lower()))
    return results


# --------------------------------------------------------------------------- #
# Timeline
# --------------------------------------------------------------------------- #
def _person_id_map(entities: list[dict[str, Any]]) -> dict[str, tuple[str, str]]:
    """Map identifier aliases (badge numbers) → (display_name, id)."""
    out: dict[str, tuple[str, str]] = {}
    for ent in entities:
        if ent["type"] != "person":
            continue
        ids = [a for a in ent["aliases"] if re.search(r"\d", a) and len(a) <= 16]
        for id_alias in ids:
            out[id_alias.lower()] = (ent["name"], id_alias)
    return out


def _actor_display(raw: str | None, id_map: dict[str, tuple[str, str]]) -> str | None:
    if not raw:
        return None
    hit = id_map.get(str(raw).strip().lower())
    if hit:
        return f"{hit[0]} (ID: {hit[1]})"
    return str(raw)


def _file_default_date(chunks: list[dict[str, Any]]) -> dict[str, str]:
    """Determine a default date for prose time normalisation, per file."""
    out: dict[str, str] = {}
    for ch in chunks:
        fid = ch.get("file_id")
        if fid in out:
            continue
        if ch.get("timestamp_iso") and len(ch["timestamp_iso"]) >= 10:
            out[fid] = ch["timestamp_iso"][:10]
            continue
        dates = find_dates(ch.get("text", "") or "")
        if dates:
            out[fid] = dates[0]
    return out


def extract_timeline(
    chunks: list[dict[str, Any]],
    entities: list[dict[str, Any]],
    incident_date: str | None = None,
) -> list[dict[str, Any]]:
    id_map = _person_id_map(entities)
    file_dates = _file_default_date(chunks)
    fallback_date = incident_date or (next(iter(file_dates.values()), None))
    events: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add_event(**kw) -> None:
        key = (kw.get("chunk_id") or "", kw.get("timestamp_iso") or kw.get("original_value") or kw.get("title"))
        if key in seen:
            return
        seen.add(key)
        events.append(kw)

    for ch in chunks:
        text = (ch.get("text") or "").strip()
        if not text:
            continue
        doc_type = ch.get("doc_type") or "prose"
        iso = ch.get("timestamp_iso")
        base = {
            "file_id": ch.get("file_id"),
            "file_name": ch.get("filename", ""),
            "chunk_id": ch.get("id"),
            "source_location": ch.get("source_location", ""),
            "excerpt": truncate(text, 320),
            "verified": True,
        }

        has_time = bool(iso and "T" in iso)
        if doc_type in ("csv", "log", "json", "chat") and has_time:
            pairs = _parse_pairs(text) if doc_type in ("csv", "json") else []
            kv = {k.lower(): v for k, v in pairs}
            title = text
            description = text
            actor = None
            location = None
            category = "event"
            if doc_type == "csv":
                raw_actor = next((kv[k] for k in ID_KEYS if kv.get(k)), None) or kv.get("user") or kv.get("name")
                actor = _actor_display(raw_actor, id_map)
                location = kv.get("location") or kv.get("room")
                action = kv.get("event") or kv.get("action") or kv.get("status")
                if action:
                    category = "access" if re.search(r"entry|exit|access|login|log", action, re.I) else "event"
                title = " — ".join(x for x in [actor, f"{location} {action}".strip()] if x) or truncate(text, 80)
                description = text
            elif doc_type == "chat":
                sender = ch.get("sender")
                actor = sender
                category = "communication"
                message = re.sub(
                    r"^\[?[^\]]{0,40}?\]?\s*(?:[-–—]\s*)?[A-Za-z][A-Za-z .'\-]{0,30}?:\s*", "", text, count=1
                ).strip() or text
                title = f"{sender}: {truncate(message, 90)}" if sender else truncate(message, 90)
                description = text
            elif doc_type == "json":
                name = next((kv[k] for k in NAME_KEYS if kv.get(k)), None)
                action = (
                    kv.get("event")
                    or kv.get("action")
                    or kv.get("title")
                    or kv.get("summary")
                    or kv.get("statement_summary")
                )
                location = kv.get("location.room") or kv.get("location") or kv.get("room")
                actor = name
                title = " — ".join(x for x in [name, truncate(action, 80) if action else None] if x) or truncate(text, 90)
                description = text
            else:  # log
                category = "log"
                title = truncate(text, 90)
                description = text
            add_event(
                timestamp_iso=iso,
                timestamp_display=iso_to_display(iso),
                original_value=ch.get("timestamp") or "",
                title=title,
                description=description,
                actor=actor,
                location=location,
                category=category,
                **base,
            )
            continue

        if doc_type in ("csv", "log", "json"):
            # Structured record without a usable time: not a timeline event.
            continue

        if doc_type == "chat" and not ch.get("sender"):
            continue

        # Prose: find sentences containing clock times (e.g. "left the building at 9:00 PM").
        default_date = file_dates.get(ch.get("file_id")) or fallback_date
        sentences = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text))
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            s_dates = find_dates(sentence)
            s_date = s_dates[0] if s_dates else default_date
            mentions = find_time_mentions(sentence, s_date)
            if not mentions:
                continue
            # Prefer the mention closest to a leave/access verb
            verb = LEAVE_RE.search(sentence)
            chosen = mentions[0]
            if verb:
                chosen = min(mentions, key=lambda m: abs(m.get("pos", 0) - verb.start()))
            m_iso = chosen["iso"]
            if not m_iso:
                # time-only without any date context → keep display only, no ISO sort
                m_iso = None
            actor = None
            for ent in entities:
                if ent["type"] == "person":
                    for alias in ent["aliases"]:
                        if len(alias) >= 3 and re.search(r"(?<![a-z])" + re.escape(alias.lower()) + r"(?![a-z])", sentence.lower()):
                            actor = ent["name"]
                            break
                if actor:
                    break
            add_event(
                timestamp_iso=m_iso,
                timestamp_display=iso_to_display(m_iso) if m_iso else chosen["raw"],
                original_value=chosen["raw"],
                title=truncate(sentence, 110),
                description=sentence,
                actor=actor,
                location=None,
                category="statement" if verb else "event",
                **base,
            )

    def sort_key(ev: dict[str, Any]) -> tuple:
        iso = ev.get("timestamp_iso")
        return (iso is None, iso or "", ev.get("file_name", ""), ev.get("source_location", ""))

    events.sort(key=sort_key)
    for i, ev in enumerate(events):
        ev["sort_index"] = i
    return events


# --------------------------------------------------------------------------- #
# Potential contradictions (local heuristic)
# --------------------------------------------------------------------------- #
def detect_contradictions(
    chunks: list[dict[str, Any]],
    entities: list[dict[str, Any]],
    timeline: list[dict[str, Any]],
    incident_date: str | None = None,
) -> list[dict[str, Any]]:
    """Find statements about leaving/absence that conflict with later access records.

    Results are investigative leads, not proof of wrongdoing.
    """
    id_map = _person_id_map(entities)
    if not id_map:
        return []
    file_dates = _file_default_date(chunks)
    fallback_date = incident_date or (next(iter(file_dates.values()), None))
    persons = [e for e in entities if e["type"] == "person"]
    contradictions: list[dict[str, Any]] = []
    used_statements: set[str] = set()

    for ch in chunks:
        if (ch.get("doc_type") or "prose") not in ("prose", "chat"):
            continue
        text = re.sub(r"\s+", " ", ch.get("text") or "").strip()
        if not text:
            continue
        default_date = file_dates.get(ch.get("file_id")) or fallback_date
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            sentence = sentence.strip()
            if not sentence or not LEAVE_RE.search(sentence):
                continue
            if sentence in used_statements:
                continue
            s_dates = find_dates(sentence)
            s_date = s_dates[0] if s_dates else default_date
            mentions = find_time_mentions(sentence, s_date)
            mentions = [m for m in mentions if m.get("iso")]
            if not mentions:
                continue
            # Time mentioned together with the leave verb
            claimed = mentions[0]
            claimed_iso = claimed["iso"]

            # Identify the subject person: alias in sentence, else the single person in chunk, else self-reference via name in doc.
            subject = None
            low = sentence.lower()
            for ent in persons:
                for alias in ent["aliases"]:
                    if len(alias) >= 3 and not alias.isdigit() and re.search(
                        r"(?<![a-z])" + re.escape(alias.lower()) + r"(?![a-z])", low
                    ):
                        subject = ent
                        break
                if subject:
                    break
            if subject is None:
                # self-reference ("I left ...") → look for the person named in the chunk
                chunk_low = text.lower()
                candidates = []
                for ent in persons:
                    if any(
                        len(a) >= 3 and re.search(r"(?<![a-z])" + re.escape(a.lower()) + r"(?![a-z])", chunk_low)
                        for a in ent["aliases"]
                    ):
                        candidates.append(ent)
                if len(candidates) == 1:
                    subject = candidates[0]
            if subject is None:
                continue
            # Require self-reference in first person ("I left") or explicit subject name in sentence
            if not re.search(r"\b(i|my|me|we|our)\b", low):
                name_in_sentence = any(
                    len(a) >= 3 and re.search(r"(?<![a-z])" + re.escape(a.lower()) + r"(?![a-z])", low)
                    for a in subject["aliases"]
                    if not a.isdigit()
                )
                if not name_in_sentence:
                    continue

            ids = [a for a in subject["aliases"] if re.search(r"\d", a) and len(a) <= 16]
            if not ids:
                continue
            ids_low = [i.lower() for i in ids]

            # Look for later access records linked to this person's identifier(s).
            later: list[tuple[str, dict[str, Any]]] = []
            for ev in timeline:
                ev_iso = ev.get("timestamp_iso")
                if not ev_iso or "T" not in ev_iso or ev_iso <= claimed_iso:
                    continue
                if ev.get("category") not in ("access", "log", "event", "json"):
                    continue
                excerpt_low = (ev.get("excerpt") or "").lower()
                if any(re.search(r"(?<![a-z0-9_])" + re.escape(i) + r"(?![a-z0-9_])", excerpt_low) for i in ids_low):
                    later.append((ev_iso, ev))
            if not later:
                continue
            later.sort(key=lambda x: x[0])
            # Ignore records within a 15 minute tolerance of the claimed time
            from datetime import datetime, timedelta

            try:
                claimed_dt = datetime.strptime(claimed_iso, "%Y-%m-%dT%H:%M:%S")
            except ValueError:
                continue
            later = [(iso, ev) for iso, ev in later if datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S") > claimed_dt + timedelta(minutes=15)]
            if not later:
                continue
            ev_iso, ev = later[0]
            used_statements.add(sentence)
            person_id = ids[0]
            person_name = subject["name"]
            claimed_disp = f"{claimed['raw']}" if claimed.get("hour") is not None else claimed["raw"]
            from .timeparse import iso_time_display

            claimed_clock = iso_time_display(claimed_iso)
            ev_clock = iso_time_display(ev_iso)
            ev_title = ev.get("title") or ev.get("description") or "access record"
            details = (
                f"{person_name} states in {ch.get('filename', 'a case document')} ({ch.get('source_location', '')}) that they "
                f"left at {claimed_clock} ({claimed_iso[:10]}). However, {ev.get('file_name', 'a case file')} "
                f"({ev.get('source_location', '')}) records {ev_title} for ID {person_id} at {ev_clock} ({ev_iso[:10]})."
            )
            description = (
                f"{person_name}'s stated departure at {claimed_clock} conflicts with a recorded access event "
                f"for ID {person_id} at {ev_clock}."
            )
            contradictions.append(
                {
                    "title": "Access time conflict",
                    "description": description,
                    "details": details,
                    "status": "Open",
                    "sources": [
                        {
                            "label": "Statement",
                            "file_id": ch.get("file_id"),
                            "file_name": ch.get("filename", ""),
                            "chunk_id": ch.get("id"),
                            "source_location": ch.get("source_location", ""),
                            "excerpt": sentence,
                            "timestamp_iso": claimed_iso,
                        },
                        {
                            "label": "Access record",
                            "file_id": ev.get("file_id"),
                            "file_name": ev.get("file_name", ""),
                            "chunk_id": ev.get("chunk_id"),
                            "source_location": ev.get("source_location", ""),
                            "excerpt": ev.get("excerpt", ""),
                            "timestamp_iso": ev_iso,
                        },
                    ],
                }
            )
    return contradictions


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #
def chunk_rows_for_case(db: Session, case_id: str) -> list[dict[str, Any]]:
    rows = (
        db.query(Chunk, EvidenceFile.filename)
        .join(EvidenceFile, Chunk.file_id == EvidenceFile.id)
        .filter(Chunk.case_id == case_id)
        .order_by(EvidenceFile.uploaded_at, EvidenceFile.filename, Chunk.chunk_index)
        .all()
    )
    out: list[dict[str, Any]] = []
    for c, filename in rows:
        out.append(
            {
                "id": c.id,
                "file_id": c.file_id,
                "filename": filename,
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
        )
    return out


def run_case_analysis(db: Session, case: Case, commit: bool = True) -> dict[str, int]:
    """Recompute and store timeline, entities and potential contradictions for a case."""
    chunks = chunk_rows_for_case(db, case.id)
    incident_date = case.incident_date or None
    entities = extract_entities(chunks)
    timeline = extract_timeline(chunks, entities, incident_date)
    contradictions = detect_contradictions(chunks, entities, timeline, incident_date)

    # Replace previous analysis results for this case
    db.query(TimelineEvent).filter(TimelineEvent.case_id == case.id).delete()
    db.query(Entity).filter(Entity.case_id == case.id).delete()
    db.query(Contradiction).filter(Contradiction.case_id == case.id).delete()

    for ev in timeline:
        db.add(
            TimelineEvent(
                case_id=case.id,
                timestamp_iso=ev.get("timestamp_iso"),
                timestamp_display=ev.get("timestamp_display", ""),
                original_value=ev.get("original_value", ""),
                title=ev.get("title", ""),
                description=ev.get("description", ""),
                actor=ev.get("actor"),
                location=ev.get("location"),
                category=ev.get("category", "event"),
                file_id=ev.get("file_id"),
                file_name=ev.get("file_name", ""),
                chunk_id=ev.get("chunk_id"),
                source_location=ev.get("source_location", ""),
                excerpt=ev.get("excerpt", ""),
                verified=bool(ev.get("verified", True)),
                sort_index=ev.get("sort_index", 0),
            )
        )
    for ent in entities:
        db.add(
            Entity(
                case_id=case.id,
                name=ent["name"],
                normalized_name=ent["normalized_name"],
                type=ent["type"],
                aliases=ent["aliases"],
                mentions=ent["mentions"],
                mention_count=ent["mention_count"],
            )
        )
    for c in contradictions:
        db.add(
            Contradiction(
                case_id=case.id,
                title=c["title"],
                description=c["description"],
                details=c["details"],
                status=c.get("status", "Open"),
                sources=c["sources"],
            )
        )
    if commit:
        db.commit()
    return {"events": len(timeline), "entities": len(entities), "contradictions": len(contradictions)}
