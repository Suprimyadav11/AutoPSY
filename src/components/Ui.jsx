import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  AlertTriangle,
  Braces,
  Check,
  CheckCircle2,
  Clipboard,
  FileSpreadsheet,
  FileText,
  Info,
  Loader2,
  ScrollText,
  ShieldAlert,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";

export function cls(...parts) {
  return parts.filter(Boolean).join(" ");
}

// ---------------------------------------------------------------------------
// Logo
// ---------------------------------------------------------------------------
export function LogoMark({ size = 34 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className="shrink-0">
      <defs>
        <linearGradient id="autopsy-logo-grad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#14B8A6" />
          <stop offset="55%" stopColor="#0F766E" />
          <stop offset="100%" stopColor="#134E4A" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill="url(#autopsy-logo-grad)" />
      <path
        d="M9.5 17.6c0-4 3-7 7-7 3.5 0 6.1 2.3 6.1 5.2 0 2.4-1.8 4.2-4.3 4.2h-3.6"
        fill="none"
        stroke="white"
        strokeWidth="2.3"
        strokeLinecap="round"
      />
      <circle cx="14.8" cy="17.5" r="1.9" fill="white" />
    </svg>
  );
}

// ---------------------------------------------------------------------------
// Spinner
// ---------------------------------------------------------------------------
export function Spinner({ className = "h-4 w-4" }) {
  return <Loader2 className={cls(className, "animate-spin")} aria-hidden="true" />;
}

// ---------------------------------------------------------------------------
// Badge / pills
// ---------------------------------------------------------------------------
const TONES = {
  teal: "bg-teal-50 text-teal-700 border border-teal-200/70",
  green: "bg-emerald-50 text-emerald-700 border border-emerald-200/70",
  blue: "bg-sky-50 text-sky-700 border border-sky-200/70",
  amber: "bg-amber-50 text-amber-800 border border-amber-200/80",
  red: "bg-red-50 text-red-700 border border-red-200/70",
  violet: "bg-violet-50 text-violet-700 border border-violet-200/70",
  slate: "bg-slate-100 text-slate-600 border border-slate-200/80",
  outline: "bg-white text-slate-600 border border-slate-200",
};

export function Badge({ tone = "slate", children, className = "", icon: Icon }) {
  return (
    <span className={cls("chip", TONES[tone] || TONES.slate, className)}>
      {Icon ? <Icon className="h-3 w-3" aria-hidden="true" /> : null}
      {children}
    </span>
  );
}

export function CaseStatusBadge({ status }) {
  const map = {
    "In Progress": { tone: "teal", dot: "bg-teal-500" },
    Open: { tone: "amber", dot: "bg-amber-500" },
    Completed: { tone: "blue", dot: "bg-sky-500" },
    Closed: { tone: "slate", dot: "bg-slate-400" },
  };
  const conf = map[status] || map["In Progress"];
  return (
    <Badge tone={conf.tone} className="rounded-md px-2 py-0.5">
      <span className={cls("h-1.5 w-1.5 rounded-full", conf.dot)} />
      {status || "In Progress"}
    </Badge>
  );
}

export function FileStatusBadge({ status }) {
  if (status === "verified") {
    return (
      <Badge tone="green" className="rounded-md">
        <Check className="h-3 w-3" strokeWidth={3} /> Verified
      </Badge>
    );
  }
  if (status === "processing") {
    return (
      <Badge tone="blue" className="rounded-md">
        <Spinner className="h-3 w-3" /> Processing
      </Badge>
    );
  }
  if (status === "tampered") {
    return (
      <Badge tone="red" className="rounded-md">
        <ShieldAlert className="h-3 w-3" /> Hash mismatch
      </Badge>
    );
  }
  return (
    <Badge tone="red" className="rounded-md">
      <XCircle className="h-3 w-3" /> Error
    </Badge>
  );
}

