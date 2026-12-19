import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  ChevronRight,
  FolderOpen,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../lib/api.js";
import { formatDate, formatDateTime, pluralize, truncate } from "../lib/format.js";
import {
  CaseStatusBadge,
  EmptyState,
  Modal,
  PageHeader,
  Spinner,
  cls,
  useToast,
} from "../components/Ui.jsx";
import NewCaseModal from "../components/NewCaseModal.jsx";

const STATUSES = [
  { value: "all", label: "All Status" },
  { value: "In Progress", label: "In Progress" },
  { value: "Open", label: "Open" },
  { value: "Completed", label: "Completed" },
];

export default function Cases() {
  const navigate = useNavigate();
  const { push } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const search = searchParams.get("search") || "";
  const status = searchParams.get("status") || "all";

  const [cases, setCases] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [newCaseOpen, setNewCaseOpen] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const requestId = useRef(0);

  const setParam = (key, value) => {
    const next = new URLSearchParams(searchParams);
    if (!value || value === "all") next.delete(key);
    else next.set(key, value);
    setSearchParams(next, { replace: true });
  };

  const load = useCallback(async () => {
    const id = ++requestId.current;
    setLoading(true);
    setError("");
    try {
      const res = await api.listCases({ search: search.trim(), status });
      if (id === requestId.current) setCases(res.cases || []);
    } catch (err) {
      if (id === requestId.current) setError(err.message || "Could not load cases.");
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  }, [search, status]);

  useEffect(() => {
    const t = setTimeout(load, search ? 220 : 0);
    return () => clearTimeout(t);
  }, [load, search]);

  const loadDemo = async () => {
    setDemoLoading(true);
    try {
      const created = await api.createDemoCase({});
      push({
        tone: "success",
        title: "Demo case loaded",
        message: "Five fictional evidence files were processed, hashed and analysed.",
      });
      navigate(`/cases/${created.id}/evidence`);
    } catch (err) {
      push({ tone: "error", title: "Could not load demo case", message: err.message || "Please try again." });
    } finally {
      setDemoLoading(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api.deleteCase(deleteTarget.id);
      setCases((prev) => prev.filter((c) => c.id !== deleteTarget.id));
      push({ tone: "success", title: "Case deleted", message: `“${deleteTarget.name}” and its derived data were removed.` });
      setDeleteTarget(null);
    } catch (err) {
      push({ tone: "error", title: "Delete failed", message: err.message || "Could not delete the case." });
    } finally {
      setDeleting(false);
    }
  };

  const hasFilters = Boolean(search.trim()) || status !== "all";

  return (
    <div>
      <PageHeader
        title="Cases"
        subtitle="Manage your investigations and access evidence, chat and analysis tools."
        actions={
          <>
            <button type="button" className="btn btn-secondary" onClick={loadDemo} disabled={demoLoading}>
              {demoLoading ? <Spinner className="h-4 w-4" /> : <Sparkles className="h-4 w-4" />}
              {demoLoading ? "Preparing demo…" : "Load Demo Case"}
            </button>
            <button type="button" className="btn btn-primary" onClick={() => setNewCaseOpen(true)}>
              <Plus className="h-4 w-4" /> New Case
            </button>
          </>
        }
      />

      {/* Filters */}
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => setParam("search", e.target.value)}
            placeholder="Search cases..."
            aria-label="Search cases"
            className="input pl-10 pr-9"
          />
          {search ? (
            <button
              type="button"
              className="btn-icon absolute right-1.5 top-1/2 h-7 w-7 -translate-y-1/2"
              onClick={() => setParam("search", "")}
              aria-label="Clear search"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          ) : null}
        </div>
        <div className="flex items-center gap-2">
          <select
            value={status}
            onChange={(e) => setParam("status", e.target.value)}
            aria-label="Filter by status"
            className="input w-full sm:w-44"
          >
            {STATUSES.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
          <span className="hidden whitespace-nowrap text-xs text-slate-500 md:inline">
            {loading ? "Loading…" : pluralize(cases.length, "case")}
          </span>
        </div>
      </div>

      {demoLoading ? (
        <div className="mb-4 rounded-xl border border-teal-200 bg-teal-50 px-4 py-3 text-sm text-teal-900">
          <div className="flex items-center gap-2 font-medium">
            <Spinner className="h-4 w-4" /> Loading the “Building Access Breach” demo case…
          </div>
          <p className="mt-1 pl-6 text-xs text-teal-800">
            Uploading five fictional files, extracting text, computing SHA-256 hashes, indexing passages and running
            timeline, entity and contradiction analysis. This can take up to ~30 seconds on first run.
          </p>
        </div>
      ) : null}

      {error ? (
        <div className="card flex flex-col items-center gap-3 px-6 py-10 text-center">
          <AlertTriangle className="h-6 w-6 text-red-500" />
          <p className="text-sm font-medium text-red-700">{error}</p>
          <button type="button" className="btn btn-secondary btn-sm" onClick={load}>
            <RefreshCw className="h-3.5 w-3.5" /> Try again
          </button>
        </div>
      ) : loading && cases.length === 0 ? (
        <div className="space-y-3">
          {[0, 1, 2].map((i) => (
            <div key={i} className="card flex animate-pulse items-center gap-4 p-5">
              <div className="h-10 w-10 rounded-xl bg-slate-100" />
              <div className="flex-1 space-y-2">
                <div className="h-4 w-48 rounded bg-slate-100" />
                <div className="h-3 w-64 rounded bg-slate-100" />
              </div>
              <div className="h-6 w-20 rounded-md bg-slate-100" />
            </div>
          ))}
        </div>
      ) : cases.length === 0 ? (
        <div className="card">
          {hasFilters ? (
            <EmptyState
              icon={Search}
              title="No cases match your filters"
              description="Try a different search term or status, or clear the filters to see every case."
            >
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setSearchParams(new URLSearchParams(), { replace: true })}
              >
                Clear filters
              </button>
            </EmptyState>
          ) : (
            <EmptyState
              icon={FolderOpen}
              title="No cases yet"
              description="Create a new investigation to upload evidence and ask grounded questions — or load the fictional Building Access Breach demo case to see the full pipeline in action."
            >
              <button type="button" className="btn btn-primary" onClick={() => setNewCaseOpen(true)}>
                <Plus className="h-4 w-4" /> New Case
              </button>
              <button type="button" className="btn btn-secondary" onClick={loadDemo} disabled={demoLoading}>
                <Sparkles className="h-4 w-4" /> Load Demo Case
              </button>
            </EmptyState>
          )}
        </div>
      ) : (
        <div className={cls("space-y-3 transition-opacity", loading && "opacity-60")}>
          {cases.map((c) => (
            <article
              key={c.id}
              className="card relative flex items-center gap-4 p-4 transition-all duration-150 hover:border-teal-200 hover:shadow-[0_2px_4px_rgba(15,23,42,0.04),0_14px_28px_-20px_rgba(15,118,110,0.3)] sm:px-5 sm:py-4"
            >
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-teal-100 bg-teal-50 text-teal-700">
                <FolderOpen className="h-5 w-5" aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    to={`/cases/${c.id}`}
                    className="truncate text-[15px] font-semibold text-slate-900 after:absolute after:inset-0 hover:text-teal-800 focus:outline-none focus-visible:underline"
                  >
                    {c.name}
                  </Link>
                  <CaseStatusBadge status={c.status} />
                </div>
                <p className="mt-1 truncate text-xs text-slate-500">
                  {pluralize(c.file_count, "file")} · Created by {c.created_by}
                  {c.incident_date ? ` · Incident ${formatDate(c.incident_date)}` : ""}
                </p>
                {c.description ? (
                  <p className="mt-0.5 hidden truncate text-xs text-slate-400 sm:block">{truncate(c.description, 140)}</p>
                ) : null}
              </div>
              <div className="hidden shrink-0 text-right md:block">
                <p className="text-[10.5px] font-medium uppercase tracking-wider text-slate-400">Last activity</p>
                <p className="mt-0.5 whitespace-nowrap text-xs font-medium text-slate-600">
                  {formatDateTime(c.last_activity_at)}
                </p>
              </div>
              <button
                type="button"
                className="btn-icon relative z-10 h-8 w-8 shrink-0 hover:bg-red-50 hover:text-red-600"
                onClick={() => setDeleteTarget(c)}
                title="Delete case"
                aria-label={`Delete case ${c.name}`}
              >
                <Trash2 className="h-4 w-4" />
              </button>
              <ChevronRight className="hidden h-4 w-4 shrink-0 text-slate-400 sm:block" aria-hidden="true" />
            </article>
          ))}
        </div>
      )}

      <NewCaseModal
        open={newCaseOpen}
        onClose={() => setNewCaseOpen(false)}
        onCreated={(created) => navigate(`/cases/${created.id}/evidence`)}
      />

      <Modal
        open={Boolean(deleteTarget)}
        onClose={deleting ? undefined : () => setDeleteTarget(null)}
        title="Delete this case?"
        size="sm"
        footer={
          <>
            <button type="button" className="btn btn-secondary" onClick={() => setDeleteTarget(null)} disabled={deleting}>
              Cancel
            </button>
            <button type="button" className="btn btn-danger" onClick={confirmDelete} disabled={deleting}>
              {deleting ? <Spinner className="h-4 w-4" /> : <Trash2 className="h-4 w-4" />}
              {deleting ? "Deleting…" : "Delete case"}
            </button>
          </>
        }
      >
        <p className="text-sm leading-relaxed text-slate-600">
          <span className="font-semibold text-slate-900">“{deleteTarget?.name}”</span> and everything derived from it —
          uploaded originals, extracted text, retrieval indexes, questions, timeline events, entities, potential
          contradictions and generated reports — will be permanently removed. This cannot be undone.
        </p>
        <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          Other cases are not affected. Case isolation is enforced at every layer.
        </p>
      </Modal>
    </div>
  );
}
