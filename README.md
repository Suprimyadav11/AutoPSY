# AutoPSY

**PROOF - SOURCE - YOU DECIDE**

AutoPSY is an AI-assisted digital evidence analysis platform built around a **retrieval-first, evidence-grounded pipeline**. Investigators create a case, upload the case's documents (PDF, TXT, CSV, JSON, LOG), and ask questions in natural language across all of them. AutoPSY retrieves the relevant passages and returns an answer **only when the evidence is sufficient**, supported by citations to the original files and verbatim excerpts. When the evidence does not support an answer, AutoPSY **abstains** instead of guessing.

> AutoPSY is an investigative assistance tool. It does not determine guilt, establish that a statement is true, or replace professional judgment.

---

## Table of Contents

- [The Meaning Behind the Name](#the-meaning-behind-the-name)
- [Problems AutoPSY Solves](#problems-autopsy-solves)
- [Core Capabilities](#core-capabilities)
- [Guiding Principles & Limitations](#guiding-principles--limitations)
- [Technology Stack](#technology-stack)
- [System Architecture](#system-architecture)
- [Data & Case Isolation](#data--case-isolation)
- [End-to-End Workflow](#end-to-end-workflow)
  - [Stage A — Create Case & Ingest Evidence](#stage-a--create-case--ingest-evidence)
  - [Stage B — Extract Content & Preserve Metadata](#stage-b--extract-content--preserve-metadata)
  - [Stage C — Format-Aware Chunking](#stage-c--format-aware-chunking)
  - [Stage D — Dual Indexing & Metadata Storage](#stage-d--dual-indexing--metadata-storage)
  - [Stage E — Case-Scoped Question & Hybrid Retrieval](#stage-e--case-scoped-question--hybrid-retrieval)
  - [Stage F — Reranking & Abstention Gate](#stage-f--reranking--abstention-gate)
  - [Stage G — Grounded Answer Generation](#stage-g--grounded-answer-generation)
  - [Stage H — Mandatory Faithfulness Verification](#stage-h--mandatory-faithfulness-verification)
  - [Stage I — Display Verifiable Results](#stage-i--display-verifiable-results)
  - [Stage J — Background Analysis](#stage-j--background-analysis)
- [Integrity, Audit & Reporting](#integrity-audit--reporting)
- [API Surface](#api-surface)
- [Backend Module Responsibilities](#backend-module-responsibilities)
- [Design Decisions](#design-decisions)
- [Development Stages](#development-stages)
- [Demonstration Scenario & Acceptance Test](#demonstration-scenario--acceptance-test)
- [Success Criterion](#success-criterion)
- [Engineering & Evidence Rules](#engineering--evidence-rules)

---

## The Meaning Behind the Name

| Letter | Principle | Meaning |
|--------|-----------|---------|
| **P** | **Proof** | Every answer is backed by verbatim excerpts from the case evidence. |
| **S** | **Sources** | Every claim traces to a file and a page, line, or record, and an unchanged original. |
| **Y** | **You decide** | The investigator keeps the final judgment. AutoPSY only assists. |

---

## Problems AutoPSY Solves

| Problem | Example | AutoPSY Solution |
|---------|---------|------------------|
| **A. Extreme time cost** of manual search | Ctrl+F for "back entrance" misses a log entry named `DOOR_LAB_4`. | **Hybrid search:** semantic (meaning-based) retrieval plus **BM25** keyword retrieval for exact names, IDs, IP addresses, badge numbers, phone numbers, and timestamps. |
| **B. Fragmented context** across file types | Witness PDF: John left at 9:00 PM. Access log: John's ID at 10:30 PM. Chat: John says he will stay late. | Cross-document retrieval and analysis that brings related evidence together. |
| **C. AI hallucination** | "Which vehicle did John use?" when no file mentions a vehicle. | Reranker relevance gate and **abstention**: *"Insufficient evidence in the case file."* |
| **D. No verifiability or auditability** | Which file? Which page or line? What exact text? Has the file changed? | Citations with filename, page/line and verbatim excerpt; click-to-highlight; SHA-256 hashes; audit log. |

---

## Core Capabilities

- Search across multiple uploaded documents in one case using natural-language questions.
- Combine semantic and exact keyword retrieval; connect information across files.
- Evidence-grounded answers with inline citations and verbatim excerpts; abstain when evidence is insufficient.
- Mandatory claim-to-source and citation verification before any answer is displayed.
- Potential contradiction detection with source references.
- Chronological, source-linked timeline built from timestamped evidence.
- Entity extraction for people, locations, dates, IP addresses, devices, and similar entities.
- SHA-256 integrity hashes and re-verification.
- Audit log of important system actions.
- Split-screen original-document viewer with citation highlighting.
- Source-linked PDF investigation report export.

---

## Guiding Principles & Limitations

- **Retrieval first, answer second:** the language model only sees evidence that passed a relevance gate.
- AutoPSY does **not** determine guilt, prove a statement true, or replace professional investigation.
- A detected contradiction is an **investigative lead**, not proof of lying or wrongdoing.
- A matching **SHA-256** hash shows a file has not changed since hashing; it does **not** prove the file is authentic or truthful, and it does not independently establish a complete chain of custody.
- The abstention threshold (default `0.35`) is a **tunable relevance threshold**, not a universal confidence percentage; it must be calibrated.
- Use the wording **"evidence-grounded"** and **"hallucination-minimizing"** — never "zero-hallucination."
- Prefer a reliable, testable evidence workflow over adding features before the core pipeline is trustworthy.

---

## Technology Stack

One choice per layer: an open-source core plus one API per AI role, accessed through a swappable provider interface.

| Layer | Tool | Role |
|-------|------|------|
| **Frontend** | React + Tailwind CSS | Investigator interface, split-screen viewer |
| **Backend / API** | Python + FastAPI | Uploads, case management, query orchestration, APIs |
| **Relational database** | PostgreSQL *(SQLite acceptable for early development)* | Cases, file metadata, processing status, citations, events, audit log |
| **Vector store** | ChromaDB | Chunk embeddings for semantic retrieval |
| **Keyword index** | BM25 (e.g., `rank_bm25`) — non-AI | Exact names, IPs, badge numbers, phone numbers, timestamps |
| **File storage** | Local folder (object storage later) | Original files kept untouched, separate from processed data |
| **PDF parsing & OCR** | PyMuPDF plus OCR; optional LlamaParse, Mistral OCR, or Docling for messy scans | Text with page numbers and bounding boxes |
| **TXT / LOG / CSV / JSON** | Python file handling, Pandas or `csv`, `json` | Line-based and record-based parsing |
| **Embeddings** | Voyage embedding or Gemini embedding model | Meaning-based search for chunks and questions |
| **Reranker** | Voyage Rerank or Cohere Rerank | Scores question + chunk together (0–1 relevance); drives the abstention gate |
| **Reasoning LLM** | Claude Sonnet 5.5 *(paid)* or a Gemini Flash model *(free tier)* | Grounded Q&A, citations, contradiction check |
| **Extraction & verification LLM** | Claude Haiku 5.5 *(paid)* or a Gemini Flash-Lite model *(free tier)* | Timeline, entities, claim-to-source verification |
| **PDF reports** | ReportLab | PDF investigation report |

> **Implementation notes:** Provider availability, exact model names, free-tier limits, and pricing must be checked before implementation. Keep model names, API keys, and the abstention threshold in configuration / `.env`. Call AI providers through a swappable interface so the application is not hard-wired to one provider. BM25 is a keyword retrieval method, not an AI model.

---

## System Architecture

AutoPSY is organized into **four main layers**:

1. **Frontend (React + Tailwind CSS):** dashboard, cases, evidence, investigation chat, document viewer, timeline, entities, contradictions, reports.
2. **Backend / API (Python + FastAPI):** case management, uploads, file processing orchestration, queries, timeline/entities/contradictions, reports, and audit operations.
3. **Evidence Processing & Storage:** parses PDF/TXT/CSV/JSON/LOG, performs OCR, computes SHA-256 hashes, retains originals, extracts text and metadata, chunks content, and stores metadata and indexes (PostgreSQL, ChromaDB, original files).
4. **Retrieval & AI Pipeline:** hybrid retrieval, candidate merging and deduplication, reranking, abstention, grounded answer generation, and mandatory faithfulness verification.

### High-Level Flow

```mermaid
flowchart TD
    A[Investigator] --> B["Frontend (React + Tailwind)"]
    B --> C["Backend API (Python + FastAPI)"]
    C --> D["Evidence Processing & Storage: PDF/TXT/CSV/JSON/LOG parsing, OCR, SHA-256 hashing, PostgreSQL, ChromaDB, original files"]
    D --> E["Text Processing: cleaning, format-aware chunking, metadata & source-location tracking"]
    E --> F["Hybrid Retrieval: semantic top 15 + BM25 top 15, merge & deduplicate"]
    F --> G{"Reranker & Abstention Gate: top score vs threshold (default 0.35, calibrated)"}
    G -- "Below threshold" --> H["ABSTAIN: 'Insufficient evidence in the case file' + closest excerpts labeled 'not an answer'"]
    G -- "At or above threshold" --> I["Grounded Answer Generation: reasoning LLM with top 5-6 chunks, [C1]..[C6] citations, verbatim excerpts, contradiction flag"]
    I --> J["Mandatory Faithfulness Verification: claim-to-source support, citation validity, verbatim excerpts"]
    J -- "Cannot be made faithful" --> H
    J --> K["Final Response: answer, filename, page or line, excerpt, clickable citations"]
    D -.-> L["Background Analysis: timeline, entity extraction, potential contradiction detection"]
```

---

## Data & Case Isolation

Every uploaded file belongs to a case, and every query is scoped to the selected case. **Evidence from different cases must never be mixed in retrieval or analysis.**

At minimum, maintain records for:

| Record | Contents |
|--------|----------|
| **Case** | Case identifier, name, description, timestamps/status as required |
| **Evidence file** | Case identifier, original filename, file type, size, storage location, SHA-256 hash, upload time, processing status |
| **Extracted content / chunk** | File identifier, chunk text, source location, format-specific metadata, index references |
| **Citation / source metadata** | Original file, page or line/record, verbatim excerpt |
| **Events / entities / contradictions** | Extracted result plus links to source evidence |
| **Audit entry** | Action, related case/file/query/report where applicable, timestamp |

Original evidence files are kept separate from extracted text, chunks, embeddings, and other derived data.

---

## End-to-End Workflow

### Stage A — Create Case & Ingest Evidence

1. The investigator creates a case and uploads PDF, TXT, CSV, JSON, and LOG files.
2. The backend associates each file with the case and computes its **SHA-256** hash.
3. The original file is stored untouched; the hash and file metadata are stored, and an upload event is written to the **audit log**.
4. The file type is detected and the file is routed to the appropriate parser.

### Stage B — Extract Content & Preserve Metadata

1. Extract text from PDFs and text-based files; parse CSV and JSON while preserving record structure.
2. Use **OCR** when a PDF page has no extractable text.
3. Preserve source information wherever available:
   - Original filename and file identifier
   - PDF page number and text location / bounding box where available
   - TXT/LOG line number
   - CSV/JSON record or row location
   - Timestamp
   - Sender / author
   - Document type
4. Save processing status and any processing errors.

Source-location preservation is essential: downstream retrieval and answers must be traceable to the original file.

### Stage C — Format-Aware Chunking

Do not use one chunking strategy for every file type.

| Content type | Chunking strategy |
|--------------|-------------------|
| **Prose documents** (PDF, TXT) | ~300–400 words per chunk with overlap |
| **Logs, CSV, JSON, chats** | By individual record or small groups of records; **never split a structured record arbitrarily**; retain timestamp and sender/author where present |

Every chunk carries its source metadata. Example:

```text
File: server_logs.csv
Line: 42
Timestamp: 22:30
Content: USER_104 - LOGIN_SUCCESS
```

### Stage D — Dual Indexing & Metadata Storage

For each chunk:

1. Generate an **embedding** and store it in **ChromaDB** (semantic retrieval).
2. Index the chunk in **BM25** (exact identifiers and terms).
3. Store chunk text and metadata references in **PostgreSQL**.
4. Maintain the mapping from each chunk / index result to its original file and source location.

### Stage E — Case-Scoped Question & Hybrid Retrieval

1. The frontend submits the natural-language question and selected case ID — e.g., *"Was John recorded entering the building after 10 PM?"*
2. The backend validates the case and query; **all retrieval is restricted to that case's evidence**.
3. **Semantic retrieval** from ChromaDB returns the top **15** candidate chunks; **BM25** returns the top **15**.
4. Merge the two candidate sets and deduplicate overlapping or identical candidates, preserving source metadata and retrieval provenance.
5. The result is one candidate pool for reranking.

### Stage F — Reranking & Abstention Gate

1. The reranker scores each candidate chunk against the question (0–1 relevance score).
2. Compare the highest relevance score with the configured threshold — **default `0.35`** (a tunable default, not a universal confidence percentage; calibrate it against representative answerable and unanswerable sample questions).
3. **Below threshold:**
   - Do **not** call the reasoning LLM.
   - Return an abstention response: *"Insufficient evidence in the case file."*
   - Optionally include the closest retrieved excerpts, clearly labeled **"Related evidence — not an answer."**
4. **At or above threshold:**
   - Select only the top **5–6** chunks and assign citation labels `[C1]`, `[C2]`, `[C3]`, …

> **Calibration tooling:** include a small test script that prints reranker scores for both answerable and unanswerable sample questions so the threshold can be tuned.

### Stage G — Grounded Answer Generation

The reasoning LLM receives the investigator's question and **only** the selected evidence chunks with their citation IDs and source metadata. It must:

1. Answer only from the supplied evidence.
2. Add no unsupported facts or assumptions.
3. Attach citation IDs to factual claims.
4. Include verbatim supporting excerpts.
5. Flag apparent conflicts between supplied sources.
6. Avoid treating a record associated with an ID as conclusive proof of the identity or physical presence of a person unless the evidence actually establishes that link.

Expected structured output:

```json
{
  "answer": "Text with citation references such as [C1] and [C2].",
  "citations": [
    {
      "id": "C1",
      "file": "access_logs.csv",
      "page_or_line": "42",
      "excerpt": "Verbatim text from the source"
    }
  ],
  "contradiction": {
    "flag": true,
    "explanation": "Description of the apparent conflict",
    "sources": ["C1", "C3"]
  }
}
```

The exact schema may be extended during implementation, but citation IDs must map to real retrieved chunks and source locations.

### Stage H — Mandatory Faithfulness Verification

A separate verification pass is **required before any answer is displayed**. It checks that:

1. Every factual claim is supported by the chunk(s) cited for it.
2. Every citation ID used in the answer exists in the selected evidence set.
3. The cited filename and page/line/record correspond to the source metadata.
4. Every displayed verbatim excerpt appears **verbatim** in the cited source chunk.
5. Apparent contradictions are tied to the cited sources.

If a claim is unsupported, remove or correct it. If the answer cannot be made faithful to the evidence, reject the answer and **abstain**. The verifier must not merely check that citations exist — it must check that the cited evidence supports the associated claim.

### Stage I — Display Verifiable Results

- **Left pane:** answer, relevance score, contradiction alerts, clickable citation pills.
- **Right pane:** original document; clicking a citation scrolls to the page or line and highlights the excerpt.
- Source locations: PDFs cite page and text location where available; TXT, LOG, CSV, and JSON cite line or record.

### Stage J — Background Analysis

After evidence processing, the following analyses run in the background and their results are stored for display and later retrieval:

| Analysis | Procedure |
|----------|-----------|
| **Timeline** | Extract timestamped events; normalize timestamps where possible while retaining the original value and context; sort chronologically; link every event to its source file and page/line/record. |
| **Entities** | Extract people, locations, dates, IP addresses, and devices; associate each entity with the source passages where it appears. A graph is optional — a source-linked list is sufficient for the MVP. |
| **Potential contradictions** | Compare related statements and records across documents (e.g., alibi vs. access log); store both sides with source references; label every result as a **potential contradiction / investigative lead**, never as proof. |

---

## Integrity, Audit & Reporting

### File Integrity

1. Compute **SHA-256** on upload and store the hash with file metadata.
2. Retain the original file untouched.
3. Provide a **"re-verify hash"** action on the Evidence page that recomputes and compares the hash against the recorded value.
4. Record integrity actions in the audit log.

> A matching hash indicates the file has not changed since the recorded hash was computed. It does not establish authenticity or truth.

### Audit Log

Record, with timestamps, important actions including:

- File uploads
- Hash generation / re-verification
- Processing steps and completion / failure
- Queries
- Report generation

### PDF Report (ReportLab)

The generated investigation report includes:

- Case name and information
- Evidence file list and SHA-256 hashes
- Selected questions and answers with citations
- Verbatim supporting excerpts
- Timeline
- Potential contradictions, clearly labeled as investigative leads
- Appropriate limitations and the investigator-judgment disclaimer

---

## API Surface

| Endpoint | Purpose |
|----------|---------|
| `POST /upload` | Upload evidence files into a case |
| `GET /files` | List evidence files belonging to a case |
| `POST /query` | Ask a question across one case's evidence; return a grounded answer with citations, or an abstention |
| `GET /timeline` | Retrieve or generate the case timeline |
| `GET /entities` | Retrieve extracted entities |
| `POST /contradictions` | Analyse or retrieve potential contradictions |
| `POST /report` | Generate the investigation PDF report |

Additional endpoints required:

- Case creation / listing / deletion or other case-management operations
- A file-content / source endpoint for the original-document viewer
- An audit-log endpoint
- A file hash re-verification endpoint for the Evidence workflow

> All endpoints that operate on case evidence must enforce case isolation. Exact route structure, authentication, authorization, request/response schemas, and database migrations are finalized during implementation.

---

## Backend Module Responsibilities

Proposed responsibility boundaries (modules inside a single FastAPI backend for the MVP — not necessarily separate microservices):

- **Case management:** create and manage cases; enforce case boundaries.
- **File / upload service:** validate uploads, store originals, compute hashes, create metadata records.
- **Parser service:** dispatch by file type and extract text/records with source locations.
- **OCR service:** process scanned or image-only PDF pages.
- **Chunking service:** apply format-aware chunking and attach metadata.
- **Indexing service:** generate embeddings, update ChromaDB and BM25.
- **Retrieval service:** run semantic and keyword retrieval, merge, and deduplicate.
- **Reranking service:** score candidates and apply the abstention threshold.
- **Answer service:** call the reasoning LLM with selected evidence only.
- **Verification service:** validate claims, citation IDs, source correspondence, and verbatim excerpts.
- **Analysis services:** timeline, entities, and potential contradictions.
- **Integrity / audit service:** hashes, re-verification, and activity records.
- **Report service:** generate PDF reports.

---

## Design Decisions

Where the source documents differed, AutoPSY resolves them as follows:

| Topic | Resolution |
|-------|------------|
| **Project name** | AutoPSY |
| **Hallucination claim** | "Evidence-grounded, hallucination-minimizing" — no system guarantees zero. |
| **Abstention threshold** | `0.35` is a tunable default, calibrated on the sample case; shown as a relevance score, not confidence. |
| **On abstaining** | Message plus closest excerpts, labeled "not an answer". |
| **Chunking** | Format-aware: prose 300–400 words with overlap; logs, CSV, JSON, and chats by record. |
| **Verification** | Mandatory separate claim-to-source verification pass before any answer is shown. |
| **Contradictions** | Both: inline flag inside the answer *and* a Contradictions tab; always labeled a lead. |
| **Timeline & entities** | Run in the background after upload, stored, shown in tabs. |
| **Chain-of-custody** | Integrity record plus audit log; hash shows no change only, not authenticity. |
| **File types** | PDF, TXT, CSV, JSON, LOG; emails enter as PDF or TXT. |
| **Tech stack** | Open-source core plus one API per AI role (see [Technology Stack](#technology-stack)). |

---

## Development Stages

| Stage | Focus | Deliverables |
|-------|-------|--------------|
| **1. Working MVP** | Core flow | Basic frontend and case creation; multi-file upload; PDF, TXT, CSV, JSON, LOG processing; metadata-aware, format-specific chunking; basic semantic and keyword retrieval; basic AI question answering |
| **2. Evidence reliability** | Trust | Hybrid retrieval; reranking; abstention; citation generation; verbatim supporting excerpts; mandatory claim-to-source verification |
| **3. Investigation intelligence** | Analysis | Timeline; entity extraction; potential contradiction detection; cross-document analysis |
| **4. UX & reporting** | Polish | Split-screen original-document viewer with click-to-highlight; dashboard and remaining workflows; PDF report generation; audit records and integrity re-verification |

---

## Demonstration Scenario & Acceptance Test

A fictional case contains:

| File | Content |
|------|---------|
| `witness_statement.pdf` | John says he left at 9:00 PM |
| `access_logs.csv` | John's ID recorded at 10:30 PM; door IDs such as `DOOR_LAB_4` |
| `conversations.txt` | John tells someone he will stay late |
| `email_records.pdf` | Supporting email records |
| `incident_report.json` | Structured incident details |

### Demonstration Steps

1. Upload all five documents into one investigation.
2. Ask a question that requires evidence from multiple files.
3. Show relevant evidence retrieved from different file formats.
4. Show the answer with citations and verbatim excerpts.
5. Click a citation and open the source at the highlighted passage.
6. Ask an unanswerable question — *"Which vehicle did John use?"* — and show the abstention.
7. Show the source-linked timeline or potential contradiction (witness 9:00 PM vs. access-log 10:30 PM) with source references.

---

## Success Criterion

The complete evidence workflow matters more than the dashboard or the number of AI features:

```text
Upload documents → extract and preserve source metadata → chunk → index
→ retrieve relevant evidence → evaluate relevance → abstain when evidence is insufficient
→ generate an evidence-grounded answer → verify claims and citations
→ display the original supporting sources
```

If this workflow works reliably, AutoPSY meets its central purpose: helping investigators **search, connect, and verify** information across scattered digital evidence.

---

## Engineering & Evidence Rules

- **Never** search across cases when answering a case-scoped question.
- **Never** send all uploaded documents blindly to the reasoning LLM; retrieval and relevance gating come first.
- **Never** call the reasoning LLM when the top reranker score is below the configured threshold.
- **Never** treat the threshold as a universal confidence percentage.
- **Never** display a retrieved excerpt as an answer when the system has abstained.
- **Never** show a factual answer without checking its claim-to-source support and citation validity.
- Preserve original files and source-location metadata.
- Do not split structured records arbitrarily during chunking.
- A contradiction is a lead, not proof.
- A SHA-256 match is evidence of no change since hashing, not proof of authenticity.
- Keep AI provider integrations replaceable and configuration-driven.
- Prefer a reliable, testable evidence workflow over adding features before the core pipeline is trustworthy.
