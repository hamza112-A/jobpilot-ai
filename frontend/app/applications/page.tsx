"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  API_URL,
  APPLICATION_STATUS_OPTIONS,
  ApplicationDashboard,
  ApplicationStatus,
  JobApplication,
  PaginatedApplications,
} from "../lib/types";

function fmtDate(value: string | null): string {
  return value ? new Date(value).toLocaleDateString() : "—";
}

function fmtDateTimeLocalInput(value: string | null): string {
  if (!value) return "";
  const d = new Date(value);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export default function ApplicationsPage() {
  const [applications, setApplications] = useState<PaginatedApplications | null>(null);
  const [dashboard, setDashboard] = useState<ApplicationDashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<ApplicationStatus | "">("");
  const [search, setSearch] = useState("");
  const [expandedId, setExpandedId] = useState<number | null>(null);

  const load = useCallback(() => {
    const params = new URLSearchParams({ page: "1", page_size: "50" });
    if (statusFilter) params.set("status", statusFilter);
    if (search.trim()) params.set("search", search.trim());

    fetch(`${API_URL}/applications?${params.toString()}`)
      .then((res) => res.json())
      .then((data: PaginatedApplications) => setApplications(data))
      .catch((err) => setError(String(err)));

    fetch(`${API_URL}/applications/dashboard`)
      .then((res) => res.json())
      .then((data: ApplicationDashboard) => setDashboard(data))
      .catch((err) => setError(String(err)));
  }, [statusFilter, search]);

  useEffect(() => {
    load();
  }, [load]);

  const updateApplication = async (id: number, payload: Record<string, unknown>) => {
    const res = await fetch(`${API_URL}/applications/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      throw new Error(body?.detail ?? `Request failed with status ${res.status}`);
    }
    load();
  };

  const deleteApplication = async (id: number) => {
    if (!confirm("Remove this application from tracking?")) return;
    await fetch(`${API_URL}/applications/${id}`, { method: "DELETE" });
    load();
  };

  return (
    <main className="mx-auto flex min-h-screen max-w-4xl flex-col gap-6 p-8">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-3xl font-bold">Application Tracker</h1>
          <p className="text-slate-500">Jobs you&apos;ve saved and your own progress on each — nothing here is submitted automatically.</p>
        </div>
        <div className="flex items-center gap-4">
          <a
            href={`${API_URL}/applications/export.csv`}
            className="text-sm text-slate-600 hover:underline"
          >
            Export CSV ↓
          </a>
          <Link href="/analytics" className="text-sm text-slate-600 hover:underline">
            Analytics →
          </Link>
          <Link href="/" className="text-sm text-slate-600 hover:underline">
            ← Back to jobs
          </Link>
        </div>
      </div>

      {error && <p className="text-red-600">{error}</p>}

      {dashboard && (
        <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
          <StatTile label="Saved" value={dashboard.total_saved} />
          <StatTile label="Applied+" value={dashboard.total_applied} />
          <StatTile label="Interviews" value={dashboard.active_interviews} />
          <StatTile label="Assessments" value={dashboard.active_assessments} />
          <StatTile label="Offers" value={dashboard.offers} highlight="green" />
          <StatTile label="Rejections" value={dashboard.rejections} highlight="red" />
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <select
          className="input w-auto"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as ApplicationStatus | "")}
        >
          <option value="">All statuses</option>
          {APPLICATION_STATUS_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        <input
          className="input w-auto flex-1"
          placeholder="Search by job title or company…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      {applications && applications.items.length === 0 && (
        <p className="text-slate-400">
          No applications yet. Save a job from the main dashboard to start tracking it here.
        </p>
      )}

      <div className="flex flex-col gap-3">
        {applications?.items.map((app) => (
          <ApplicationCard
            key={app.id}
            application={app}
            expanded={expandedId === app.id}
            onToggleExpand={() => setExpandedId(expandedId === app.id ? null : app.id)}
            onUpdate={(payload) => updateApplication(app.id, payload)}
            onDelete={() => deleteApplication(app.id)}
            onNoteAdded={load}
          />
        ))}
      </div>

      <style jsx global>{`
        .input {
          border: 1px solid #e2e8f0;
          border-radius: 0.375rem;
          padding: 0.5rem;
          font-size: 0.875rem;
        }
      `}</style>
    </main>
  );
}

function StatTile({ label, value, highlight }: { label: string; value: number; highlight?: "green" | "red" }) {
  const style =
    highlight === "green"
      ? "bg-green-50 text-green-700"
      : highlight === "red"
        ? "bg-red-50 text-red-700"
        : "bg-white text-slate-900";
  return (
    <div className={`rounded-lg border border-slate-200 p-3 text-center shadow-sm ${style}`}>
      <div className="text-2xl font-bold">{value}</div>
      <div className="text-xs text-slate-500">{label}</div>
    </div>
  );
}

const STATUS_STYLES: Record<ApplicationStatus, string> = {
  interested: "bg-slate-100 text-slate-700",
  to_apply: "bg-blue-100 text-blue-700",
  applied: "bg-indigo-100 text-indigo-700",
  assessment: "bg-amber-100 text-amber-700",
  interview: "bg-purple-100 text-purple-700",
  rejected: "bg-red-100 text-red-700",
  offer: "bg-green-100 text-green-700",
  withdrawn: "bg-slate-200 text-slate-500",
};

function ApplicationCard({
  application,
  expanded,
  onToggleExpand,
  onUpdate,
  onDelete,
  onNoteAdded,
}: {
  application: JobApplication;
  expanded: boolean;
  onToggleExpand: () => void;
  onUpdate: (payload: Record<string, unknown>) => Promise<void>;
  onDelete: () => void;
  onNoteAdded: () => void;
}) {
  const [noteContent, setNoteContent] = useState("");
  const [savingNote, setSavingNote] = useState(false);
  const [updateError, setUpdateError] = useState<string | null>(null);
  const job = application.job;

  const addNote = async () => {
    if (!noteContent.trim()) return;
    setSavingNote(true);
    try {
      await fetch(`${API_URL}/applications/${application.id}/notes`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content: noteContent.trim() }),
      });
      setNoteContent("");
      onNoteAdded();
    } finally {
      setSavingNote(false);
    }
  };

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h3 className="font-semibold text-slate-900">
            {job.url ? (
              <a href={job.url} target="_blank" rel="noopener noreferrer" className="hover:underline">
                {job.title}
              </a>
            ) : (
              job.title
            )}
          </h3>
          <p className="text-sm text-slate-600">
            {job.company ?? "Unknown company"}
            {job.location ? ` · ${job.location}` : ""}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            Saved {fmtDate(application.created_at)} · Last updated {fmtDate(application.updated_at)}
          </p>
        </div>
        <select
          className={`rounded px-2 py-1 text-xs font-semibold ${STATUS_STYLES[application.status]}`}
          value={application.status}
          onChange={(e) => {
            setUpdateError(null);
            onUpdate({ status: e.target.value }).catch((err) => setUpdateError(String(err)));
          }}
        >
          {APPLICATION_STATUS_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      </div>

      {updateError && <p className="mt-1 text-xs text-red-600">{updateError}</p>}

      <div className="mt-2 grid grid-cols-3 gap-2 text-xs text-slate-500">
        <DateField
          label="Applied"
          value={application.applied_at}
          onChange={(v) => onUpdate({ applied_at: v })}
        />
        <DateField label="Deadline" value={application.deadline} onChange={(v) => onUpdate({ deadline: v })} />
        <DateField
          label="Interview"
          value={application.interview_at}
          onChange={(v) => onUpdate({ interview_at: v })}
        />
      </div>

      <div className="mt-3 flex items-center gap-3">
        <button onClick={onToggleExpand} className="text-xs text-slate-600 hover:underline">
          {expanded ? "Hide details" : `Notes (${application.notes.length}) & history`}
        </button>
        <button onClick={onDelete} className="text-xs text-red-600 hover:underline">
          Remove
        </button>
      </div>

      {expanded && (
        <div className="mt-3 flex flex-col gap-3 border-t border-slate-100 pt-3">
          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Notes</h4>
            <ul className="mt-1 flex flex-col gap-1">
              {application.notes.map((n) => (
                <li key={n.id} className="rounded bg-slate-50 p-2 text-xs text-slate-700">
                  {n.content}
                  <span className="ml-2 text-slate-400">{fmtDate(n.created_at)}</span>
                </li>
              ))}
            </ul>
            <div className="mt-2 flex gap-2">
              <input
                className="input flex-1"
                placeholder="Add a note…"
                value={noteContent}
                onChange={(e) => setNoteContent(e.target.value)}
              />
              <button
                onClick={addNote}
                disabled={savingNote}
                className="rounded bg-slate-900 px-3 py-1 text-xs font-medium text-white hover:bg-slate-700 disabled:opacity-50"
              >
                Add
              </button>
            </div>
          </div>

          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Status history</h4>
            <ul className="mt-1 flex flex-col gap-1 text-xs text-slate-500">
              {application.status_history.map((h) => (
                <li key={h.id}>
                  {fmtDate(h.changed_at)}: {h.from_status ?? "created"} → {h.to_status}
                  {h.note ? ` — ${h.note}` : ""}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}

function DateField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string | null;
  onChange: (value: string | null) => void;
}) {
  return (
    <label className="flex flex-col gap-1">
      {label}
      <input
        type="datetime-local"
        className="input"
        value={fmtDateTimeLocalInput(value)}
        onChange={(e) => onChange(e.target.value ? new Date(e.target.value).toISOString() : null)}
      />
    </label>
  );
}
