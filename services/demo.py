"""Fictional demonstration case: "Building Access Breach".

Creates the five sample evidence files described in the README and processes
them through the real ingestion pipeline. All people, IDs and events are
fictional.
"""
from __future__ import annotations

import io
import json
import textwrap

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Case, new_id
from .analysis import run_case_analysis
from .audit import log_action
from .processing import store_and_process_file

DEMO_CASE_NAME = "Building Access Breach"
DEMO_DESCRIPTION = (
    "Fictional demonstration case: unauthorized after-hours access to Lab 4 and a missing prototype laptop. "
    "All names, IDs and events are fictional."
)


def _pdf_bytes(title: str, lines: list[str]) -> bytes:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    width, height = letter
    y = height - 64
    c.setFont("Helvetica-Bold", 14)
    c.drawString(56, y, title)
    y -= 30
    c.setFont("Helvetica", 10.5)
    for line in lines:
        if not line.strip():
            y -= 8
            continue
        for wrapped in textwrap.wrap(line, width=88) or [""]:
            if y < 64:
                c.showPage()
                c.setFont("Helvetica", 10.5)
                y = height - 64
            c.drawString(56, y, wrapped)
            y -= 15
        y -= 3
    c.save()
    return buf.getvalue()


def _witness_statement_pdf() -> bytes:
    lines = [
        "WITNESS STATEMENT",
        "Case: Building Access Breach — Lab 4",
        "Date of statement: April 13, 2025",
        "",
        "I, John Doe (Employee ID 7843), am employed as a lab technician at Research Building A.",
        "",
        "On the evening of April 12, 2025, I was working alone in Lab 4 on the quarterly equipment audit.",
        "I left the building at 9:00 PM on April 12, 2025.",
        "I did not return to the building that evening and I went straight home.",
        "",
        "I did not take the prototype laptop from Lab 4.",
        "When I left, the laptop was on its dock station in Lab 4 and the lab door was closed.",
        "",
        "Signed,",
        "John Doe",
    ]
    return _pdf_bytes("WITNESS STATEMENT", lines)


def _email_records_pdf() -> bytes:
    lines = [
        "EMAIL RECORDS — Case: Building Access Breach",
        "",
        "From: Priya Sharma <priya.sharma@building-a.example>",
        "To: Security Office <security@building-a.example>",
        "Date: April 13, 2025 08:15 AM",
        "Subject: Missing prototype laptop — Lab 4",
        "",
        "The prototype laptop (asset LP-14) was reported missing from Lab 4 at 07:40 AM on April 13, 2025.",
        "The laptop was last seen on dock station LP-14 during the quarterly equipment audit.",
        "Please review the badge reader records for DOOR_LAB_4 for the night of April 12, 2025.",
        "Badge records show that DOOR_LAB_4 was accessed with badge 7843 at 10:32 PM on April 12, 2025.",
        "",
        "From: Security Office <security@building-a.example>",
        "To: Facilities Team <facilities@building-a.example>",
        "Date: April 13, 2025 09:05 AM",
        "Subject: Re: Missing prototype laptop — Lab 4",
        "",
        "Facilities confirmed that DOOR_LAB_4 and the main gate reader DOOR_MAIN_1 were online and synchronized on April 12, 2025.",
        "No maintenance was performed on either reader that evening.",
        "The badge reader log is considered reliable for the night of April 12, 2025.",
    ]
    return _pdf_bytes("EMAIL RECORDS", lines)


