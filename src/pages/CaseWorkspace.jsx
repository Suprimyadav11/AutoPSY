import { useCallback, useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  Calendar,
  FileSearch,
  FileText,
  FolderOpen,
  History,
  MessageSquare,
  RefreshCw,
  ShieldCheck,
  User,
} from "lucide-react";
import { api } from "../lib/api.js";
import { formatDate, formatDateTime } from "../lib/format.js";
import { CaseStatusBadge, EmptyState, Spinner, cls } from "../components/Ui.jsx";

const TABS = [
  { to: "evidence", label: "Evidence", icon: FileSearch, count: (s) => s?.files_total },
  { to: "chat", label: "Investigation Chat", icon: MessageSquare, count: (s) => s?.queries },
  { to: "timeline", label: "Timeline & Entities", icon: Calendar, count: (s) => s?.timeline_events },
  { to: "contradictions", label: "Contradictions", icon: AlertTriangle, count: (s) => s?.contradictions },
  { to: "reports", label: "Reports", icon: FileText },
  { to: "audit", label: "Audit Log", icon: History },
];

export default function CaseWorkspace() {
  const { caseId } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const [caseData, setCaseData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notFound, setNotFound] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(
    async (silent = false) => {
      if (silent) setRefreshing(true);
      else setLoading(true);
      setError("");
      try {
        const res = await api.getCase(caseId);
        setCaseData(res);
        setNotFound(false);
      } catch (err) {
        if (err.status === 404) {
          setNotFound(true);
        } else if (!silent) {
          setError(err.message || "Could not load this case.");
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [caseId]
  );

  useEffect(() => {
    setCaseData(null);
    load();
  }, [load]);

  // Refresh stats quietly whenever the user moves between tabs.
  useEffect(() => {
    if (!caseData) return undefined;
    const t = setTimeout(() => load(true), 0);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.pathname]);

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-4 w-24 animate-pulse rounded bg-slate-200" />
        <div className="h-8 w-72 animate-pulse rounded bg-slate-200" />
        <div className="h-4 w-96 max-w-full animate-pulse rounded bg-slate-100" />
        <div className="card mt-6 h-96 animate-pulse bg-slate-50" />
      </div>
    );
  }

  if (notFound) {
    return (
      <div className="card">
        <EmptyState
          icon={FolderOpen}
          title="Case not found"
          description="This case may have been deleted, or the link is incorrect. Every case has its own isolated workspace."
        >
          <Link to="/cases" className="btn btn-primary">
            <ArrowLeft className="h-4 w-4" /> Back to cases
          </Link>
        </EmptyState>
      </div>
    );
  }

  if (error || !caseData) {
    return (
      <div className="card flex flex-col items-center gap-3 px-6 py-12 text-center">
        <AlertTriangle className="h-6 w-6 text-red-500" />
        <p className="text-sm font-medium text-red-700">{error || "Case unavailable."}</p>
        <div className="flex items-center gap-2">
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => load()}>
            <RefreshCw className="h-3.5 w-3.5" /> Try again
          </button>
          <Link to="/cases" className="btn btn-ghost btn-sm">
            Back to cases
          </Link>
        </div>
      </div>
    );
  }

  const stats = caseData.stats || {};

  return (
    <div>
      <Link
        to="/cases"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-500 hover:text-teal-700"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> All cases
      </Link>

      {/* Case header */}
      <div className="mt-3 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{caseData.name}</h1>
            <CaseStatusBadge status={caseData.status} />
            {refreshing ? <Spinner className="h-3.5 w-3.5 text-slate-400" /> : null}
          </div>
          {caseData.description ? (
            <p className="mt-1.5 max-w-3xl text-sm leading-relaxed text-slate-600">{caseData.description}</p>
          ) : null}
          <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <User className="h-3.5 w-3.5 text-slate-400" /> Created by{" "}
              <span className="font-medium text-slate-700">{caseData.created_by}</span>
            </span>
            {caseData.incident_date ? (
              <span className="inline-flex items-center gap-1.5">
                <Calendar className="h-3.5 w-3.5 text-slate-400" /> Incident date{" "}
                <span className="font-medium text-slate-700">{formatDate(caseData.incident_date)}</span>
              </span>
            ) : null}
            <span>
              Last activity <span className="font-medium text-slate-700">{formatDateTime(caseData.last_activity_at)}</span>
            </span>
            <span className="inline-flex items-center gap-1.5 text-emerald-700">
              <ShieldCheck className="h-3.5 w-3.5" /> {stats.verified || 0}/{stats.files_total || 0} files verified
            </span>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => navigate(`/cases/${caseId}/evidence`)}
          >
            <FileSearch className="h-4 w-4" /> Evidence
          </button>
          <button type="button" className="btn btn-primary" onClick={() => navigate(`/cases/${caseId}/chat`)}>
            <MessageSquare className="h-4 w-4" /> Ask a Question
          </button>
        </div>
      </div>

      {/* Tabs */}
      <nav className="mt-6 overflow-x-auto border-b border-slate-200" aria-label="Case sections">
        <div className="flex min-w-max items-center gap-1">
          {TABS.map((tab) => {
            const Icon = tab.icon;
            const count = typeof tab.count === "function" ? tab.count(stats) : null;
            return (
              <NavLink
                key={tab.to}
                to={`/cases/${caseId}/${tab.to}`}
                className={({ isActive }) =>
                  cls(
                    "-mb-px inline-flex items-center gap-2 whitespace-nowrap border-b-2 px-3.5 py-3 text-sm font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40 rounded-t-md",
                    isActive
                      ? "border-teal-700 text-teal-800"
                      : "border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-800"
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <Icon className={cls("h-4 w-4", isActive ? "text-teal-700" : "text-slate-400")} aria-hidden="true" />
                    {tab.label}
                    {count != null && count > 0 ? (
                      <span
                        className={cls(
                          "rounded-full px-1.5 py-0.5 text-[10.5px] font-semibold leading-none",
                          isActive ? "bg-teal-50 text-teal-700" : "bg-slate-100 text-slate-500"
                        )}
                      >
                        {count}
                      </span>
                    ) : null}
                  </>
                )}
              </NavLink>
            );
          })}
        </div>
      </nav>

      <div className="pt-6">
        <Outlet context={{ caseData, stats, reloadCase: () => load(true), setCaseData }} />
      </div>
    </div>
  );
}
