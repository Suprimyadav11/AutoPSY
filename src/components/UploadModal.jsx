import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, CloudUpload, FileText, Trash2, Upload, XCircle } from "lucide-react";
import { api } from "../lib/api.js";
import { formatBytes } from "../lib/format.js";
import { FileTypeTile, Modal, Notice, Spinner, cls, useToast } from "./Ui.jsx";

const ACCEPT_EXT = [".pdf", ".txt", ".csv", ".json", ".log"];
const MAX_BYTES = 60 * 1024 * 1024;

function extOf(name) {
  const i = String(name || "").lastIndexOf(".");
  return i >= 0 ? name.slice(i).toLowerCase() : "";
}

function typeOf(name) {
  return extOf(name).replace(".", "").toUpperCase() || "FILE";
}

export default function UploadModal({ open, onClose, caseId, onUploaded }) {
  const { push } = useToast();
  const inputRef = useRef(null);
  const [files, setFiles] = useState([]);
  const [rejected, setRejected] = useState([]);
  const [dragging, setDragging] = useState(false);
  const [status, setStatus] = useState("idle"); // idle | uploading | done
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (open) {
      setFiles([]);
      setRejected([]);
      setDragging(false);
      setStatus("idle");
      setResult(null);
      setError("");
    }
  }, [open]);

  const addFiles = useCallback((incoming) => {
    const list = Array.from(incoming || []);
    if (!list.length) return;
    setError("");
    const good = [];
    const bad = [];
    for (const f of list) {
      const ext = extOf(f.name);
      if (!ACCEPT_EXT.includes(ext)) {
        bad.push(`${f.name}: unsupported file type (${ext || "none"}). Allowed: PDF, TXT, CSV, JSON, LOG.`);
      } else if (f.size > MAX_BYTES) {
        bad.push(`${f.name}: larger than the 60 MB upload limit.`);
      } else if (f.size === 0) {
        bad.push(`${f.name}: file is empty.`);
      } else {
        good.push(f);
      }
    }
    setRejected(bad);
    setFiles((prev) => {
      const seen = new Set(prev.map((f) => `${f.name}|${f.size}|${f.lastModified}`));
      const merged = [...prev];
      for (const f of good) {
        const key = `${f.name}|${f.size}|${f.lastModified}`;
        if (!seen.has(key)) {
          seen.add(key);
          merged.push(f);
        }
      }
      return merged;
    });
  }, []);

  const onDrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setDragging(false);
    addFiles(e.dataTransfer?.files);
  };

  const removeAt = (idx) => setFiles((prev) => prev.filter((_, i) => i !== idx));

  const upload = async () => {
    if (!files.length) return;
    setStatus("uploading");
    setError("");
    try {
      const res = await api.uploadFiles(caseId, files);
      setResult(res);
      setStatus("done");
      onUploaded?.(res);
      if (res.files?.length && !res.errors?.length) {
        push({
          tone: "success",
          title: "Evidence uploaded",
          message: `${res.files.length} file${res.files.length === 1 ? "" : "s"} uploaded, hashed, chunked and indexed.`,
        });
      }
    } catch (err) {
      setError(err.message || "Upload failed.");
      setStatus("idle");
      push({ tone: "error", title: "Upload failed", message: err.message || "Could not upload the selected files." });
    }
  };

  const busy = status === "uploading";
  const close = () => {
    if (busy) return;
    onClose?.();
  };

  const uploadedFiles = result?.files || [];
  const uploadErrors = result?.errors || [];

  return (
    <Modal
      open={open}
      onClose={close}
      title="Upload evidence"
      subtitle="Files are hashed (SHA-256), stored untouched, parsed, chunked and indexed for retrieval."
      size="lg"
      footer={
        status === "done" ? (
          <>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => {
                setFiles([]);
                setRejected([]);
                setResult(null);
                setError("");
                setStatus("idle");
              }}
            >
              Upload more
            </button>
            <button type="button" className="btn btn-primary" onClick={close}>
              Done
            </button>
          </>
        ) : (
          <>
            <button type="button" className="btn btn-secondary" onClick={close} disabled={busy}>
              Cancel
            </button>
            <button type="button" className="btn btn-primary" onClick={upload} disabled={busy || !files.length}>
              {busy ? <Spinner className="h-4 w-4" /> : <Upload className="h-4 w-4" />}
              {busy ? "Uploading & processing…" : `Upload ${files.length || ""} file${files.length === 1 ? "" : "s"}`.trim()}
            </button>
          </>
        )
      }
    >
      {status === "done" ? (
        <div className="space-y-4">
          {uploadedFiles.length > 0 ? (
            <div>
              <p className="mb-2 flex items-center gap-2 text-sm font-semibold text-emerald-700">
                <CheckCircle2 className="h-4 w-4" /> {uploadedFiles.length} file{uploadedFiles.length === 1 ? "" : "s"} added
                to the case
              </p>
              <ul className="space-y-2">
                {uploadedFiles.map((f) => (
                  <li
                    key={f.id}
                    className="flex items-center gap-3 rounded-xl border border-slate-200 bg-slate-50/60 px-3 py-2.5"
                  >
                    <FileTypeTile type={f.file_type} size="sm" />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-slate-800">{f.filename}</p>
                      <p className="truncate font-mono text-[11px] text-slate-500">
                        {formatBytes(f.size_bytes)} · {f.chunk_count} chunk{f.chunk_count === 1 ? "" : "s"} ·{" "}
                        {f.sha256.slice(0, 16)}…
                      </p>
                    </div>
                    <span className="chip bg-emerald-50 text-emerald-700 border border-emerald-200/70">Verified</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {uploadErrors.length > 0 ? (
            <div>
              <p className="mb-2 flex items-center gap-2 text-sm font-semibold text-red-700">
                <AlertTriangle className="h-4 w-4" /> {uploadErrors.length} file{uploadErrors.length === 1 ? "" : "s"} could
                not be processed
              </p>
              <ul className="space-y-1.5">
                {uploadErrors.map((e, i) => (
                  <li key={i} className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                    <span className="font-semibold">{e.filename}</span> — {e.error}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          <Notice tone="slate">
            Background analysis (timeline, entities, potential contradictions) has been updated for the new evidence.
          </Notice>
        </div>
      ) : (
        <div className="space-y-4">
          <div
            role="button"
            tabIndex={0}
            onClick={() => !busy && inputRef.current?.click()}
            onKeyDown={(e) => {
              if ((e.key === "Enter" || e.key === " ") && !busy) {
                e.preventDefault();
                inputRef.current?.click();
              }
            }}
            onDragOver={(e) => {
              e.preventDefault();
              if (!busy) setDragging(true);
            }}
            onDragLeave={(e) => {
              e.preventDefault();
              setDragging(false);
            }}
            onDrop={busy ? (e) => e.preventDefault() : onDrop}
            className={cls(
              "flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-9 text-center transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40",
              dragging ? "border-teal-500 bg-teal-50/70" : "border-slate-300 bg-slate-50/60 hover:border-teal-400 hover:bg-teal-50/40",
              busy && "pointer-events-none opacity-60"
            )}
          >
            <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-white text-teal-700 border border-teal-100 shadow-sm">
              <CloudUpload className="h-6 w-6" aria-hidden="true" />
            </span>
            <p className="mt-3 text-sm font-semibold text-slate-800">
              Drag &amp; drop files here, or <span className="text-teal-700 underline underline-offset-2">browse</span>
            </p>
            <p className="mt-1 text-xs text-slate-500">PDF, TXT, CSV, JSON, LOG · up to 60 MB per file · multiple files supported</p>
            <input
              ref={inputRef}
              type="file"
              multiple
              accept={ACCEPT_EXT.join(",")}
              className="hidden"
              onChange={(e) => {
                addFiles(e.target.files);
                e.target.value = "";
              }}
            />
          </div>

          {files.length > 0 ? (
            <div>
              <div className="mb-2 flex items-center justify-between">
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Selected ({files.length})
                </p>
                {!busy ? (
                  <button
                    type="button"
                    className="text-xs font-medium text-slate-500 hover:text-red-600"
                    onClick={() => setFiles([])}
                  >
                    Clear all
                  </button>
                ) : null}
              </div>
              <ul className="max-h-56 space-y-2 overflow-y-auto pr-1">
                {files.map((f, idx) => (
                  <li
                    key={`${f.name}-${f.size}-${f.lastModified}`}
                    className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-3 py-2"
                  >
                    <FileTypeTile type={typeOf(f.name)} size="sm" />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-slate-800">{f.name}</p>
                      <p className="text-[11px] text-slate-500">{formatBytes(f.size)}</p>
                    </div>
                    {!busy ? (
                      <button
                        type="button"
                        className="btn-icon h-7 w-7 hover:text-red-600"
                        onClick={() => removeAt(idx)}
                        aria-label={`Remove ${f.name}`}
                        title="Remove"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    ) : (
                      <FileText className="h-4 w-4 text-slate-300" />
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          {rejected.length > 0 ? (
            <ul className="space-y-1">
              {rejected.map((msg, i) => (
                <li key={i} className="flex items-start gap-1.5 text-xs text-amber-800">
                  <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {msg}
                </li>
              ))}
            </ul>
          ) : null}

          {error ? <Notice tone="red">{error}</Notice> : null}

          {busy ? (
            <Notice tone="teal" icon={Spinner}>
              Hashing, parsing, chunking and indexing… Larger PDFs can take a few seconds.
            </Notice>
          ) : (
            <p className="text-xs leading-relaxed text-slate-500">
              The original file is kept untouched. If text cannot be extracted from a PDF, OCR is attempted when
              available. After processing, AutoPSY extracts timeline events, entities and potential contradictions.
            </p>
          )}
        </div>
      )}
    </Modal>
  );
}