def _access_logs_csv() -> bytes:
    rows = [
        "timestamp,user_id,location,door,event",
        "2025-04-12 08:12,4421,Main Gate,DOOR_MAIN_1,Entry",
        "2025-04-12 08:20,7843,Main Gate,DOOR_MAIN_1,Entry",
        "2025-04-12 09:03,7843,Lab 4,DOOR_LAB_4,Entry",
        "2025-04-12 13:10,7843,Lab 4,DOOR_LAB_4,Exit",
        "2025-04-12 13:15,7843,Main Gate,DOOR_MAIN_1,Exit",
        "2025-04-12 17:30,5522,Main Gate,DOOR_MAIN_1,Entry",
        "2025-04-12 18:05,6712,Lab 2,DOOR_LAB_2,Entry",
        "2025-04-12 18:40,6712,Lab 2,DOOR_LAB_2,Exit",
        "2025-04-12 18:55,5522,Main Gate,DOOR_MAIN_1,Exit",
        "2025-04-12 20:58,4421,Main Gate,DOOR_MAIN_1,Exit",
        "2025-04-12 22:32,7843,Lab 4,DOOR_LAB_4,Entry",
        "2025-04-12 22:47,7843,Lab 4,DOOR_LAB_4,Exit",
        "2025-04-12 23:05,7843,Main Gate,DOOR_MAIN_1,Exit",
    ]
    return ("\n".join(rows) + "\n").encode("utf-8")


def _conversations_txt() -> bytes:
    lines = [
        "[2025-04-12 20:15] Priya Sharma: John, are you still in the building? Security is about to lock the main gate.",
        "[2025-04-12 20:21] John: I'm finishing the quarterly equipment audit in Lab 4. I will stay late tonight and lock up when I'm done.",
        "[2025-04-12 20:22] Priya Sharma: Okay, don't forget to badge out at the main gate.",
        "[2025-04-12 20:24] John: I told my wife I'd be home around 11. I'll let her know it will be a bit later.",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _incident_report_json() -> bytes:
    report = {
        "incident_id": "INC-2025-0412-07",
        "title": "Missing prototype laptop — Lab 4",
        "date": "2025-04-12",
        "reported_by": "Security Office",
        "status": "Open",
        "summary": (
            "A prototype laptop (asset LP-14) was reported missing from Lab 4 in Research Building A on the morning of "
            "April 13, 2025. The laptop was last seen on dock station LP-14 during the quarterly equipment audit."
        ),
        "location": {"building": "Research Building A", "room": "Lab 4", "door_id": "DOOR_LAB_4"},
        "involved_persons": [
            {
                "name": "John Doe",
                "employee_id": "7843",
                "role": "Lab technician",
                "statement_summary": "Said he left the building at 9:00 PM",
            },
            {
                "name": "Priya Sharma",
                "employee_id": "4421",
                "role": "Security supervisor",
                "statement_summary": "Reported the laptop missing at 07:40 AM on April 13, 2025",
            },
        ],
        "evidence_items": [
            "Dock station LP-14 in Lab 4",
            "Badge reader DOOR_LAB_4",
            "Prototype laptop asset LP-14",
        ],
    }
    return json.dumps(report, indent=2, ensure_ascii=False).encode("utf-8")


def demo_files() -> list[tuple[str, str, bytes]]:
    return [
        ("witness_statement.pdf", "application/pdf", _witness_statement_pdf()),
        ("access_logs.csv", "text/csv", _access_logs_csv()),
        ("conversations.txt", "text/plain", _conversations_txt()),
        ("email_records.pdf", "application/pdf", _email_records_pdf()),
        ("incident_report.json", "application/json", _incident_report_json()),
    ]


def create_demo_case(db: Session, name: str | None = None) -> Case:
    """Create and fully process the fictional demonstration case."""
    settings = get_settings()
    case = Case(
        id=new_id(),
        name=name or DEMO_CASE_NAME,
        description=DEMO_DESCRIPTION,
        status="In Progress",
        created_by=settings.default_investigator,
        incident_date="2025-04-12",
    )
    db.add(case)
    db.commit()
    db.refresh(case)
    log_action(
        db,
        "case_created",
        case_id=case.id,
        entity_type="case",
        entity_id=case.id,
        detail=f"Demo case '{case.name}' created with five fictional evidence files.",
        commit=True,
    )
    for filename, mime, data in demo_files():
        store_and_process_file(db, case, filename, data, mime, run_analysis=False)
    counts = run_case_analysis(db, case)
    log_action(
        db,
        "analysis_complete",
        case_id=case.id,
        detail=(
            f"Background analysis completed: {counts['events']} timeline event(s), {counts['entities']} entities, "
            f"{counts['contradictions']} potential contradiction(s) under review."
        ),
        meta=counts,
        commit=True,
    )
    db.refresh(case)
    return case
