import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertCircle, Download, ExternalLink, FileSearch, ShieldCheck, X } from "lucide-react";
import { api } from "../lib/api.js";
import { findCodeLines, findCsvRow, norm, splitHighlightAny } from "../lib/highlight.js";
import { fileTypeStyle, formatBytes, titleCase, truncate } from "../lib/format.js";
import { CopyButton, FileTypeTile, Spinner, VerifiedPill, cls } from "./Ui.jsx";

function Segments({ segments }) {
  return segments.map((s, i) =>
    s.hit ? (
      <mark key={i} className="autopsy-hl">
        {s.text}
      </mark>
    ) : (
      <span key={i}>{s.text}</span>
    )
  );
}

function useScrollToHighlight(ref, deps) {
  useEffect(() => {
    const handle = setTimeout(() => {
      const el = ref.current;
      if (el && typeof el.scrollIntoView === "function") {
        el.scrollIntoView({ block: "center", inline: "nearest", behavior: "smooth" });
      }
    }, 60);
    return () => clearTimeout(handle);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}

// ---------------------------------------------------------------------------
// Preview renderers
// ---------------------------------------------------------------------------
function PagesPreview({ pages, activePage, candidates }) {
  const markRef = useRef(null);
  useScrollToHighlight(markRef, [pages, activePage, candidates.join("|")]);
  return (
    <div className="space-y-4">
      {pages.map((p) => {
        const match = splitHighlightAny(p.text, candidates);
        const isActive = p.page === activePage;
        return (
          <section
            key={p.page}
            className={cls(
              "rounded-xl border bg-white",
              isActive && match ? "border-teal-300 shadow-sm shadow-teal-900/5" : "border-slate-200"
            )}
          >
            <header className="flex items-center justify-between rounded-t-xl border-b border-slate-100 bg-slate-50/80 px-4 py-2 text-[11px] font-medium uppercase tracking-wider text-slate-500">
              <span>Page {p.page}</span>
              <span className="normal-case tracking-normal text-slate-400">Original PDF text layer</span>
            </header>
            <div className="whitespace-pre-wrap break-words px-5 py-4 font-sans text-[13.5px] leading-7 text-slate-700">
              {isActive && match ? (
                <Segments
                  segments={match.segments.map((s, i) => {
                    if (!s.hit) return s;
                    return {
                      ...s,
                      _ref: i,
                    };
                  }).map((s, i, arr) =>
                    s.hit ? (
                      <mark key={i} ref={i === arr.findIndex((x) => x.hit) ? markRef : undefined} className="autopsy-hl">
                        {s.text}
                      </mark>
                    ) : (
                      <span key={i}>{s.text}</span>
                    )
                  )}
                />
              ) : (
                p.text || <span className="italic text-slate-400">No extractable text on this page.</span>
              )}
            </div>
          </section>
        );
      })}
    </div>
  );
}

function CsvPreview({ preview, highlightRow, excerptCandidates, chunk }) {
  const rowRef = useRef(null);
  useScrollToHighlight(rowRef, [highlightRow, preview]);
  const columns = preview.columns || [];
  const rows = preview.rows || [];
  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
      <div className="max-h-[460px] overflow-auto">
        <table className="w-full border-collapse text-left text-[13px]">
          <thead className="sticky top-0 z-10 bg-slate-50 text-[11px] uppercase tracking-wider text-slate-500">
            <tr>
              <th className="w-10 border-b border-slate-200 px-3 py-2.5 text-right font-medium">#</th>
              {columns.map((c) => (
                <th key={c} className="whitespace-nowrap border-b border-slate-200 px-3 py-2.5 font-semibold">
                  {titleCase(c)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const hit = highlightRow === r.row;
              return (
                <tr
                  key={r.row}
                  ref={hit ? rowRef : undefined}
                  className={cls(
                    "border-b border-slate-100 last:border-b-0 transition-colors",
                    hit ? "row-hl" : "hover:bg-slate-50/70"
                  )}
                >
                  <td className="px-3 py-2 text-right font-mono text-[11px] text-slate-400">{r.row}</td>
                  {columns.map((_, ci) => (
                    <td
                      key={ci}
                      className={cls("whitespace-nowrap px-3 py-2 text-slate-700", hit && "font-medium text-slate-900")}
                    >
                      {r.cells[ci] ?? ""}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-between border-t border-slate-100 bg-slate-50/70 px-3 py-2 text-[11px] text-slate-500">
        <span>
          {rows.length} data row{rows.length === 1 ? "" : "s"}
          {highlightRow ? ` · highlighted row ${highlightRow}` : ""}
        </span>
        <span className="truncate max-w-[60%]">{truncate(chunk?.text || "", 90)}</span>
      </div>
    </div>
  );
}

function LinesPreview({ lines, chunk, excerptCandidates }) {
  const markRef = useRef(null);
  const ls = chunk?.line_start || null;
  const le = chunk?.line_end || ls;
  // If the chunk has no line metadata, locate a matching line from the excerpt.
  let derivedLine = null;
  if (!ls) {
    const idx = lines.findIndex((ln) => splitHighlightAny(ln, excerptCandidates));
    derivedLine = idx >= 0 ? idx + 1 : null;
  }
  const start = ls || derivedLine;
  const end = le || derivedLine;
  const rangeKey = `${start}-${end}`;
  useScrollToHighlight(markRef, [chunk?.id, rangeKey, lines.length]);
  let markAssigned = false;

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
      <div className="max-h-[460px] overflow-auto font-mono text-[12.5px] leading-6">
        {lines.map((ln, i) => {
          const lineNo = i + 1;
          const inRange = start != null && lineNo >= start && lineNo <= end;
          const match = inRange ? splitHighlightAny(ln, excerptCandidates) : null;
          let lineRef;
          if (inRange && !markAssigned) {
            lineRef = markRef;
            markAssigned = true;
          }
          return (
            <div
              key={lineNo}
              ref={lineRef}
              className={cls("flex border-b border-slate-50 last:border-b-0", inRange ? "line-hl" : "hover:bg-slate-50/60")}
            >
              <span className="w-11 shrink-0 select-none border-r border-slate-100 px-2 py-1 text-right text-[11px] text-slate-400">
                {lineNo}
              </span>
              <span className="min-w-0 flex-1 whitespace-pre-wrap break-words px-3 py-1 text-slate-700">
                {match ? <Segments segments={match.segments} /> : ln || "\u00A0"}
              </span>
            </div>
          );
        })}
      </div>
      {start != null ? (
        <div className="border-t border-slate-100 bg-slate-50/70 px-3 py-2 text-[11px] text-slate-500">
          Highlighted {start === end ? `line ${start}` : `lines ${start}–${end}`} of {lines.length}
        </div>
      ) : null}
    </div>
  );
}

function CodePreview({ lines, chunk, excerptCandidates }) {
  const markRef = useRef(null);
  const hits = useMemo(() => findCodeLines(lines, chunk, excerptCandidates), [lines, chunk, excerptCandidates]);
  useScrollToHighlight(markRef, [chunk?.id, lines.length, hits.size]);
  let markAssigned = false;
  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
      <div className="max-h-[460px] overflow-auto font-mono text-[12.5px] leading-6">
        {lines.map((ln, i) => {
          const hit = hits.has(i);
          let lineRef;
          if (hit && !markAssigned) {
            lineRef = markRef;
            markAssigned = true;
          }
          return (
            <div key={i} ref={lineRef} className={cls("flex", hit && "code-line-hl")}>
              <span className="w-11 shrink-0 select-none border-r border-slate-100 px-2 text-right text-[11px] text-slate-400">
                {i + 1}
              </span>
              <span className="min-w-0 flex-1 whitespace-pre-wrap break-words px-3 text-slate-700">{ln || "\u00A0"}</span>
            </div>
          );
        })}
      </div>
      {hits.size > 0 ? (
        <div className="border-t border-slate-100 bg-slate-50/70 px-3 py-2 text-[11px] text-slate-500">
          {hits.size} line{hits.size === 1 ? "" : "s"} highlighted from the referenced record
        </div>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// DocumentViewer
// ---------------------------------------------------------------------------
export default function DocumentViewer({ caseId, fileId, chunkId, citation = null, excerpt: excerptProp = "", onClose, fullPage = false }) {
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    if (!fileId) {
      setData(null);
      setLoading(false);
      return () => {
        cancelled = true;
      };
    }
    setLoading(true);
    setError("");
    setExpanded(false);
    api
      .fileContent(caseId, fileId)
      .then((res) => {
        if (!cancelled) {
          setData(res);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err.message || "Unable to load the original document.");
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [caseId, fileId]);

  const file = data?.file;
  const preview = data?.preview;
  const chunks = data?.chunks || [];
  const chunk = useMemo(() => {
    if (!chunks.length) return null;
    if (chunkId) return chunks.find((c) => c.id === chunkId) || null;
    return null;
  }, [chunks, chunkId]);

  // Candidate excerpts, most specific first.
  const excerptCandidates = useMemo(() => {
    const out = [];
    const push = (val) => {
      const v = String(val || "").trim().replace(/…$/, "");
      if (v.length >= 3 && !out.includes(v)) out.push(v);
    };
    if (citation?.excerpt) push(citation.excerpt);
    if (excerptProp) push(excerptProp);
    if (chunk?.text) {
      const text = chunk.text.trim();
      if (text.length <= 600) push(text);
      for (const line of text.split(/\n+/)) {
        const l = line.trim();
        if (l.length >= 6 && l.length <= 400) push(l);
      }
    }
    return out;
  }, [citation, excerptProp, chunk]);

  if (!fileId) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 px-6 py-16 text-center text-slate-500">
        <FileSearch className="h-8 w-8 text-teal-600/70" />
        <p className="text-sm font-medium text-slate-700">No document selected</p>
        <p className="max-w-xs text-xs">Choose a citation or evidence file to open the original document.</p>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="flex h-full min-h-[220px] items-center justify-center gap-2 px-6 py-16 text-sm text-slate-500">
        <Spinner className="h-4 w-4 text-teal-700" /> Loading original document…
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 px-6 py-16 text-center text-slate-500">
        <AlertCircle className="h-7 w-7 text-red-500" />
        <p className="text-sm font-medium text-slate-700">Could not open document</p>
        <p className="max-w-sm text-xs">{error}</p>
      </div>
    );
  }

  const style = fileTypeStyle(file?.file_type);
  const locationLabel = citation?.page_or_line || chunk?.source_location || "Whole document";
  const extractedText = citation?.excerpt || chunk?.text || "";
  const isLongExcerpt = extractedText.length > 420;
  const shownExcerpt = expanded || !isLongExcerpt ? extractedText : truncate(extractedText, 420);
  const fullViewUrl = `/cases/${caseId}/viewer?fileId=${encodeURIComponent(file.id)}${
    chunk ? `&chunkId=${encodeURIComponent(chunk.id)}` : ""
  }${citation?.excerpt ? `&excerpt=${encodeURIComponent(citation.excerpt)}` : excerptProp ? `&excerpt=${encodeURIComponent(excerptProp)}` : ""}`;

  // ---- Preview selection --------------------------------------------------
  let body = null;
  if (!preview || preview.kind === "error") {
    body = (
      <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
        {preview?.message || "Preview is not available for this file. You can download the original below."}
      </div>
    );
  } else if (preview.kind === "csv") {
    const highlightRow = findCsvRow(preview, chunk, excerptCandidates);
    body = <CsvPreview preview={preview} highlightRow={highlightRow} excerptCandidates={excerptCandidates} chunk={chunk} />;
  } else if (preview.kind === "lines") {
    body = <LinesPreview lines={preview.lines} chunk={chunk} excerptCandidates={excerptCandidates} />;
  } else if (preview.kind === "code") {
    body = <CodePreview lines={preview.lines} chunk={chunk} excerptCandidates={excerptCandidates} />;
  } else if (preview.kind === "pages") {
    const pages = preview.pages || [];
    let activePage = chunk?.page || null;
    if (!activePage) {
      const hit = pages.find((p) => splitHighlightAny(p.text, excerptCandidates));
      activePage = hit?.page || pages[0]?.page || 1;
    }
    body = <PagesPreview pages={pages} activePage={activePage} candidates={excerptCandidates} />;
  }

  const badgeText = citation?.id ? String(citation.id).replace(/^C/i, "") : "§";
  const sourceTitle = citation?.id
    ? `Citation [${citation.id}]`
    : `${titleCase(file.file_type)} source passage`;
  const sourceSubtitle = `${file.filename} · ${locationLabel}`;

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Header bar */}
      <div className="flex items-center gap-3 border-b border-slate-200 bg-white px-4 py-3">
        <FileTypeTile type={file.file_type} size="sm" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <p className="truncate text-sm font-semibold text-slate-900">{file.filename}</p>
            <span className={cls("hidden rounded px-1.5 py-0.5 text-[10px] font-semibold sm:inline", style.bg, style.text)}>
              {file.file_type}
            </span>
          </div>
          <p className="truncate text-[11px] text-slate-500">
            {formatBytes(file.size_bytes)} · <span className="font-medium text-teal-700">{locationLabel}</span>
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <a
            href={api.fileDownloadUrl(caseId, file.id)}
            className="btn-icon h-8 w-8"
            title="Download original file"
            aria-label="Download original file"
          >
            <Download className="h-4 w-4" />
          </a>
          {!fullPage ? (
            <button
              type="button"
              className="btn btn-secondary btn-sm hidden sm:inline-flex"
              onClick={() => navigate(fullViewUrl)}
              title="Open full document viewer"
            >
              <ExternalLink className="h-3.5 w-3.5" /> Open
            </button>
          ) : null}
          {onClose ? (
            <button type="button" className="btn-icon h-8 w-8" onClick={onClose} aria-label="Close viewer" title="Close viewer">
              <X className="h-4 w-4" />
            </button>
          ) : null}
        </div>
      </div>

      {/* Body: document preview + evidence & source */}
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <div
          className={cls(
            "min-w-0 flex-1 overflow-y-auto bg-slate-100/60 p-4",
            fullPage ? "max-h-[calc(100vh-260px)] min-h-[420px]" : "max-h-[460px] min-h-[300px] lg:max-h-[560px]"
          )}
        >
          {body}
        </div>

        <aside className="flex w-full shrink-0 flex-col border-t border-slate-200 bg-slate-50/80 lg:w-[280px] lg:border-l lg:border-t-0">
          <div className="flex-1 overflow-y-auto p-4" style={{ maxHeight: fullPage ? "calc(100vh - 260px)" : undefined }}>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Evidence &amp; Source</p>
            <div className="mt-3 flex items-start gap-2.5">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-teal-700 text-xs font-bold text-white">
                {badgeText}
              </span>
              <div className="min-w-0">
                <p className="text-sm font-semibold leading-snug text-slate-900">{sourceTitle}</p>
                <p className="mt-0.5 break-words text-[11px] leading-snug text-slate-500">{sourceSubtitle}</p>
              </div>
            </div>

            <div className="mt-3 rounded-lg border border-slate-200 bg-white p-3">
              <p className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">Verbatim excerpt</p>
              {shownExcerpt ? (
                <p className="mt-1.5 whitespace-pre-wrap break-words text-[12.5px] italic leading-relaxed text-slate-700">
                  “{shownExcerpt}”
                </p>
              ) : (
                <p className="mt-1.5 text-xs italic text-slate-400">No excerpt selected — viewing the original document.</p>
              )}
              {isLongExcerpt ? (
                <button
                  type="button"
                  className="mt-1.5 text-[11px] font-medium text-teal-700 hover:underline"
                  onClick={() => setExpanded((v) => !v)}
                >
                  {expanded ? "Show less" : "Show full passage"}
                </button>
              ) : null}
            </div>

            <dl className="mt-4 space-y-3 text-xs">
              <div>
                <dt className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">File</dt>
                <dd className="mt-0.5 break-words font-medium text-slate-800">{file.filename}</dd>
              </div>
              <div>
                <dt className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">Page / line / record</dt>
                <dd className="mt-0.5 font-medium text-slate-800">{locationLabel}</dd>
              </div>
              <div>
                <dt className="flex items-center justify-between text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                  <span>SHA-256</span>
                  <CopyButton text={file.sha256} label="Copy full SHA-256" className="-mr-1.5 -mt-1 h-6 w-6" />
                </dt>
                <dd className="mt-0.5 break-all font-mono text-[10.5px] leading-relaxed text-slate-600" title={file.sha256}>
                  {file.sha256}
                </dd>
              </div>
              <div>
                <dt className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">Integrity status</dt>
                <dd className="mt-1 flex flex-wrap items-center gap-1.5">
                  {file.status === "verified" ? (
                    <VerifiedPill label="Verified" />
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-md bg-red-50 px-2 py-0.5 text-[11px] font-medium text-red-700 border border-red-100">
                      <ShieldCheck className="h-3 w-3" /> {titleCase(file.status)}
                    </span>
                  )}
                  {chunk ? (
                    <span className="rounded-md border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-500">
                      Chunk {chunk.chunk_index + 1}
                    </span>
                  ) : null}
                </dd>
              </div>
            </dl>
          </div>
        </aside>
      </div>
    </div>
  );
}