export function FileTypeTile({ type, size = "md" }) {
  const t = String(type || "").toUpperCase();
  const styles = {
    PDF: "bg-red-50 text-red-500 border-red-100",
    CSV: "bg-emerald-50 text-emerald-600 border-emerald-100",
    JSON: "bg-violet-50 text-violet-600 border-violet-100",
    TXT: "bg-sky-50 text-sky-600 border-sky-100",
    LOG: "bg-amber-50 text-amber-600 border-amber-100",
  }[t] || "bg-slate-50 text-slate-500 border-slate-200";
  const Icon = { CSV: FileSpreadsheet, JSON: Braces, TXT: FileText, LOG: ScrollText, PDF: FileText }[t] || FileText;
  const box = size === "sm" ? "h-7 w-7 rounded-md" : "h-9 w-9 rounded-lg";
  const ic = size === "sm" ? "h-3.5 w-3.5" : "h-4 w-4";
  return (
    <span className={cls("inline-flex items-center justify-center border shrink-0", box, styles)}>
      <Icon className={ic} aria-hidden="true" />
    </span>
  );
}

// ---------------------------------------------------------------------------
// Modal
// ---------------------------------------------------------------------------
export function Modal({ open, onClose, title, subtitle, children, footer, size = "md", hideClose = false }) {
  const panelRef = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => {
      if (e.key === "Escape") onClose?.();
    };
    document.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [open, onClose]);

  if (!open) return null;
  const widths = { sm: "max-w-md", md: "max-w-xl", lg: "max-w-3xl", xl: "max-w-5xl" };
  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 backdrop-blur-[2px] p-4 sm:p-6"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose?.();
      }}
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div
        ref={panelRef}
        className={cls(
          "relative my-6 w-full rounded-2xl bg-white shadow-2xl shadow-slate-900/20 border border-slate-200 animate-fade-up",
          widths[size] || widths.md
        )}
      >
        {(title || !hideClose) && (
          <div className="flex items-start justify-between gap-4 border-b border-slate-100 px-6 py-4">
            <div>
              <h3 className="text-base font-semibold text-slate-900">{title}</h3>
              {subtitle ? <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p> : null}
            </div>
            {!hideClose && (
              <button type="button" className="btn-icon h-8 w-8" onClick={onClose} aria-label="Close">
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
        )}
        <div className="px-6 py-5">{children}</div>
        {footer ? <div className="flex items-center justify-end gap-2 border-t border-slate-100 px-6 py-4">{footer}</div> : null}
      </div>
    </div>,
    document.body
  );
}

