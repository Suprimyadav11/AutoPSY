import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useOutletContext, useParams } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Download,
  Eye,
  FileText,
  Info,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Upload,
  XCircle,
} from "lucide-react";
import { api } from "../lib/api.js";
import { fileTypeStyle, formatBytes, formatDateTime, titleCase } from "../lib/format.js";
import {
  CopyButton,
  EmptyState,
  FileStatusBadge,
  FileTypeTile,
  Modal,
  Notice,
  Spinner,
  cls,
} from "../components/Ui.jsx";
import UploadModal from "../components/UploadModal.jsx";

const TYPE_ORDER = ["PDF", "TXT", "CSV", "JSON", "LOG"];

function statsFromFiles(list) {
  return {
    total: list.length,
    verified: list.filter((f) => f.status === "verified").length,
    processing: list.filter((f) => f.status === "processing").length,
    issues: list.filter((f) => f.status === "error" || f.status === "tampered").length,
  };
}

function StatCard({ icon: Icon, value, unit, label, tone }) {
  return (
    <div className="card flex items-center gap-3.5 p-4">
      <span className={cls("flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border", tone)}>
        <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
      </span>
      <div className="min-w-0">
        <p className="flex items-baseline gap-1 leading-none">
          <span className="text-2xl font-semibold tracking-tight text-slate-900">{value}</span>
          <span className="text-sm font-medium text-slate-500">{unit}</span>
        </p>
        <p className="mt-1.5 text-xs text-slate-500">{label}</p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Re-verify hash modal
// ---------------------------------------------------------------------------
function ReverifyModal({ open, onClose, caseId, file, onVerified }) {
  const [step, setStep] = useState("confirm"); // confirm | running | result
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (open) {
      setStep("confirm");
      setResult(null);
      setError("");
    }
  }, [open, file?.id]);

  const run = async () => {
    if (!file) return;
    setStep("running");
    setError("");
    try {
      const res = await api.reverifyFile(caseId, file.id);
      setResult(res);
      setStep("result");
      onVerified?.(res.file, res);
    } catch (err) {
      setError(err.message || "Could not re-verify the file hash.");
      setStep("confirm");
    }
  };

  const busy = step === "running";

  return (
    <Modal
      open={open}
      onClose={busy ? undefined : onClose}
      title="Re-verify file integrity"
      subtitle={file?.filename}
      footer={
        step === "result" ? (
          <>
            <button type="button" className="btn btn-secondary" onClick={run}>
              <RefreshCw className="h-4 w-4" /> Run again
            </button>
            <button type="button" className="btn btn-primary" onClick={onClose}>
              Close
            </button>
          </>
        ) : (
          <>
            <button type="button" className="btn btn-secondary" onClick={onClose} disabled={busy}>
              Cancel
            </button>
            <button type="button" className="btn btn-primary" onClick={run} disabled={busy}>
              {busy ? <Spinner className="h-4 w-4" /> : <ShieldCheck className="h-4 w-4" />}
              {busy ? "Recomputing SHA-256…" : "Run verification"}
            </button>
          </>
        )
      }
    >
      {file ? (
        <div className="space-y-4">
          <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-3">
            <FileTypeTile type={file.file_type} size="sm" />
            <div className="min-w-0">
              <p className="truncate text-sm font-medium text-slate-800">{file.filename}</p>
              <p className="text-[11px] text-slate-500">
                {formatBytes(file.size_bytes)} · Uploaded {formatDateTime(file.uploaded_at)}
              </p>
            </div>
          </div>

          {step === "confirm" ? (
            <>
              <p className="text-sm leading-relaxed text-slate-600">
                AutoPSY will recompute the SHA-256 hash of the stored original file and compare it with the hash recorded
                when the evidence was uploaded. The result is written to the case&apos;s audit log.
              </p>
              <div className="rounded-xl border border-slate-200 bg-white p-3.5">
                <p className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                  Hash recorded at upload
                </p>
                <p className="mt-1 break-all font-mono text-[11.5px] leading-relaxed text-slate-700">{file.sha256}</p>
              </div>
              {error ? <Notice tone="red">{error}</Notice> : null}
            </>
          ) : null}

          {step === "running" ? (
            <Notice tone="teal" icon={Spinner}>
              Recomputing the SHA-256 digest of the original file…
            </Notice>
          ) : null}

          {step === "result" && result ? (
            <>
              {result.match ? (
                <Notice tone="teal" icon={CheckCircle2}>
                  <span className="font-semibold">Hash match — file is unchanged.</span>{" "}
                  {result.message || "The recomputed hash matches the hash recorded at upload."}
                </Notice>
              ) : (
                <Notice tone="red" icon={ShieldAlert}>
                  <span className="font-semibold">Hash mismatch — file changed since upload.</span>{" "}
                  {result.message || "The stored file no longer matches the hash recorded at upload."} The file has been
                  flagged and an audit entry recorded.
                </Notice>
              )}
              <div className="space-y-3">
                <div
                  className={cls(
                    "rounded-xl border p-3.5",
                    result.match ? "border-emerald-200 bg-emerald-50/50" : "border-slate-200 bg-slate-50/60"
                  )}
                >
                  <p className="flex items-center justify-between text-[10.5px] font-semibold uppercase tracking-wider text-slate-500">
                    Recorded at upload <CopyButton text={result.expected} label="Copy recorded hash" className="-mr-1.5 -mt-1 h-6 w-6" />
                  </p>
                  <p className="mt-1 break-all font-mono text-[11.5px] leading-relaxed text-slate-700">
                    {result.expected}
                  </p>
                </div>
                <div
                  className={cls(
                    "rounded-xl border p-3.5",
                    result.match ? "border-emerald-200 bg-emerald-50/50" : "border-red-200 bg-red-50/60"
                  )}
                >
                  <p className="flex items-center justify-between text-[10.5px] font-semibold uppercase tracking-wider text-slate-500">
                    Recomputed now <CopyButton text={result.actual} label="Copy recomputed hash" className="-mr-1.5 -mt-1 h-6 w-6" />
                  </p>
                  <p className="mt-1 break-all font-mono text-[11.5px] leading-relaxed text-slate-700">
                    {result.actual}
                  </p>
                </div>
              </div>
            </>
          ) : null}

          <p className="flex items-start gap-1.5 text-xs leading-relaxed text-slate-500">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            A matching hash confirms the stored file is byte-for-byte what was uploaded. It does not by itself prove
            authenticity or authorship.
          </p>
        </div>
      ) : null}
    </Modal>
  );
}

