import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  ChevronRight,
  FileCheck2,
  FileSearch,
  FileText,
  FolderOpen,
  FolderPlus,
  MessageSquare,
  Plus,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { api } from "../lib/api.js";
import { formatDateTime, humanAction, pluralize, timeAgo, truncate } from "../lib/format.js";
import { CaseStatusBadge, EmptyState, Spinner, cls } from "../components/Ui.jsx";
import ClosingPanel from "../components/ClosingPanel.jsx";
import NewCaseModal from "../components/NewCaseModal.jsx";

function QuickAction({ icon: Icon, title, description, onClick, to }) {
  const inner = (
    <>
      <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-teal-50 text-teal-700 border border-teal-100 transition-colors group-hover:bg-teal-700 group-hover:text-white group-hover:border-teal-700">
        <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
      </span>
      <div className="mt-4">
        <p className="text-sm font-semibold text-slate-900">{title}</p>
        <p className="mt-0.5 text-xs leading-relaxed text-slate-500">{description}</p>
      </div>
      <span className="mt-4 inline-flex h-6 w-6 items-center justify-center rounded-md text-slate-400 transition-colors group-hover:bg-teal-50 group-hover:text-teal-700">
        <ArrowRight className="h-4 w-4" aria-hidden="true" />
      </span>
    </>
  );
  const classes =
    "group card flex flex-col items-start p-5 text-left transition-all duration-150 hover:-translate-y-0.5 hover:border-teal-200 hover:shadow-[0_2px_4px_rgba(15,23,42,0.04),0_16px_32px_-20px_rgba(15,118,110,0.35)] focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40";
  if (to) {
    return (
      <Link to={to} className={classes}>
        {inner}
      </Link>
    );
  }
  return (
    <button type="button" onClick={onClick} className={classes}>
      {inner}
    </button>
  );
}

function HeroIllustration() {
  return (
    <div className="relative hidden h-32 w-48 shrink-0 sm:block lg:h-36 lg:w-60" aria-hidden="true">
      <div className="absolute right-8 top-2 h-24 w-32 rotate-[-8deg] rounded-xl border border-teal-200/70 bg-white/70 shadow-sm" />
      <div className="absolute right-3 top-5 h-24 w-32 rotate-[6deg] rounded-xl border border-teal-200/80 bg-white/85 shadow-sm" />
      <div className="absolute right-0 top-6 flex h-24 w-34 items-center gap-3 rounded-xl border border-teal-100 bg-white px-4 shadow-[0_12px_28px_-14px_rgba(15,118,110,0.45)]" style={{ width: "9.5rem" }}>
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-teal-700 text-white">
          <FileText className="h-5 w-5" />
        </div>
        <div className="flex-1 space-y-1.5">
          <div className="h-1.5 w-full rounded-full bg-slate-200" />
          <div className="h-1.5 w-4/5 rounded-full bg-slate-200" />
          <div className="h-1.5 w-3/5 rounded-full bg-teal-200" />
        </div>
      </div>
      <div className="absolute bottom-1 right-2 flex h-9 w-9 items-center justify-center rounded-full bg-teal-600 text-white shadow-lg ring-4 ring-white">
        <ShieldCheck className="h-4.5 w-4.5" />
      </div>
    </div>
  );
}

