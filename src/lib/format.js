// Formatting helpers shared across the UI.

export function formatBytes(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function pad(n) {
  return String(n).padStart(2, "0");
}

export function formatDateTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return `${MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function formatDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return `${MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
}

export function formatTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  let h = d.getHours();
  const ampm = h >= 12 ? "PM" : "AM";
  h = h % 12 || 12;
  return `${h}:${pad(d.getMinutes())} ${ampm}`;
}

export function timeAgo(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const diff = Math.max(0, Date.now() - d.getTime());
  const min = Math.floor(diff / 60000);
  if (min < 1) return "just now";
  if (min < 60) return `${min} min ago`;
  const hr = Math.floor(min / 60);
  if (hr < 24) return `${hr} hr${hr > 1 ? "s" : ""} ago`;
  const days = Math.floor(hr / 24);
  if (days < 30) return `${days} day${days > 1 ? "s" : ""} ago`;
  return formatDate(iso);
}

export function formatScore(n) {
  const v = Number(n);
  if (!Number.isFinite(v)) return "—";
  return v.toFixed(2);
}

export function truncate(text, max = 160) {
  const s = String(text || "").replace(/\s+/g, " ").trim();
  if (s.length <= max) return s;
  return `${s.slice(0, max - 1).trimEnd()}…`;
}

export function titleCase(text) {
  return String(text || "")
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export function pluralize(n, singular, plural) {
  const count = Number(n) || 0;
  return `${count} ${count === 1 ? singular : plural || `${singular}s`}`;
}

// ---- Visual style maps ----------------------------------------------------

export const FILE_TYPE_STYLES = {
  PDF: { bg: "bg-red-50", text: "text-red-600", border: "border-red-100", label: "PDF" },
  CSV: { bg: "bg-emerald-50", text: "text-emerald-700", border: "border-emerald-100", label: "CSV" },
  JSON: { bg: "bg-violet-50", text: "text-violet-600", border: "border-violet-100", label: "JSON" },
  TXT: { bg: "bg-sky-50", text: "text-sky-600", border: "border-sky-100", label: "TXT" },
  LOG: { bg: "bg-amber-50", text: "text-amber-600", border: "border-amber-100", label: "LOG" },
};

export function fileTypeStyle(type) {
  return FILE_TYPE_STYLES[String(type || "").toUpperCase()] || FILE_TYPE_STYLES.TXT;
}

export const CASE_STATUS_TONES = {
  "In Progress": "teal",
  Open: "amber",
  Completed: "blue",
  Closed: "slate",
};

export const ENTITY_META = {
  person: { label: "Person", plural: "People", tone: "teal" },
  location: { label: "Location", plural: "Locations", tone: "blue" },
  device: { label: "Device", plural: "Devices", tone: "violet" },
  organization: { label: "Organization", plural: "Organizations", tone: "amber" },
  email: { label: "Email", plural: "Email addresses", tone: "slate" },
  ip: { label: "IP address", plural: "IP addresses", tone: "slate" },
  identifier: { label: "Identifier", plural: "Identifiers", tone: "slate" },
  date: { label: "Date", plural: "Dates", tone: "slate" },
};

export const EVENT_CATEGORY_STYLES = {
  access: { dot: "bg-teal-600", ring: "ring-teal-100", text: "text-teal-700", label: "Access record" },
  communication: { dot: "bg-blue-500", ring: "ring-blue-100", text: "text-blue-700", label: "Communication" },
  statement: { dot: "bg-amber-500", ring: "ring-amber-100", text: "text-amber-700", label: "Statement" },
  event: { dot: "bg-slate-500", ring: "ring-slate-100", text: "text-slate-700", label: "Event" },
  log: { dot: "bg-slate-500", ring: "ring-slate-100", text: "text-slate-700", label: "Log entry" },
};

export const AUDIT_ACTIONS = {
  case_created: "Case created",
  case_updated: "Case updated",
  case_deleted: "Case deleted",
  upload: "Evidence uploaded",
  processing_complete: "Evidence processed",
  processing_failed: "Processing failed",
  analysis_complete: "Analysis completed",
  analysis_run: "Analysis re-run",
  query: "Question asked",
  hash_reverified: "Hash re-verified",
  hash_mismatch: "Hash mismatch detected",
  report_generated: "Report generated",
  contradiction_updated: "Contradiction updated",
  contradictions_analyzed: "Contradictions analysed",
};

export function humanAction(action) {
  return AUDIT_ACTIONS[action] || titleCase(action);
}