// ---------------------------------------------------------------------------
// Empty state
// ---------------------------------------------------------------------------
export function EmptyState({ icon: Icon, title, description, children, className = "" }) {
  return (
    <div className={cls("flex flex-col items-center justify-center text-center px-6 py-12", className)}>
      {Icon ? (
        <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-teal-50 text-teal-700 border border-teal-100">
          <Icon className="h-6 w-6" aria-hidden="true" />
        </div>
      ) : null}
      <h3 className="text-base font-semibold text-slate-800">{title}</h3>
      {description ? <p className="mt-1 max-w-md text-sm text-slate-500">{description}</p> : null}
      {children ? <div className="mt-4 flex flex-wrap items-center justify-center gap-2">{children}</div> : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Copy button
// ---------------------------------------------------------------------------
export function CopyButton({ text, label = "Copy", className = "" }) {
  const [copied, setCopied] = useState(false);
  const timer = useRef(null);
  const onCopy = async (e) => {
    e.stopPropagation();
    try {
      await navigator.clipboard.writeText(text || "");
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text || "";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
      } catch {
        /* ignore */
      }
      document.body.removeChild(ta);
    }
    setCopied(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setCopied(false), 1600);
  };
  useEffect(() => () => clearTimeout(timer.current), []);
  return (
    <button
      type="button"
      onClick={onCopy}
      className={cls("btn-icon h-7 w-7", className)}
      title={copied ? "Copied!" : label}
      aria-label={label}
    >
      {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Clipboard className="h-3.5 w-3.5" />}
    </button>
  );
}

// ---------------------------------------------------------------------------
// Toasts
// ---------------------------------------------------------------------------
const ToastContext = createContext(null);

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const counter = useRef(0);

  const dismiss = useCallback((id) => {
    setToasts((list) => list.filter((t) => t.id !== id));
  }, []);

  const push = useCallback(
    (toast) => {
      counter.current += 1;
      const id = counter.current;
      const item = { id, tone: "success", duration: 4800, ...toast };
      setToasts((list) => [...list.slice(-4), item]);
      if (item.duration > 0) {
        setTimeout(() => dismiss(id), item.duration);
      }
      return id;
    },
    [dismiss]
  );

  const value = useMemo(() => ({ push, dismiss }), [push, dismiss]);

  const icons = {
    success: <CheckCircle2 className="h-4 w-4 text-emerald-600" />,
    error: <XCircle className="h-4 w-4 text-red-600" />,
    warning: <AlertTriangle className="h-4 w-4 text-amber-600" />,
    info: <Info className="h-4 w-4 text-sky-600" />,
  };
  const bars = {
    success: "bg-emerald-500",
    error: "bg-red-500",
    warning: "bg-amber-500",
    info: "bg-sky-500",
  };

  return (
    <ToastContext.Provider value={value}>
      {children}
      {createPortal(
        <div className="pointer-events-none fixed inset-x-0 bottom-4 z-[70] flex flex-col items-center gap-2 px-4 sm:items-end sm:pr-6">
          {toasts.map((t) => (
            <div
              key={t.id}
              className="pointer-events-auto relative w-full max-w-sm overflow-hidden rounded-xl border border-slate-200 bg-white p-3.5 pr-9 shadow-lg shadow-slate-900/10 animate-fade-up"
              role="status"
            >
              <span className={cls("absolute inset-y-0 left-0 w-1", bars[t.tone] || bars.info)} />
              <div className="flex items-start gap-2.5 pl-1.5">
                <span className="mt-0.5 shrink-0">{icons[t.tone] || icons.info}</span>
                <div className="min-w-0">
                  {t.title ? <p className="text-sm font-semibold text-slate-800">{t.title}</p> : null}
                  {t.message ? <p className="mt-0.5 text-xs leading-relaxed text-slate-600 break-words">{t.message}</p> : null}
                </div>
              </div>
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                className="btn-icon absolute right-1.5 top-1.5 h-6 w-6"
                aria-label="Dismiss notification"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>,
        document.body
      )}
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    // Safe fallback if a component is rendered outside the provider.
    return { push: () => {}, dismiss: () => {} };
  }
  return ctx;
}

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------
export function VerifiedPill({ label = "Verified", className = "" }) {
  return (
    <span
      className={cls(
        "inline-flex items-center gap-1 rounded-md bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700 border border-emerald-100",
        className
      )}
    >
      <ShieldCheck className="h-3 w-3" aria-hidden="true" />
      {label}
    </span>
  );
}

export function Notice({ tone = "amber", icon: Icon, children, className = "" }) {
  const styles = {
    amber: "border-amber-200 bg-amber-50 text-amber-900",
    teal: "border-teal-200 bg-teal-50 text-teal-900",
    slate: "border-slate-200 bg-slate-50 text-slate-700",
    red: "border-red-200 bg-red-50 text-red-800",
    blue: "border-sky-200 bg-sky-50 text-sky-900",
  };
  const FallbackIcon = tone === "red" ? XCircle : tone === "teal" ? ShieldCheck : tone === "blue" ? Info : AlertTriangle;
  const I = Icon || FallbackIcon;
  return (
    <div className={cls("flex items-start gap-2.5 rounded-xl border px-3.5 py-3 text-sm", styles[tone] || styles.slate, className)}>
      <I className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0 leading-relaxed">{children}</div>
    </div>
  );
}

export function PageHeader({ title, subtitle, actions, icon: Icon }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-start gap-3">
        {Icon ? (
          <span className="mt-0.5 hidden h-10 w-10 items-center justify-center rounded-xl bg-teal-50 text-teal-700 border border-teal-100 sm:inline-flex">
            <Icon className="h-5 w-5" />
          </span>
        ) : null}
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
          {subtitle ? <p className="mt-1 text-sm text-slate-500">{subtitle}</p> : null}
        </div>
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}
