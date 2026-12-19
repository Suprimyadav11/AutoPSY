# AutoPSY

**Ask your case files a question in plain English. Get an answer with the exact evidence attached — or an honest "not enough evidence."**

AutoPSY is an AI-assisted digital evidence tool for investigators. Create a case, upload its documents (PDF, TXT, CSV, JSON, LOG), and ask questions across all of them at once. Every answer comes with citations and verbatim excerpts from the original files. When the case files don't support an answer, AutoPSY **abstains** instead of guessing.

> AutoPSY assists an investigation. It does not decide guilt, prove a statement is true, or replace professional judgment.

**Proof · Source · You decide** — every answer is *proof* drawn from the case, traced to its *source*, and the investigator *decides* what it means.

> **Status:** specification only. This README is the current content of the repository; implementation begins when requested.

---

## Why it exists

| Problem | How AutoPSY addresses it |
|---------|--------------------------|
| Manual search is slow | Hybrid search: semantic (meaning-based) + BM25 keyword matching for names, IDs, IPs, phone numbers, timestamps |
| Context is split across files | Cross-document retrieval pulls related evidence from different formats together |
| AI makes things up | Reranker relevance gate; answers only from retrieved evidence; abstains when evidence is insufficient |
| Nothing is verifiable | Filename + page/line/record citations, verbatim excerpts, click-to-highlight, SHA-256 hashes, audit log |

**Core features:** grounded Q&A with citations · abstention on weak evidence · contradiction leads · chronological timeline · entity extraction · file integrity checks · audit log · split-screen source viewer · PDF report export.

---

## How it works

```mermaid
flowchart TD
    A[Investigator] --> B[React frontend]
    B --> C[FastAPI backend]
    C --> D[Ingest: parse, OCR, SHA-256, store originals]
    D --> E[Chunk with source metadata]
    E --> F[Index: ChromaDB embeddings + BM25 + PostgreSQL]
    F --> G[Retrieve: semantic top 15 + BM25 top 15, merge and dedupe]
    G --> H{Rerank score >= threshold?}
    H -- No --> I[Abstain: insufficient evidence]
    H -- Yes --> J[Generate answer from top 5-6 chunks with C1..C6 citations]
    J --> K[Verify every claim and citation]
    K -- Unfixable --> I
    K --> L[Show answer + source viewer with highlighted excerpt]
    F -.-> M[Background: timeline, entities, contradiction leads]
```

1. **Ingest** — Upload files into a case. Compute SHA-256, keep the original untouched, write an audit entry, route to the right parser.
2. **Extract** — Pull text or records and keep source location: PDF page and bounding box, TXT/LOG line, CSV/JSON row. OCR any scanned pages.
3. **Chunk** — Prose: ~300–400 words with overlap. Logs, CSV, JSON, chats: by record, never splitting a record.
4. **Index** — Embed chunks into ChromaDB, index them in BM25, store chunk text and metadata in PostgreSQL.
5. **Retrieve** — Case-scoped only. Semantic top 15 + BM25 top 15, merged and deduplicated into one candidate pool.
6. **Gate** — Rerank each candidate (0–1). Below threshold (**default `0.35`**, calibrated, not a confidence %) → abstain without calling the LLM. At or above → keep the top 5–6 chunks as `[C1]`…`[C6]`.
7. **Answer** — The reasoning LLM sees only those chunks. It must cite claims, quote evidence verbatim, flag conflicts, and add nothing unsupported.
8. **Verify** — Mandatory pass: each claim is checked against its cited chunk, citation IDs must exist, and excerpts must match the source verbatim. If the answer can't be made faithful, abstain.
9. **Display** — Answer, relevance score, citation pills, and contradiction alerts on the left; the original document on the right, scrolling to and highlighting the cited passage.
10. **Background analysis** — Timeline, entities, and potential contradictions, each linked to its source.

Answer payload (schema may be extended, but IDs must map to real chunks):

```json
{
  "answer": "Text with citation references such as [C1] and [C2].",
  "citations": [
    { "id": "C1", "file": "access_logs.csv", "page_or_line": "42", "excerpt": "Verbatim text from the source" }
  ],
  "contradiction": { "flag": true, "explanation": "Description of the apparent conflict", "sources": ["C1", "C3"] }
}
```

---

## Architecture

Four layers, one FastAPI backend for the MVP:

