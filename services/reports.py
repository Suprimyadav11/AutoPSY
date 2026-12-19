"""PDF investigation report generation with ReportLab."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..config import get_settings
from ..models import Case, Contradiction, Entity, EvidenceFile, QueryRecord, ReportRecord, TimelineEvent, new_id, utcnow
from .audit import log_action, touch_case
from .timeparse import iso_to_display

TEAL = colors.HexColor("#0F766E")
SLATE = colors.HexColor("#0F172A")
MUTED = colors.HexColor("#64748B")
BORDER = colors.HexColor("#E2E8F0")
AMBER_BG = colors.HexColor("#FEF3C7")
AMBER_TEXT = colors.HexColor("#92400E")
SOFT_BG = colors.HexColor("#F1F5F9")
GREEN_BG = colors.HexColor("#E6F4EF")

ALL_SECTIONS = ["evidence", "qa", "timeline", "entities", "contradictions"]
LIMITATIONS = [
    "AutoPSY assists investigation; it does not determine guilt, prove that a statement is true, or replace professional judgment.",
    "A detected contradiction is an investigative lead, not proof of lying or wrongdoing. The investigator must assess explanations such as shared credentials, inaccurate timestamps or other context.",
    "A matching SHA-256 hash shows that a file has not changed since the hash was recorded. It does not prove that the file is authentic or truthful, and it does not independently establish a complete chain of custody.",
    "The abstention threshold is a tunable relevance threshold, not a universal confidence percentage.",
    "AutoPSY is evidence-grounded and hallucination-minimizing; it does not guarantee zero hallucination.",
    "Potential contradictions, timeline events and entities are extracted automatically and must be verified against the original evidence.",
]


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("T", parent=base["Title"], fontName="Helvetica-Bold", fontSize=22, leading=26, textColor=TEAL, alignment=0, spaceAfter=2),
        "subtitle": ParagraphStyle("ST", parent=base["Normal"], fontName="Helvetica", fontSize=10.5, leading=14, textColor=MUTED, spaceAfter=10),
        "h1": ParagraphStyle("H1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=13.5, leading=17, textColor=SLATE, spaceBefore=16, spaceAfter=6),
        "h2": ParagraphStyle("H2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=SLATE, spaceBefore=8, spaceAfter=3),
        "body": ParagraphStyle("B", parent=base["Normal"], fontName="Helvetica", fontSize=9.5, leading=13, textColor=SLATE, spaceAfter=4),
        "small": ParagraphStyle("S", parent=base["Normal"], fontName="Helvetica", fontSize=8, leading=11, textColor=MUTED, spaceAfter=2),
        "mono": ParagraphStyle("M", parent=base["Normal"], fontName="Courier", fontSize=7.6, leading=10, textColor=SLATE),
        "quote": ParagraphStyle("Q", parent=base["Normal"], fontName="Helvetica-Oblique", fontSize=9, leading=12.5, textColor=colors.HexColor("#334155"), leftIndent=10, spaceAfter=4),
        "cell": ParagraphStyle("C", parent=base["Normal"], fontName="Helvetica", fontSize=8.2, leading=10.8, textColor=SLATE),
        "cell_bold": ParagraphStyle("CB", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.2, leading=10.8, textColor=SLATE),
        "cell_head": ParagraphStyle("CH", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8, leading=10.5, textColor=colors.white),
        "warning": ParagraphStyle("W", parent=base["Normal"], fontName="Helvetica", fontSize=9, leading=12.5, textColor=AMBER_TEXT),
        "ok": ParagraphStyle("OK", parent=base["Normal"], fontName="Helvetica", fontSize=9, leading=12.5, textColor=TEAL),
    }


def _p(text: str, style) -> Paragraph:
    return Paragraph(escape(str(text or "")).replace("\n", "<br/>"), style)


def _table(rows: list[list], col_widths: list[float], header: bool = True) -> Table:
    t = Table(rows, colWidths=col_widths, repeatRows=1 if header else 0)
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), TEAL if header else SOFT_BG),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        for r in range(1, len(rows)):
            if r % 2 == 0:
                cmds.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#F8FAFC")))
    t.setStyle(TableStyle(cmds))
    return t


def _fmt_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


def generate_report(
    db,
    case: Case,
    sections: list[str] | None = None,
    query_ids: list[str] | None = None,
) -> ReportRecord:
    settings = get_settings()
    styles = _styles()
    chosen = [s for s in (sections or ALL_SECTIONS) if s in ALL_SECTIONS]
    if not chosen:
        chosen = list(ALL_SECTIONS)

    files = db.query(EvidenceFile).filter(EvidenceFile.case_id == case.id).order_by(EvidenceFile.uploaded_at).all()
    q = db.query(QueryRecord).filter(QueryRecord.case_id == case.id)
    if query_ids:
        q = q.filter(QueryRecord.id.in_(query_ids))
    queries = q.order_by(QueryRecord.created_at).all()
    events = db.query(TimelineEvent).filter(TimelineEvent.case_id == case.id).order_by(TimelineEvent.sort_index).all()
    entities = db.query(Entity).filter(Entity.case_id == case.id).order_by(Entity.type, Entity.name).all()
    contradictions = db.query(Contradiction).filter(Contradiction.case_id == case.id).order_by(Contradiction.created_at).all()

    generated = datetime.now(timezone.utc).replace(tzinfo=None)
    report_id = new_id()
    safe_name = re.sub(r"[^A-Za-z0-9]+", "_", case.name).strip("_") or "Case"
    filename = f"AutoPSY_{safe_name}_{generated.strftime('%Y%m%d_%H%M%S')}.pdf"
    out_dir = settings.reports_dir / case.id
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / filename

    story: list = []
    story.append(_p("AutoPSY — Investigation Report", styles["title"]))
    story.append(_p("Proof. Sources. You decide.", styles["subtitle"]))

    # Case summary box
    summary_rows = [
        [_p("Case", styles["cell_bold"]), _p(case.name, styles["cell"])],
        [_p("Case ID", styles["cell_bold"]), _p(case.id, styles["cell"])],
        [_p("Description", styles["cell_bold"]), _p(case.description or "—", styles["cell"])],
        [_p("Status", styles["cell_bold"]), _p(case.status, styles["cell"])],
        [_p("Incident date", styles["cell_bold"]), _p(case.incident_date or "—", styles["cell"])],
        [_p("Created by", styles["cell_bold"]), _p(case.created_by, styles["cell"])],
        [_p("Generated", styles["cell_bold"]), _p(generated.strftime("%B %d, %Y %I:%M %p") + " UTC", styles["cell"])],
    ]
    box = Table(summary_rows, colWidths=[1.15 * inch, 5.5 * inch])
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), SOFT_BG),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(box)
    story.append(Spacer(1, 8))
    disclaimer = Table([[Paragraph(
        "<b>Investigative assistance only.</b> AutoPSY does not determine guilt, prove that a statement is true, or replace "
        "professional judgment. Every finding in this report should be verified against the original evidence.",
        styles["warning"],
    )]], colWidths=[6.65 * inch])
    disclaimer.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), AMBER_BG),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#FDE68A")),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(disclaimer)

    # ---- Evidence files & hashes ------------------------------------------
    if "evidence" in chosen:
        story.append(_p("1. Evidence Files &amp; Integrity", styles["h1"]))
        if not files:
            story.append(_p("No evidence files have been uploaded to this case.", styles["body"]))
        else:
            header = [_p(h, styles["cell_head"]) for h in ["File", "Type", "Size", "Uploaded (UTC)", "SHA-256", "Status"]]
            rows = [header]
            for f in files:
                rows.append([
                    _p(f.filename, styles["cell_bold"]),
                    _p(f.file_type, styles["cell"]),
                    _p(_fmt_size(f.size_bytes), styles["cell"]),
                    _p(f.uploaded_at.strftime("%Y-%m-%d %H:%M") if f.uploaded_at else "", styles["cell"]),
                    _p(f.sha256, styles["mono"]),
                    _p(f.status.capitalize(), styles["cell"]),
                ])
            story.append(_table(rows, [1.25 * inch, 0.42 * inch, 0.55 * inch, 0.82 * inch, 2.66 * inch, 0.65 * inch]))
            story.append(Spacer(1, 4))
            story.append(_p(
                "SHA-256 hashes are recorded at upload. Re-verification compares the stored original against the recorded hash. "
                "A matching hash shows the file has not changed since hashing; it does not prove authenticity or truth.",
                styles["small"],
            ))

    # ---- Questions & answers ----------------------------------------------
    if "qa" in chosen:
        story.append(_p("2. Questions &amp; Verified Answers", styles["h1"]))
        if not queries:
            story.append(_p("No questions have been asked in this case yet.", styles["body"]))
        for n, rec in enumerate(queries, start=1):
            story.append(_p(f"Q{n}. {rec.question}", styles["h2"]))
            status_label = "Answered" if rec.status == "answered" else "Abstained"
            story.append(_p(
                f"Status: {status_label} · Relevance score: {rec.relevance_score:.2f} (threshold {rec.threshold:.2f}) · "
                f"Asked {rec.created_at.strftime('%Y-%m-%d %H:%M')} UTC",
                styles["small"],
            ))
            if rec.status == "answered" and rec.answer_text:
                story.append(_p(rec.answer_text, styles["body"]))
                for cit in rec.citations or []:
                    story.append(_p(
                        f"<b>[{escape(str(cit.get('id', '')))}]</b> {escape(str(cit.get('file', '')))} — "
                        f"{escape(str(cit.get('page_or_line', '')))} · Verified citation",
                        styles["small"],
                    ))
                    if cit.get("excerpt"):
                        story.append(_p(f"“{cit['excerpt']}”", styles["quote"]))
                contra = rec.contradiction or {}
                if contra.get("flag"):
                    story.append(_p(
                        f"Potential contradiction (investigative lead, not proof): {contra.get('explanation', '')} "
                        f"Sources: {', '.join(contra.get('sources') or [])}",
                        styles["warning"],
                    ))
                ver = rec.verification or {}
                if ver.get("executed"):
                    story.append(_p(
                        f"Faithfulness verification: {'passed' if ver.get('ok') else 'not passed'} — "
                        f"{ver.get('claims_kept', 0)}/{ver.get('claims_checked', 0)} claim(s) retained after checking citation IDs, "
                        "source metadata, verbatim excerpts and claim-to-source support.",
                        styles["small"],
                    ))
            else:
                story.append(_p(f"AutoPSY abstained: {rec.message or 'Insufficient evidence in the case file.'}", styles["body"]))
                related = rec.related_evidence or []
                if related:
                    story.append(_p("Related evidence — not an answer:", styles["small"]))
                    for item in related:
                        story.append(_p(
                            f"{item.get('file', '')} — {item.get('source_location', '')} (relevance {float(item.get('score') or 0):.2f})",
                            styles["small"],
                        ))
                        story.append(_p(f"“{item.get('excerpt', '')}”", styles["quote"]))
            story.append(Spacer(1, 4))

    # ---- Timeline -----------------------------------------------------------
    section_no = 3
    if "timeline" in chosen:
        story.append(_p(f"{section_no}. Chronological Timeline", styles["h1"]))
        section_no += 1
        if not events:
            story.append(_p("No timestamped events were extracted from the evidence.", styles["body"]))
        else:
            header = [_p(h, styles["cell_head"]) for h in ["Time", "Event", "Source"]]
            rows = [header]
            for ev in events:
                time_text = ev.timestamp_display or ev.original_value or "Time not stated"
                src = f"{ev.file_name} — {ev.source_location}" if ev.file_name else ev.source_location
                rows.append([_p(time_text, styles["cell_bold"]), _p(ev.title, styles["cell"]), _p(src, styles["cell"])])
            story.append(_table(rows, [1.25 * inch, 3.55 * inch, 1.55 * inch]))

    # ---- Entities -----------------------------------------------------------
    if "entities" in chosen:
        story.append(_p(f"{section_no}. Entities (source-linked)", styles["h1"]))
        section_no += 1
        if not entities:
            story.append(_p("No entities were extracted from the evidence.", styles["body"]))
        else:
            groups = [("person", "People"), ("location", "Locations"), ("device", "Devices"), ("ip", "IP addresses"), ("organization", "Organizations"), ("email", "Email addresses"), ("identifier", "Other identifiers")]
            for etype, label in groups:
                items = [e for e in entities if e.type == etype]
                if not items:
                    continue
                story.append(_p(label, styles["h2"]))
                header = [_p(h, styles["cell_head"]) for h in ["Name", "Aliases", "Mentions", "Sources"]]
                rows = [header]
                for e in items:
                    aliases = ", ".join(a for a in (e.aliases or []) if a != e.name)
                    srcs = sorted({f"{m.get('file_name', '')} ({m.get('source_location', '')})" for m in (e.mentions or [])})
                    rows.append([
                        _p(e.name, styles["cell_bold"]),
                        _p(aliases or "—", styles["cell"]),
                        _p(str(e.mention_count or 0), styles["cell"]),
                        _p("; ".join(srcs[:8]) + (" …" if len(srcs) > 8 else ""), styles["cell"]),
                    ])
                story.append(_table(rows, [1.15 * inch, 1.1 * inch, 0.55 * inch, 3.55 * inch]))

    # ---- Contradictions ---------------------------------------------------
    if "contradictions" in chosen:
        story.append(_p(f"{section_no}. Potential Contradictions — Investigative Leads", styles["h1"]))
        section_no += 1
        if not contradictions:
            story.append(_p("No potential contradictions were detected.", styles["body"]))
        for n, c in enumerate(contradictions, start=1):
            story.append(_p(f"{n}. {c.title} ({c.status})", styles["h2"]))
            story.append(_p(c.details or c.description, styles["body"]))
            for src in c.sources or []:
                story.append(_p(
                    f"{src.get('label', 'Source')}: {src.get('file_name', '')} — {src.get('source_location', '')}",
                    styles["small"],
                ))
                if src.get("excerpt"):
                    story.append(_p(f"“{src['excerpt']}”", styles["quote"]))
            story.append(_p("This is a potential contradiction and an investigative lead, not proof of lying or wrongdoing.", styles["small"]))

    # ---- Limitations --------------------------------------------------------
    story.append(_p("Limitations & Investigator Disclaimer", styles["h1"]))
    for item in LIMITATIONS:
        story.append(_p(f"• {item}", styles["body"]))

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(48, 30, f"AutoPSY · Investigation Report · {case.name}")
        canvas.drawRightString(letter[0] - 48, 30, f"Page {doc.page}")
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(48, 42, letter[0] - 48, 42)
        canvas.restoreState()

    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=letter,
        leftMargin=48,
        rightMargin=48,
        topMargin=48,
        bottomMargin=56,
        title=f"AutoPSY Investigation Report — {case.name}",
        author="AutoPSY",
    )
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)

    record = ReportRecord(
        id=report_id,
        case_id=case.id,
        filename=filename,
        stored_path=str(out_path),
        sections=chosen,
        size_bytes=out_path.stat().st_size,
        created_at=generated,
    )
    db.add(record)
    touch_case(case, db)
    log_action(
        db,
        "report_generated",
        case_id=case.id,
        entity_type="report",
        entity_id=record.id,
        detail=f"Investigation report generated: {filename} (sections: {', '.join(chosen)}).",
        meta={"filename": filename, "sections": chosen, "queries_included": len(queries)},
        commit=False,
    )
    db.commit()
    db.refresh(record)
    return record
