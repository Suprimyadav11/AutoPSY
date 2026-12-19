// Thin fetch wrapper around the AutoPSY FastAPI backend.
// All URLs are same-origin ("/api/...") and proxied to 127.0.0.1:8000 in dev.

const API_BASE = "/api";

export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function parseError(res) {
  try {
    const data = await res.json();
    const detail = data?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d) => (typeof d === "string" ? d : d?.msg || JSON.stringify(d)))
        .join("; ");
    }
    return JSON.stringify(data);
  } catch {
    return res.statusText || "Request failed";
  }
}

async function request(path, { method = "GET", body, isForm = false } = {}) {
  const opts = { method, headers: {} };
  if (body !== undefined && body !== null) {
    if (isForm) {
      opts.body = body;
    } else {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
  }
  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, opts);
  } catch {
    throw new ApiError("Unable to reach the AutoPSY backend. Is the API server running on port 8000?", 0);
  }
  if (!res.ok) {
    throw new ApiError(await parseError(res), res.status);
  }
  if (res.status === 204) return null;
  return res.json();
}

export const api = {
  health: () => request("/health"),
  dashboard: () => request("/dashboard"),

  // Cases
  listCases: ({ search, status } = {}) => {
    const params = new URLSearchParams();
    if (search) params.set("search", search);
    if (status && status !== "all") params.set("status", status);
    const qs = params.toString();
    return request(`/cases${qs ? `?${qs}` : ""}`);
  },
  createCase: (payload) => request("/cases", { method: "POST", body: payload }),
  createDemoCase: (payload = {}) => request("/cases/demo", { method: "POST", body: payload }),
  getCase: (caseId) => request(`/cases/${caseId}`),
  updateCase: (caseId, payload) => request(`/cases/${caseId}`, { method: "PATCH", body: payload }),
  deleteCase: (caseId) => request(`/cases/${caseId}`, { method: "DELETE" }),
  runAnalysis: (caseId) => request(`/cases/${caseId}/analysis/run`, { method: "POST" }),

  // Evidence
  listFiles: (caseId) => request(`/cases/${caseId}/files`),
  uploadFiles: (caseId, files) => {
    const form = new FormData();
    for (const file of files) form.append("files", file);
    return request(`/cases/${caseId}/upload`, { method: "POST", body: form, isForm: true });
  },
  fileContent: (caseId, fileId) => request(`/cases/${caseId}/files/${fileId}/content`),
  reverifyFile: (caseId, fileId) => request(`/cases/${caseId}/files/${fileId}/reverify`, { method: "POST" }),
  fileDownloadUrl: (caseId, fileId) => `${API_BASE}/cases/${caseId}/files/${fileId}/download`,

  // Investigation chat
  ask: (caseId, question) => request(`/cases/${caseId}/query`, { method: "POST", body: { question } }),
  listQueries: (caseId) => request(`/cases/${caseId}/queries`),

  // Analysis
  timeline: (caseId) => request(`/cases/${caseId}/timeline`),
  entities: (caseId) => request(`/cases/${caseId}/entities`),
  contradictions: (caseId) => request(`/cases/${caseId}/contradictions`),
  updateContradiction: (caseId, contradictionId, status) =>
    request(`/cases/${caseId}/contradictions/${contradictionId}`, { method: "PATCH", body: { status } }),
  analyzeContradictions: (caseId) => request(`/cases/${caseId}/contradictions`, { method: "POST" }),

  // Reports
  generateReport: (caseId, payload) => request(`/cases/${caseId}/report`, { method: "POST", body: payload }),
  listReports: (caseId) => request(`/cases/${caseId}/reports`),
  reportDownloadUrl: (caseId, reportId) => `${API_BASE}/cases/${caseId}/reports/${reportId}/download`,

  // Audit
  caseAudit: (caseId) => request(`/cases/${caseId}/audit`),
  globalAudit: () => request("/audit"),
};