| Layer | Responsibility |
|-------|----------------|
| **Frontend** (React + Tailwind) | Dashboard, cases, evidence, chat, document viewer, timeline, entities, contradictions, reports |
| **Backend / API** (Python + FastAPI) | Case management, uploads, orchestration, queries, analysis, reports, audit |
| **Processing & storage** | Parsing, OCR, hashing, chunking; originals + PostgreSQL + ChromaDB |
| **Retrieval & AI pipeline** | Hybrid retrieval, reranking, abstention, grounded answers, verification |

| Layer | Tool |
|-------|------|
| Relational DB | PostgreSQL (SQLite acceptable early on) |
| Vector store | ChromaDB |
| Keyword index | BM25 (`rank_bm25`) — non-AI |
| File storage | Local folder; originals separate from derived data |
| PDF / OCR | PyMuPDF + OCR; LlamaParse, Mistral OCR, or Docling for messy scans |
| Embeddings | Voyage or Gemini embeddings |
| Reranker | Voyage Rerank or Cohere Rerank |
| Reasoning LLM | Claude Sonnet 5.5 (paid) or Gemini Flash (free tier) |
| Extraction / verification LLM | Claude Haiku 5.5 (paid) or Gemini Flash-Lite (free tier) |
| PDF reports | ReportLab |

Keep model names, API keys, and the abstention threshold in `.env` / config, and call every AI provider through a swappable interface. Verify current model names, pricing, and free-tier limits before implementing.

**Backend modules:** case management · file/upload · parser · OCR · chunking · indexing · retrieval · reranking · answer · verification · analysis (timeline, entities, contradictions) · integrity/audit · report.

---

## Data & case isolation

Every file belongs to a case, and every query is scoped to the selected case. **Evidence from different cases is never mixed in retrieval or analysis.** Records needed: case, evidence file (hash, status, location), chunk (text, source location, index refs), citation, events/entities/contradictions, audit entry. Original files are always stored separately from extracted text, chunks, and embeddings.

---

## API surface

| Endpoint | Purpose |
|----------|---------|
| `POST /upload` | Upload evidence into a case |
| `GET /files` | List a case's evidence files |
| `POST /query` | Ask a case-scoped question; return a grounded answer with citations, or abstain |
| `GET /timeline` | Retrieve or generate the case timeline |
| `GET /entities` | Retrieve extracted entities |
| `POST /contradictions` | Analyse or retrieve potential contradictions |
| `POST /report` | Generate the PDF report |

Also needed: case CRUD, a file-content endpoint for the viewer, an audit-log endpoint, and a hash re-verification endpoint. Route shapes, auth, schemas, and migrations are settled during implementation.

---

## Rules

- Never search across cases for a case-scoped question.
- Never send all documents to the LLM; retrieve and gate first.
- Never call the reasoning LLM below the threshold.
- Never treat the threshold as a universal confidence percentage.
- Never present a retrieved excerpt as an answer after abstaining.
- Never show an answer that hasn't passed claim-to-source and citation verification.
- Preserve originals and source-location metadata; never split structured records arbitrarily.
- A contradiction is a lead, not proof. A SHA-256 match shows the file hasn't changed, not that it's authentic.
- Use "evidence-grounded" / "hallucination-minimizing" — never "zero-hallucination."
- Prefer a reliable, testable pipeline over more features.

---

## Build stages

| Stage | Focus | Deliverables |
|-------|-------|--------------|
| **1. MVP** | Core flow | Case creation, multi-file upload, all five formats, format-aware chunking, basic semantic + keyword retrieval, basic Q&A |
| **2. Reliability** | Trust | Hybrid retrieval, reranking, abstention, citations, verbatim excerpts, mandatory verification |
| **3. Intelligence** | Analysis | Timeline, entity extraction, contradiction leads, cross-document analysis |
| **4. UX & reporting** | Polish | Split-screen viewer with click-to-highlight, dashboard, PDF report, audit log, hash re-verification |

---

## Demo scenario

One fictional case: `witness_statement.pdf` (John says he left at 9:00 PM), `access_logs.csv` (John's ID at 10:30 PM, door IDs like `DOOR_LAB_4`), `conversations.txt` (John says he'll stay late), `email_records.pdf`, `incident_report.json`.

1. Upload all five files into one case.
2. Ask a question that needs evidence from multiple files — show the cited answer with excerpts.
3. Click a citation to open the highlighted passage in the original.
4. Ask *"Which vehicle did John use?"* — show the abstention.
5. Show the timeline or the 9:00 PM vs. 10:30 PM contradiction, with sources.

**Success** is the whole chain working end to end: ingest → extract → chunk → index → retrieve → gate → answer → verify → show sources. That matters more than the dashboard or the feature count.
