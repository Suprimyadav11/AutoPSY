import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { Bell, Search } from "lucide-react";
import { LogoMark, cls } from "./Ui.jsx";

function TopNav() {
  const navigate = useNavigate();
  const location = useLocation();
  const [query, setQuery] = useState("");
  const [bellOpen, setBellOpen] = useState(false);

  // Keep the nav search in sync when the cases page is filtered via the URL.
  useEffect(() => {
    const params = new URLSearchParams(location.search);
    if (location.pathname === "/cases") {
      setQuery(params.get("search") || "");
    }
  }, [location.pathname, location.search]);

  const submit = (e) => {
    e.preventDefault();
    const q = query.trim();
    navigate(q ? `/cases?search=${encodeURIComponent(q)}` : "/cases");
  };

  const navLinkClass = ({ isActive }) =>
    cls(
      "rounded-lg px-3 py-1.5 text-sm font-medium transition-colors",
      isActive ? "bg-teal-50 text-teal-800" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
    );

  return (
    <header className="sticky top-0 z-40 border-b border-slate-200/80 bg-white/90 backdrop-blur supports-[backdrop-filter]:bg-white/80">
      <div className="mx-auto flex h-16 w-full max-w-[1400px] items-center gap-4 px-4 sm:px-6 lg:px-8">
        <Link to="/" className="flex items-center gap-2.5 shrink-0" aria-label="AutoPSY home">
          <LogoMark size={34} />
          <span className="flex flex-col leading-none">
            <span className="text-[17px] font-bold tracking-tight text-slate-900">AutoPSY</span>
            <span className="mt-1 hidden text-[10.5px] font-medium tracking-wide text-teal-700 sm:block">
              Proof. Sources. You decide.
            </span>
          </span>
        </Link>

        <nav className="ml-2 hidden items-center gap-1 md:flex" aria-label="Primary">
          <NavLink to="/" end className={navLinkClass}>
            Dashboard
          </NavLink>
          <NavLink to="/cases" className={navLinkClass}>
            Cases
          </NavLink>
        </nav>

        <form onSubmit={submit} className="mx-auto hidden w-full max-w-sm flex-1 md:block" role="search">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search across all cases..."
              aria-label="Search across all cases"
              className="w-full rounded-lg border border-slate-200 bg-slate-50/80 py-2 pl-9 pr-3 text-sm text-slate-700 placeholder:text-slate-400 focus:border-teal-600/50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-teal-600/15"
            />
          </div>
        </form>

        <div className="ml-auto flex items-center gap-1.5 md:ml-0">
          <Link to="/cases" className="btn-icon h-9 w-9 md:hidden" aria-label="Search cases">
            <Search className="h-4.5 w-4.5" />
          </Link>
          <div className="relative">
            <button
              type="button"
              className="btn-icon relative h-9 w-9"
              aria-label="Notifications"
              onClick={() => setBellOpen((v) => !v)}
              onBlur={() => setTimeout(() => setBellOpen(false), 150)}
            >
              <Bell className="h-[18px] w-[18px]" />
              <span className="absolute right-2 top-2 h-1.5 w-1.5 rounded-full bg-teal-500 ring-2 ring-white" />
            </button>
            {bellOpen ? (
              <div className="absolute right-0 top-11 w-72 rounded-xl border border-slate-200 bg-white p-4 shadow-xl z-50">
                <p className="text-sm font-semibold text-slate-800">Audit notifications</p>
                <p className="mt-1 text-xs leading-relaxed text-slate-500">
                  AutoPSY records every upload, hash check, question and report in each case&apos;s audit log. Open a case
                  and select <span className="font-medium text-slate-700">Audit Log</span> to review its activity.
                </p>
              </div>
            ) : null}
          </div>
          <span className="ml-1 h-6 w-px bg-slate-200" aria-hidden="true" />
          <div
            className="ml-1 flex h-9 w-9 items-center justify-center rounded-full bg-slate-900 text-xs font-semibold text-white ring-2 ring-white shadow-sm"
            title="Suprit Yadav"
            aria-label="Signed in as Suprit Yadav"
          >
            SY
          </div>
        </div>
      </div>
    </header>
  );
}

export default function Layout() {
  return (
    <div className="flex min-h-screen flex-col">
      <TopNav />
      <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        <Outlet />
      </main>
      <footer className="border-t border-slate-200/70 bg-white/60">
        <div className="mx-auto flex w-full max-w-[1400px] flex-col items-start justify-between gap-2 px-4 py-5 text-xs text-slate-500 sm:flex-row sm:items-center sm:px-6 lg:px-8">
          <p>
            <span className="font-semibold text-slate-700">AutoPSY</span> — investigative assistance only. AutoPSY does
            not determine guilt, prove that a statement is true, or replace professional judgment.
          </p>
          <p className="shrink-0">Evidence-grounded · Hallucination-minimizing</p>
        </div>
      </footer>
    </div>
  );
}