export default function Dashboard() {
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [newCaseOpen, setNewCaseOpen] = useState(false);

  const load = useCallback(async (silent = false) => {
    if (silent) setRefreshing(true);
    else setLoading(true);
    setError("");
    try {
      const res = await api.dashboard();
      setData(res);
    } catch (err) {
      setError(err.message || "Could not load the dashboard.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const recentCases = data?.recent_cases || [];
  const latestCase = recentCases[0] || null;
  const recentActivity = data?.recent_activity || [];

  const goLatest = (tab, fallback = "/cases") => {
    if (latestCase) navigate(`/cases/${latestCase.id}/${tab}`);
    else navigate(fallback);
  };

  return (
    <div className="space-y-6">
      {/* Hero */}
      <section className="relative overflow-hidden rounded-2xl border border-teal-100/80 bg-[linear-gradient(115deg,#f0fdfa_0%,#ffffff_42%,#ccfbf1_100%)] px-6 py-7 shadow-[0_1px_2px_rgba(15,23,42,0.04),0_12px_32px_-20px_rgba(15,118,110,0.35)] sm:px-8 sm:py-8">
        <div
          className="pointer-events-none absolute -right-16 -top-24 h-64 w-64 rounded-full bg-teal-200/30 blur-2xl"
          aria-hidden="true"
        />
        <div className="relative flex items-center justify-between gap-6">
          <div className="min-w-0">
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900 sm:text-[28px]">
              Welcome back, Suprit
            </h1>
            <p className="mt-1.5 max-w-xl text-sm leading-relaxed text-slate-600">
              Investigate with confidence. Every answer is backed by evidence, sources and citations.
            </p>
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-200/70 bg-white/80 px-3 py-1 text-xs font-medium text-teal-800">
                <FolderOpen className="h-3.5 w-3.5" />
                {loading ? "…" : pluralize(data?.case_count || 0, "case")}
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-200/70 bg-white/80 px-3 py-1 text-xs font-medium text-teal-800">
                <FileCheck2 className="h-3.5 w-3.5" />
                {loading ? "…" : `${data?.verified_files || 0} of ${data?.file_count || 0} files verified`}
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-200/70 bg-white/80 px-3 py-1 text-xs font-medium text-teal-800">
                <MessageSquare className="h-3.5 w-3.5" />
                {loading
                  ? "…"
                  : `${data?.queries_answered || 0} answered · ${data?.queries_abstained || 0} abstained`}
              </span>
            </div>
          </div>
          <HeroIllustration />
        </div>
      </section>

      {/* Quick actions */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Quick actions">
        <QuickAction
          icon={FolderPlus}
          title="New Case"
          description="Create a new investigation"
          onClick={() => setNewCaseOpen(true)}
        />
        <QuickAction
          icon={MessageSquare}
          title="Ask a Question"
          description="Search across all files"
          onClick={() => goLatest("chat")}
        />
        <QuickAction
          icon={FileSearch}
          title="View Evidence"
          description="Explore uploaded documents"
          onClick={() => goLatest("evidence")}
        />
        <QuickAction
          icon={FileText}
          title="Generate Report"
          description="Export professional report"
          onClick={() => goLatest("reports")}
        />
      </section>

      {/* Recent cases */}
      <section className="card overflow-hidden">
        <div className="flex items-center justify-between gap-3 px-5 pt-5 sm:px-6">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Recent Cases</h2>
            <p className="mt-0.5 text-xs text-slate-500">Jump back into your active investigations.</p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="btn-icon h-8 w-8"
              onClick={() => load(true)}
              title="Refresh dashboard"
              aria-label="Refresh dashboard"
              disabled={refreshing}
            >
              <RefreshCw className={cls("h-4 w-4", refreshing && "animate-spin")} />
            </button>
            <Link to="/cases" className="inline-flex items-center gap-1 text-sm font-medium text-teal-700 hover:text-teal-800">
              View all <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>

        {loading ? (
          <div className="space-y-3 p-6">
            {[0, 1, 2].map((i) => (
              <div key={i} className="flex animate-pulse items-center gap-3">
                <div className="h-9 w-9 rounded-lg bg-slate-100" />
                <div className="h-3.5 flex-1 max-w-xs rounded bg-slate-100" />
                <div className="h-6 w-20 rounded-md bg-slate-100" />
              </div>
            ))}
          </div>
        ) : error ? (
          <div className="px-6 py-8 text-center">
            <p className="text-sm font-medium text-red-700">{error}</p>
            <button type="button" className="btn btn-secondary btn-sm mt-3" onClick={() => load()}>
              Retry
            </button>
          </div>
        ) : recentCases.length === 0 ? (
          <EmptyState
            icon={FolderOpen}
            title="No cases yet"
            description="Create your first case and upload evidence, or load the fictional demo case to explore AutoPSY end to end."
          >
            <button type="button" className="btn btn-primary" onClick={() => setNewCaseOpen(true)}>
              <Plus className="h-4 w-4" /> New Case
            </button>
            <Link to="/cases" className="btn btn-secondary">
              Browse cases
            </Link>
          </EmptyState>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead>
                <tr className="border-y border-slate-100 bg-slate-50/60 text-[11px] uppercase tracking-wider text-slate-500">
                  <th className="px-5 py-2.5 font-medium sm:px-6">Case Name</th>
                  <th className="px-4 py-2.5 font-medium">Files</th>
                  <th className="px-4 py-2.5 font-medium">Last Activity</th>
                  <th className="px-4 py-2.5 font-medium">Status</th>
                  <th className="w-10 px-4 py-2.5" />
                </tr>
              </thead>
              <tbody>
                {recentCases.map((c) => (
                  <tr
                    key={c.id}
                    className="group cursor-pointer border-b border-slate-100 last:border-b-0 hover:bg-teal-50/30 transition-colors"
                    onClick={() => navigate(`/cases/${c.id}`)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        navigate(`/cases/${c.id}`);
                      }
                    }}
                    tabIndex={0}
                    role="link"
                    aria-label={`Open case ${c.name}`}
                  >
                    <td className="px-5 py-3.5 sm:px-6">
                      <div className="flex items-center gap-3">
                        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-teal-100 bg-teal-50 text-teal-700">
                          <FolderOpen className="h-4 w-4" />
                        </span>
                        <div className="min-w-0">
                          <p className="truncate font-medium text-slate-800 group-hover:text-teal-800">{c.name}</p>
                          <p className="truncate text-xs text-slate-500">Created by {c.created_by}</p>
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3.5 text-slate-600">{c.file_count}</td>
                    <td className="whitespace-nowrap px-4 py-3.5 text-slate-600">{formatDateTime(c.last_activity_at)}</td>
                    <td className="px-4 py-3.5">
                      <CaseStatusBadge status={c.status} />
                    </td>
                    <td className="px-4 py-3.5 text-slate-400">
                      <ChevronRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5 group-hover:text-teal-700" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Recent activity */}
      {!loading && !error && recentActivity.length > 0 ? (
        <section className="card overflow-hidden">
          <div className="flex items-center justify-between gap-3 px-5 pt-5 sm:px-6">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-teal-700" />
              <h2 className="text-base font-semibold text-slate-900">Recent Activity</h2>
            </div>
            <span className="text-xs text-slate-400">Audit trail · read-only</span>
          </div>
          <ul className="mt-3 divide-y divide-slate-100">
            {recentActivity.slice(0, 6).map((a) => (
              <li key={a.id} className="flex items-start gap-3 px-5 py-3 sm:px-6">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-teal-500" />
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium text-slate-800">{humanAction(a.action)}</p>
                  <p className="mt-0.5 break-words text-xs text-slate-500">{truncate(a.detail, 180)}</p>
                </div>
                <span className="shrink-0 whitespace-nowrap text-[11px] text-slate-400">{timeAgo(a.created_at)}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <ClosingPanel className="mt-8" />

      <NewCaseModal
        open={newCaseOpen}
        onClose={() => setNewCaseOpen(false)}
        onCreated={(created) => navigate(`/cases/${created.id}/evidence`)}
      />
    </div>
  );
}