// ---------------------------------------------------------------------------
// Evidence tab
// ---------------------------------------------------------------------------
export default function Evidence() {
  const { caseId } = useParams();
  const navigate = useNavigate();
  const { reloadCase } = useOutletContext();
  const [files, setFiles] = useState([]);
  const [stats, setStats] = useState({ total: 0, verified: 0, processing: 0, issues: 0 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("ALL");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [reverifyTarget, setReverifyTarget] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const hasLoaded = useRef(false);

  const load = useCallback(
    async (silent = false) => {
      if (silent) setRefreshing(true);
      else if (!hasLoaded.current) setLoading(true);
      setError("");
      try {
        const res = await api.listFiles(caseId);
        setFiles(res.files || []);
        setStats(res.stats || statsFromFiles(res.files || []));
        hasLoaded.current = true;
      } catch (err) {
        if (!silent) setError(err.message || "Could not load evidence files.");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [caseId]
  );

  useEffect(() => {
    hasLoaded.current = false;
    load();
  }, [load]);

  // Poll gently while anything is still processing.
  const anyProcessing = files.some((f) => f.status === "processing");
  useEffect(() => {
    if (!anyProcessing) return undefined;
    const t = setInterval(() => load(true), 3000);
    return () => clearInterval(t);
  }, [anyProcessing, load]);

  const typeCounts = useMemo(() => {
    const map = {};
    for (const f of files) {
      const t = String(f.file_type || "").toUpperCase();
      map[t] = (map[t] || 0) + 1;
    }
    return map;
  }, [files]);

  const tabs = useMemo(() => {
    const present = TYPE_ORDER.filter((t) => typeCounts[t]);
    const extras = Object.keys(typeCounts).filter((t) => !TYPE_ORDER.includes(t));
    return ["ALL", ...present, ...extras];
  }, [typeCounts]);

  const visible = useMemo(() => {
    if (filter === "ALL") return files;
    return files.filter((f) => String(f.file_type || "").toUpperCase() === filter);
  }, [files, filter]);

  useEffect(() => {
    if (filter !== "ALL" && !typeCounts[filter]) setFilter("ALL");
  }, [typeCounts, filter]);

  const onUploaded = () => {
    load(true);
    reloadCase?.();
  };

  const onVerified = (updatedFile) => {
    setFiles((prev) => {
      const next = prev.map((f) => (f.id === updatedFile.id ? { ...f, ...updatedFile } : f));
      setStats(statsFromFiles(next));
      return next;
    });
    reloadCase?.();
  };

  const viewerUrl = (f) => `/cases/${caseId}/viewer?fileId=${encodeURIComponent(f.id)}`;

  return (
    <div>
      {/* Section header */}
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-slate-900">Evidence</h2>
          <p className="mt-0.5 text-sm text-slate-500">Upload files and verify evidence for this case.</p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="btn-icon h-10 w-10 border border-slate-200 bg-white"
            onClick={() => load(true)}
            disabled={refreshing}
            title="Refresh file list"
            aria-label="Refresh file list"
          >
            <RefreshCw className={cls("h-4 w-4", refreshing && "animate-spin")} />
          </button>
          <button type="button" className="btn btn-primary" onClick={() => setUploadOpen(true)}>
            <Upload className="h-4 w-4" /> Upload Files
          </button>
        </div>
      </div>

      {/* Stat cards */}
      <div className="mb-5 grid grid-cols-2 gap-3 xl:grid-cols-4">
        <StatCard
          icon={FileText}
          value={stats.total}
          unit={stats.total === 1 ? "File" : "Files"}
          label="Total"
          tone="border-slate-200 bg-slate-50 text-slate-600"
        />
        <StatCard
          icon={ShieldCheck}
          value={stats.verified}
          unit="Verified"
          label="SHA-256 hash matches upload"
          tone="border-emerald-200 bg-emerald-50 text-emerald-700"
        />
        <StatCard
          icon={Clock}
          value={stats.processing}
          unit="Processing"
          label="Being parsed and indexed"
          tone="border-sky-200 bg-sky-50 text-sky-700"
        />
        <StatCard
          icon={AlertTriangle}
          value={stats.issues}
          unit={stats.issues === 1 ? "Issue" : "Issues"}
          label="Errors or hash mismatches"
          tone="border-red-200 bg-red-50 text-red-600"
        />
      </div>

      {error ? (
        <Notice tone="red" className="mb-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>{error}</span>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => load()}>
              Retry
            </button>
          </div>
        </Notice>
      ) : null}

      {loading ? (
        <div className="card space-y-3 p-6">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="flex animate-pulse items-center gap-3">
              <div className="h-9 w-9 rounded-lg bg-slate-100" />
              <div className="h-3.5 w-48 rounded bg-slate-100" />
              <div className="ml-auto h-3.5 w-24 rounded bg-slate-100" />
            </div>
          ))}
        </div>
      ) : files.length === 0 ? (
        <div className="card">
          <EmptyState
            icon={Upload}
            title="No evidence uploaded yet"
            description="Upload PDF, TXT, CSV, JSON or LOG files. Each file is hashed with SHA-256, stored untouched, parsed, chunked and indexed inside this case only."
          >
            <button type="button" className="btn btn-primary" onClick={() => setUploadOpen(true)}>
              <Upload className="h-4 w-4" /> Upload Files
            </button>
          </EmptyState>
        </div>
      ) : (
        <div className="card overflow-hidden">
          {/* Type filter pills */}
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 px-4 py-3.5 sm:px-5">
            {tabs.map((t) => {
              const count = t === "ALL" ? files.length : typeCounts[t] || 0;
              const active = filter === t;
              return (
                <button
                  key={t}
                  type="button"
                  onClick={() => setFilter(t)}
                  className={cls(
                    "inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold uppercase tracking-wide transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40",
                    active
                      ? "bg-teal-700 text-white shadow-sm shadow-teal-900/20"
                      : "bg-slate-50 text-slate-600 hover:bg-slate-100 border border-slate-200/70"
                  )}
                  aria-pressed={active}
                >
                  {t === "ALL" ? "All" : t}
                  <span className={cls("font-medium", active ? "text-teal-100" : "text-slate-400")}>({count})</span>
                </button>
              );
            })}
            <span className="ml-auto hidden text-xs text-slate-400 sm:inline">
              {visible.length} of {files.length} shown
            </span>
          </div>

          {/* Table */}
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] text-left text-sm">
              <thead>
                <tr className="border-b border-slate-100 bg-slate-50/60 text-[11px] uppercase tracking-wider text-slate-500">
                  <th className="px-5 py-2.5 font-medium">Name</th>
                  <th className="px-3 py-2.5 font-medium">Type</th>
                  <th className="px-3 py-2.5 font-medium">Size</th>
                  <th className="px-3 py-2.5 font-medium">Uploaded</th>
                  <th className="px-3 py-2.5 font-medium">SHA-256</th>
                  <th className="px-3 py-2.5 font-medium">Status</th>
                  <th className="w-28 px-5 py-2.5 text-right font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((f) => {
                  const style = fileTypeStyle(f.file_type);
                  return (
                    <tr
                      key={f.id}
                      className="border-b border-slate-100 last:border-b-0 hover:bg-slate-50/60 transition-colors"
                    >
                      <td className="px-5 py-3">
                        <div className="flex items-center gap-3">
                          <FileTypeTile type={f.file_type} />
                          <div className="min-w-0">
                            <Link
                              to={viewerUrl(f)}
                              className="block max-w-[240px] truncate font-medium text-slate-800 hover:text-teal-700 hover:underline"
                              title={f.filename}
                            >
                              {f.filename}
                            </Link>
                            <p className="text-[11px] text-slate-500">
                              {f.chunk_count || 0} chunk{f.chunk_count === 1 ? "" : "s"}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="px-3 py-3">
                        <span
                          className={cls(
                            "inline-flex rounded-md border px-2 py-0.5 text-[11px] font-semibold",
                            style.bg,
                            style.text,
                            style.border
                          )}
                        >
                          {String(f.file_type || "").toUpperCase()}
                        </span>
                      </td>
                      <td className="whitespace-nowrap px-3 py-3 text-slate-600">{formatBytes(f.size_bytes)}</td>
                      <td className="whitespace-nowrap px-3 py-3 text-slate-600">{formatDateTime(f.uploaded_at)}</td>
                      <td className="px-3 py-3">
                        <span className="inline-flex items-center gap-1">
                          <span
                            className="font-mono text-[11.5px] text-slate-500"
                            title={f.sha256}
                          >
                            {f.sha256 ? `${f.sha256.slice(0, 10)}…` : "—"}
                          </span>
                          {f.sha256 ? <CopyButton text={f.sha256} label="Copy SHA-256" /> : null}
                        </span>
                      </td>
                      <td className="px-3 py-3">
                        <span title={f.error || undefined}>
                          <FileStatusBadge status={f.status} />
                        </span>
                        {f.status === "tampered" ? (
                          <p className="mt-1 text-[10.5px] font-medium text-red-600">Changed since upload</p>
                        ) : null}
                        {f.status === "error" && f.error ? (
                          <p className="mt-1 max-w-[180px] truncate text-[10.5px] text-red-600" title={f.error}>
                            {f.error}
                          </p>
                        ) : null}
                      </td>
                      <td className="px-5 py-3">
                        <div className="flex items-center justify-end gap-0.5">
                          <Link
                            to={viewerUrl(f)}
                            className="btn-icon h-8 w-8 hover:text-teal-700"
                            title="View document"
                            aria-label={`View ${f.filename}`}
                          >
                            <Eye className="h-4 w-4" />
                          </Link>
                          <button
                            type="button"
                            className="btn-icon h-8 w-8 hover:text-teal-700"
                            onClick={() => setReverifyTarget(f)}
                            title="Re-verify hash"
                            aria-label={`Re-verify hash of ${f.filename}`}
                          >
                            <RefreshCw className="h-4 w-4" />
                          </button>
                          <a
                            href={api.fileDownloadUrl(caseId, f.id)}
                            className="btn-icon h-8 w-8 hover:text-teal-700"
                            title="Download original"
                            aria-label={`Download ${f.filename}`}
                          >
                            <Download className="h-4 w-4" />
                          </a>
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {visible.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="px-5 py-10 text-center text-sm text-slate-500">
                      No {titleCase(filter)} files in this case.{" "}
                      <button
                        type="button"
                        className="font-medium text-teal-700 hover:underline"
                        onClick={() => setFilter("ALL")}
                      >
                        Show all files
                      </button>
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>

          <div className="flex items-start gap-2 border-t border-slate-100 bg-slate-50/60 px-5 py-3 text-xs leading-relaxed text-slate-500">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
            <span>
              Files are retained untouched. Re-verifying recomputes the SHA-256 of the stored original — a match confirms
              the file is unchanged since upload; it does not by itself prove authenticity.
            </span>
          </div>
        </div>
      )}

      <UploadModal open={uploadOpen} onClose={() => setUploadOpen(false)} caseId={caseId} onUploaded={onUploaded} />

      <ReverifyModal
        open={Boolean(reverifyTarget)}
        onClose={() => setReverifyTarget(null)}
        caseId={caseId}
        file={reverifyTarget}
        onVerified={onVerified}
      />
    </div>
  );
}
