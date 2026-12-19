import { useEffect, useState } from "react";
import { FolderPlus } from "lucide-react";
import { api } from "../lib/api.js";
import { Modal, Spinner, useToast } from "./Ui.jsx";

const STATUS_OPTIONS = ["In Progress", "Open", "Completed"];

export default function NewCaseModal({ open, onClose, onCreated }) {
  const { push } = useToast();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [incidentDate, setIncidentDate] = useState("");
  const [status, setStatus] = useState("In Progress");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (open) {
      setName("");
      setDescription("");
      setIncidentDate("");
      setStatus("In Progress");
      setSaving(false);
      setError("");
    }
  }, [open]);

  const submit = async (e) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("Please give the case a name.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const created = await api.createCase({
        name: trimmed,
        description: description.trim(),
        incident_date: incidentDate || null,
        status,
      });
      push({ tone: "success", title: "Case created", message: `“${created.name}” is ready for evidence.` });
      onCreated?.(created);
      onClose?.();
    } catch (err) {
      setError(err.message || "Could not create the case.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={saving ? undefined : onClose}
      title="Create a new case"
      subtitle="Open a workspace for one investigation. Files, questions and analysis stay isolated to this case."
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose} disabled={saving}>
            Cancel
          </button>
          <button type="submit" form="new-case-form" className="btn btn-primary" disabled={saving}>
            {saving ? <Spinner className="h-4 w-4" /> : <FolderPlus className="h-4 w-4" />}
            {saving ? "Creating…" : "Create Case"}
          </button>
        </>
      }
    >
      <form id="new-case-form" onSubmit={submit} className="space-y-4">
        <div>
          <label className="label" htmlFor="case-name">
            Case name <span className="text-red-500">*</span>
          </label>
          <input
            id="case-name"
            className="input"
            placeholder="e.g. Building Access Breach"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={200}
            autoFocus
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="case-description">
            Description <span className="font-normal text-slate-400">(optional)</span>
          </label>
          <textarea
            id="case-description"
            className="input min-h-[84px] resize-y"
            placeholder="Brief context about the incident under investigation…"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="label" htmlFor="case-incident-date">
              Incident date <span className="font-normal text-slate-400">(optional)</span>
            </label>
            <input
              id="case-incident-date"
              type="date"
              className="input"
              value={incidentDate}
              onChange={(e) => setIncidentDate(e.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="case-status">
              Status
            </label>
            <select id="case-status" className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
              {STATUS_OPTIONS.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>
        </div>
        {error ? (
          <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">
            {error}
          </p>
        ) : null}
      </form>
    </Modal>
  );
}
