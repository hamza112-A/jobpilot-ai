"use client";

import Link from "next/link";
import { Fragment, useCallback, useEffect, useState } from "react";
import {
  API_URL,
  ApplicationDashboard,
  ApplicationRecommendation,
  EXPERIENCE_BUCKET_OPTIONS,
  ExperienceBucket,
  FreshnessTier,
  Job,
  JobAIEvaluation,
  JobImportPreview,
  JobsSummary,
  JobSourceOption,
  PaginatedJobs,
  RemoteEligibility,
} from "./lib/types";

type HealthResponse = {
  status: string;
  database: string;
  detail?: string;
};

type DiscoveryResult = {
  discovery_run_id: number | null;
  status: string;
  sources: {
    source: string;
    status: string;
    fetched: number;
    matched: number;
    created: number;
    updated: number;
    duplicates?: number;
    rejected_role?: number;
    rejected_level?: number;
    rejected_location?: number;
    error?: string;
  }[];
};

type LastDiscoveryRun = {
  id: number;
  triggered_by: string;
  status: string;
  started_at: string;
  finished_at: string | null;
};

type ClassificationBreakdown = {
  role_matched: number;
  seniority: Record<string, number>;
  location: Record<string, number>;
  sample_rejected: { title: string; location: string | null; reason: string }[];
};

type SourceHealth = {
  source_name: string;
  enabled: boolean;
  last_attempted_at: string | null;
  last_successful_at: string | null;
  last_status: string | null;
  jobs_fetched: number | null;
  jobs_matched: number | null;
  jobs_created: number | null;
  jobs_updated: number | null;
  jobs_duplicates: number | null;
  jobs_rejected_role: number | null;
  jobs_rejected_level: number | null;
  jobs_rejected_location: number | null;
  pakistani_opportunities: number;
  pakistan_eligible_remote: number;
  last_error: string | null;
  classification_breakdown: ClassificationBreakdown | null;
};

type SchedulerStatus = {
  scheduler_active: boolean;
  next_run_at: string | null;
  interval_hours: number;
  last_discovery_run: LastDiscoveryRun | null;
  sources: SourceHealth[];
};

const SCHEDULER_STATUS_POLL_MS = 30_000;
const HIGHLY_RELEVANT_MIN_SCORE = 50;

export default function Home() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [jobs, setJobs] = useState<PaginatedJobs | null>(null);
  const [jobsError, setJobsError] = useState<string | null>(null);

  const [discovering, setDiscovering] = useState(false);
  const [discoveryResult, setDiscoveryResult] = useState<DiscoveryResult | null>(null);

  const [schedulerStatus, setSchedulerStatus] = useState<SchedulerStatus | null>(null);
  const [schedulerError, setSchedulerError] = useState<string | null>(null);

  const [highlyRelevantOnly, setHighlyRelevantOnly] = useState(false);
  const [freshness, setFreshness] = useState<FreshnessTier>("recent");
  const [sourceId, setSourceId] = useState<string>("");
  const [locationFilter, setLocationFilter] = useState("");
  const [remoteEligibility, setRemoteEligibility] = useState<RemoteEligibility | "">("");
  const [experienceBucket, setExperienceBucket] = useState<ExperienceBucket | "">("");
  const [expandedDiagnostics, setExpandedDiagnostics] = useState<string | null>(null);
  const [showImportForm, setShowImportForm] = useState(false);
  const [showEmailImportForm, setShowEmailImportForm] = useState(false);
  const [emailImportUrl, setEmailImportUrl] = useState<string | null>(null);

  const [sources, setSources] = useState<JobSourceOption[]>([]);
  const [summary, setSummary] = useState<JobsSummary | null>(null);
  const [applicationDashboard, setApplicationDashboard] = useState<ApplicationDashboard | null>(null);

  const loadHealth = useCallback(() => {
    fetch(`${API_URL}/health`)
      .then((res) => res.json())
      .then((data: HealthResponse) => setHealth(data))
      .catch((err) => setHealthError(String(err)));
  }, []);

  const loadJobs = useCallback(() => {
    const params = new URLSearchParams({ page: "1", page_size: "20", freshness });
    if (highlyRelevantOnly) params.set("min_score", String(HIGHLY_RELEVANT_MIN_SCORE));
    if (sourceId) params.set("source_id", sourceId);
    if (locationFilter.trim()) params.set("location", locationFilter.trim());
    if (remoteEligibility) params.set("remote_eligibility", remoteEligibility);
    if (experienceBucket) params.set("experience_bucket", experienceBucket);

    fetch(`${API_URL}/jobs?${params.toString()}`)
      .then((res) => res.json())
      .then((data: PaginatedJobs) => setJobs(data))
      .catch((err) => setJobsError(String(err)));
  }, [freshness, highlyRelevantOnly, sourceId, locationFilter, remoteEligibility, experienceBucket]);

  const loadSchedulerStatus = useCallback(() => {
    fetch(`${API_URL}/scheduler/status`)
      .then((res) => res.json())
      .then((data: SchedulerStatus) => setSchedulerStatus(data))
      .catch((err) => setSchedulerError(String(err)));
  }, []);

  const loadSummary = useCallback(() => {
    fetch(`${API_URL}/jobs/summary`)
      .then((res) => res.json())
      .then((data: JobsSummary) => setSummary(data))
      .catch(() => undefined);
    fetch(`${API_URL}/applications/dashboard`)
      .then((res) => res.json())
      .then((data: ApplicationDashboard) => setApplicationDashboard(data))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    fetch(`${API_URL}/jobs/sources`)
      .then((res) => res.json())
      .then((data: JobSourceOption[]) => setSources(data))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    loadHealth();
    loadSchedulerStatus();
    loadSummary();
    // The scheduler runs discovery on its own schedule in the background,
    // so this page polls for status rather than relying only on the
    // manual "Run Discovery" button's own refresh.
    const interval = setInterval(loadSchedulerStatus, SCHEDULER_STATUS_POLL_MS);
    return () => clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadHealth, loadSchedulerStatus, loadSummary]);

  useEffect(() => {
    loadJobs();
  }, [loadJobs]);

  const runDiscovery = async () => {
    setDiscovering(true);
    setDiscoveryResult(null);
    try {
      const res = await fetch(`${API_URL}/discovery/run`, { method: "POST" });
      const data: DiscoveryResult = await res.json();
      setDiscoveryResult(data);
      loadJobs();
      loadSchedulerStatus();
      loadSummary();
    } catch (err) {
      setJobsError(String(err));
    } finally {
      setDiscovering(false);
    }
  };

  const isOk = health?.status === "ok";

  return (
    <main className="mx-auto flex min-h-screen max-w-4xl flex-col gap-6 p-8">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-3xl font-bold">JobPilot AI</h1>
          <p className="text-slate-500">Free, local-first job discovery, matching and application tracking</p>
        </div>
        <div className="flex gap-4">
          <Link href="/applications" className="text-sm text-slate-600 hover:underline">
            Application tracker →
          </Link>
          <Link href="/analytics" className="text-sm text-slate-600 hover:underline">
            Analytics →
          </Link>
          <Link href="/profile" className="text-sm text-slate-600 hover:underline">
            Candidate profile →
          </Link>
        </div>
      </div>

      {(summary || applicationDashboard) && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <StatTile label="Total discovered" value={summary?.total_jobs ?? 0} />
          <StatTile label="Recent (≤7d)" value={summary?.recent_jobs ?? 0} />
          <StatTile
            label={`High match (≥${summary?.high_match_threshold ?? 70})`}
            value={summary?.high_match_jobs ?? 0}
          />
          <StatTile label="Saved" value={summary?.saved_jobs ?? 0} highlight="indigo" />
          <StatTile label="Applied+" value={applicationDashboard?.total_applied ?? 0} />
          <StatTile label="Interviews" value={applicationDashboard?.active_interviews ?? 0} />
          <StatTile label="Offers" value={applicationDashboard?.offers ?? 0} highlight="green" />
          <StatTile label="Rejections" value={applicationDashboard?.rejections ?? 0} highlight="red" />
        </div>
      )}

      <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-600">Backend Health</h2>
          {healthError && <span className="text-xs text-red-600">{healthError}</span>}
          {health && (
            <div className="flex gap-2">
              <StatusBadge ok={isOk} value={health.status} />
              <StatusBadge ok={health.database === "connected"} value={health.database} />
            </div>
          )}
        </div>
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-600">Scheduler</h2>
          {schedulerError && <span className="text-xs text-red-600">{schedulerError}</span>}
          {schedulerStatus && (
            <StatusBadge
              ok={schedulerStatus.scheduler_active}
              value={schedulerStatus.scheduler_active ? "active" : "inactive"}
            />
          )}
        </div>
        {schedulerStatus && (
          <div className="mt-2 grid grid-cols-2 gap-2 text-xs text-slate-500 sm:grid-cols-4">
            <div>
              <span className="block text-slate-400">Interval</span>
              every {schedulerStatus.interval_hours}h
            </div>
            <div>
              <span className="block text-slate-400">Next run</span>
              {schedulerStatus.next_run_at
                ? new Date(schedulerStatus.next_run_at).toLocaleString()
                : "not scheduled"}
            </div>
            <div>
              <span className="block text-slate-400">Last run</span>
              {schedulerStatus.last_discovery_run
                ? new Date(schedulerStatus.last_discovery_run.started_at).toLocaleString()
                : "never"}
            </div>
            <div>
              <span className="block text-slate-400">Last run outcome</span>
              {schedulerStatus.last_discovery_run
                ? `${schedulerStatus.last_discovery_run.status} (${schedulerStatus.last_discovery_run.triggered_by})`
                : "—"}
            </div>
          </div>
        )}

        {schedulerStatus && schedulerStatus.sources.length > 0 && (
          <div className="mt-3 overflow-x-auto">
            <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">
              Per-source diagnostics (most recent run)
            </h3>
            <table className="w-full min-w-[640px] text-left text-xs">
              <thead>
                <tr className="text-slate-400">
                  <th className="py-1 pr-2">Source</th>
                  <th className="py-1 pr-2">Fetched</th>
                  <th className="py-1 pr-2">Matched</th>
                  <th className="py-1 pr-2">Duplicates</th>
                  <th className="py-1 pr-2">Rejected (role/level/location)</th>
                  <th className="py-1 pr-2">PK opportunities / PK-eligible remote</th>
                  <th className="py-1 pr-2">Status</th>
                  <th className="py-1">Last success</th>
                </tr>
              </thead>
              <tbody>
                {schedulerStatus.sources.map((s) => (
                  <Fragment key={s.source_name}>
                    <tr
                      className="cursor-pointer border-t border-slate-100 text-slate-600 hover:bg-slate-50"
                      onClick={() =>
                        setExpandedDiagnostics(expandedDiagnostics === s.source_name ? null : s.source_name)
                      }
                    >
                      <td className="py-1 pr-2 font-medium">
                        {expandedDiagnostics === s.source_name ? "▾ " : "▸ "}
                        {s.source_name}
                      </td>
                      <td className="py-1 pr-2">{s.jobs_fetched ?? "—"}</td>
                      <td className="py-1 pr-2">{s.jobs_matched ?? "—"}</td>
                      <td className="py-1 pr-2">{s.jobs_duplicates ?? "—"}</td>
                      <td className="py-1 pr-2">
                        {s.jobs_rejected_role ?? 0} / {s.jobs_rejected_level ?? 0} / {s.jobs_rejected_location ?? 0}
                      </td>
                      <td className="py-1 pr-2">
                        {s.pakistani_opportunities} / {s.pakistan_eligible_remote}
                      </td>
                      <td className="py-1 pr-2">
                        <StatusBadge ok={s.last_status === "succeeded"} value={s.last_status ?? "never run"} />
                        {s.last_error && <span className="ml-2 text-red-600">{s.last_error}</span>}
                      </td>
                      <td className="py-1">
                        {s.last_successful_at ? new Date(s.last_successful_at).toLocaleString() : "never"}
                      </td>
                    </tr>
                    {expandedDiagnostics === s.source_name && s.classification_breakdown && (
                      <tr className="border-t border-slate-100 bg-slate-50">
                        <td colSpan={6} className="px-2 py-2">
                          <ClassificationDetail breakdown={s.classification_breakdown} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">Discovered Jobs {jobs ? `(${jobs.total})` : ""}</h2>
        <button
          onClick={runDiscovery}
          disabled={discovering}
          className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-50"
        >
          {discovering ? "Running discovery…" : "Run Discovery"}
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-3 text-sm text-slate-600">
        <label className="flex items-center gap-1">
          Posted
          <select
            className="filter-input"
            value={freshness}
            onChange={(e) => setFreshness(e.target.value as FreshnessTier)}
          >
            <option value="recent">Recent (≤7 days)</option>
            <option value="extended">Extended (≤30 days)</option>
            <option value="all">All (every retained job)</option>
          </select>
        </label>

        <label className="flex items-center gap-1">
          Source
          <select className="filter-input" value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
            <option value="">All sources</option>
            {sources.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </label>

        <input
          className="filter-input"
          type="text"
          placeholder="Filter by location…"
          value={locationFilter}
          onChange={(e) => setLocationFilter(e.target.value)}
        />

        <label className="flex items-center gap-1">
          Remote eligibility
          <select
            className="filter-input"
            value={remoteEligibility}
            onChange={(e) => setRemoteEligibility(e.target.value as RemoteEligibility | "")}
          >
            <option value="">Any</option>
            <option value="worldwide">Worldwide remote</option>
            <option value="pakistan_eligible">Pakistan-eligible</option>
            <option value="unknown">Unknown</option>
          </select>
        </label>

        <label className="flex items-center gap-1">
          Experience required
          <select
            className="filter-input"
            value={experienceBucket}
            onChange={(e) => setExperienceBucket(e.target.value as ExperienceBucket | "")}
          >
            {EXPERIENCE_BUCKET_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>

        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={highlyRelevantOnly}
            onChange={(e) => setHighlyRelevantOnly(e.target.checked)}
          />
          Highly relevant only (score ≥ {HIGHLY_RELEVANT_MIN_SCORE})
        </label>

        <button
          onClick={() => setShowImportForm((v) => !v)}
          className="rounded border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
        >
          {showImportForm ? "Close import" : "Import job from URL"}
        </button>

        <button
          onClick={() => setShowEmailImportForm((v) => !v)}
          className="rounded border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
        >
          {showEmailImportForm ? "Close email import" : "Import from job-alert email"}
        </button>
      </div>

      {showEmailImportForm && (
        <EmailImportForm
          onPickUrl={(url) => {
            setEmailImportUrl(url);
            setShowImportForm(true);
          }}
        />
      )}

      {showImportForm && (
        <ImportJobForm
          initialUrl={emailImportUrl}
          onImported={() => {
            setShowImportForm(false);
            setEmailImportUrl(null);
            loadJobs();
            loadSummary();
          }}
        />
      )}

      {discoveryResult && (
        <div className="rounded-lg border border-slate-200 bg-white p-4 text-sm shadow-sm">
          <p className="mb-2 font-medium">
            {discoveryResult.discovery_run_id !== null
              ? `Discovery run #${discoveryResult.discovery_run_id}`
              : "Discovery run"}{" "}
            — {discoveryResult.status}
          </p>
          <ul className="space-y-1">
            {discoveryResult.sources.map((s) => (
              <li key={s.source} className="flex justify-between text-slate-600">
                <span>{s.source}</span>
                <span>
                  {s.status} — fetched {s.fetched}, matched {s.matched}, created {s.created}, updated{" "}
                  {s.updated}, duplicates {s.duplicates ?? 0}
                  {s.error ? ` (${s.error})` : ""}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {jobsError && <p className="text-red-600">Failed to load jobs: {jobsError}</p>}

      {jobs && jobs.items.length === 0 && (
        <p className="text-slate-400">
          {summary && summary.total_jobs > 0
            ? "No jobs match the current filters. Try \"Extended\" or \"All\" under Posted, or clear the other filters."
            : 'No jobs discovered yet. Click "Run Discovery" to fetch from configured sources - check the per-source diagnostics above if that still results in zero jobs.'}
        </p>
      )}

      <div className="flex flex-col gap-3">
        {jobs?.items.map((job) => (
          <JobCard key={job.id} job={job} />
        ))}
      </div>

      <style jsx global>{`
        .filter-input {
          border: 1px solid #e2e8f0;
          border-radius: 0.375rem;
          padding: 0.35rem 0.5rem;
          font-size: 0.875rem;
        }
      `}</style>
    </main>
  );
}

function ImportJobForm({
  onImported,
  initialUrl,
}: {
  onImported: () => void;
  initialUrl?: string | null;
}) {
  const [url, setUrl] = useState(initialUrl ?? "");
  const [previewing, setPreviewing] = useState(false);
  const [preview, setPreview] = useState<JobImportPreview | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const [location, setLocation] = useState("");
  const [description, setDescription] = useState("");

  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const runPreview = async (urlOverride?: string) => {
    const target = (urlOverride ?? url).trim();
    if (!target) return;
    setPreviewing(true);
    setPreviewError(null);
    setPreview(null);
    try {
      const res = await fetch(`${API_URL}/jobs/import/preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: target }),
      });
      const data: JobImportPreview = await res.json();
      setPreview(data);
      setTitle(data.title ?? "");
      setCompany(data.company ?? "");
      setLocation(data.location ?? "");
      setDescription(data.description ?? "");
    } catch (err) {
      setPreviewError(String(err));
    } finally {
      setPreviewing(false);
    }
  };

  // A URL picked from the email-import form arrives as a prop, not
  // user typing - pre-fill it and fetch its preview automatically, the
  // same experience as pasting the URL in by hand and clicking Fetch.
  useEffect(() => {
    if (initialUrl && initialUrl !== url) {
      setUrl(initialUrl);
      runPreview(initialUrl);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialUrl]);

  const confirmImport = async () => {
    if (!title.trim()) {
      setSaveError("Job title is required.");
      return;
    }
    setSaving(true);
    setSaveError(null);
    try {
      const res = await fetch(`${API_URL}/jobs/import/confirm`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: url.trim(),
          title: title.trim(),
          company: company.trim() || null,
          location: location.trim() || null,
          description: description.trim() || null,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        const detail = typeof body?.detail === "string" ? body.detail : body?.detail?.message;
        throw new Error(detail ?? `Request failed with status ${res.status}`);
      }
      onImported();
    } catch (err) {
      setSaveError(String(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h3 className="mb-2 text-sm font-semibold text-slate-700">
        Import a job from a URL (e.g. Rozee.pk, Mustakbil, LinkedIn, a company careers page) — no platform here
        has a public API, so this is a one-at-a-time, review-before-saving import, not automated scraping.
      </h3>
      <div className="flex gap-2">
        <input
          className="filter-input flex-1"
          type="text"
          placeholder="https://..."
          value={url}
          onChange={(e) => setUrl(e.target.value)}
        />
        <button
          onClick={() => runPreview()}
          disabled={previewing || !url.trim()}
          className="rounded bg-slate-900 px-3 py-1 text-xs font-medium text-white hover:bg-slate-700 disabled:opacity-50"
        >
          {previewing ? "Fetching…" : "Fetch preview"}
        </button>
      </div>
      {previewError && <p className="mt-1 text-xs text-red-600">{previewError}</p>}

      {preview && (
        <div className="mt-3">
          {!preview.fetch_succeeded && (
            <p className="mb-2 text-xs text-amber-700">
              Couldn&apos;t fetch this page automatically ({preview.blocked_reason?.replace(/_/g, " ")}) — fill in
              the fields below by hand.
            </p>
          )}
          {preview.fetch_succeeded && preview.extraction_method === null && (
            <p className="mb-2 text-xs text-amber-700">
              The page loaded, but no structured job data was found on it — fill in the fields below by hand.
            </p>
          )}
          <div className="grid grid-cols-2 gap-2">
            <input
              className="filter-input"
              placeholder="Job title (required)"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
            <input
              className="filter-input"
              placeholder="Company"
              value={company}
              onChange={(e) => setCompany(e.target.value)}
            />
            <input
              className="filter-input"
              placeholder="Location"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
            />
          </div>
          <textarea
            className="filter-input mt-2 w-full"
            rows={3}
            placeholder="Description"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <button
            onClick={confirmImport}
            disabled={saving}
            className="mt-2 rounded bg-indigo-600 px-3 py-1 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            {saving ? "Saving…" : "Save imported job"}
          </button>
          {saveError && <span className="ml-2 text-xs text-red-600">{saveError}</span>}
        </div>
      )}
    </div>
  );
}

function EmailImportForm({ onPickUrl }: { onPickUrl: (url: string) => void }) {
  const [content, setContent] = useState("");
  const [extracting, setExtracting] = useState(false);
  const [extractError, setExtractError] = useState<string | null>(null);
  const [urls, setUrls] = useState<string[] | null>(null);

  const [polling, setPolling] = useState(false);
  const [pollError, setPollError] = useState<string | null>(null);
  const [pollMessages, setPollMessages] = useState<{ subject: string; urls: string[] }[] | null>(null);
  const [pollConfigured, setPollConfigured] = useState<boolean | null>(null);

  const extractUrls = async () => {
    if (!content.trim()) return;
    setExtracting(true);
    setExtractError(null);
    setUrls(null);
    try {
      const res = await fetch(`${API_URL}/jobs/import/email/extract-urls`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content }),
      });
      const data: { urls: string[] } = await res.json();
      setUrls(data.urls);
    } catch (err) {
      setExtractError(String(err));
    } finally {
      setExtracting(false);
    }
  };

  const pollMailbox = async () => {
    setPolling(true);
    setPollError(null);
    setPollMessages(null);
    try {
      const res = await fetch(`${API_URL}/jobs/import/email/poll`, { method: "POST" });
      const data: { configured: boolean; messages: { subject: string; urls: string[] }[] } = await res.json();
      setPollConfigured(data.configured);
      setPollMessages(data.messages);
    } catch (err) {
      setPollError(String(err));
    } finally {
      setPolling(false);
    }
  };

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h3 className="mb-2 text-sm font-semibold text-slate-700">
        Import from a job-alert email (Indeed, LinkedIn, Rozee.pk and others) — paste the email&apos;s content below,
        or an exported .eml file&apos;s text, to find job links in it. Nothing is ever saved automatically; pick a
        link to preview and import it like any other URL.
      </h3>
      <textarea
        className="filter-input w-full"
        rows={4}
        placeholder="Paste the job-alert email's content here…"
        value={content}
        onChange={(e) => setContent(e.target.value)}
      />
      <div className="mt-2 flex gap-2">
        <button
          onClick={extractUrls}
          disabled={extracting || !content.trim()}
          className="rounded bg-slate-900 px-3 py-1 text-xs font-medium text-white hover:bg-slate-700 disabled:opacity-50"
        >
          {extracting ? "Scanning…" : "Find job links"}
        </button>
        <button
          onClick={pollMailbox}
          disabled={polling}
          className="rounded border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
          title="Only works if an IMAP mailbox was configured on the backend (IMAP_HOST and friends) - off by default."
        >
          {polling ? "Checking mailbox…" : "Check configured mailbox"}
        </button>
      </div>
      {extractError && <p className="mt-1 text-xs text-red-600">{extractError}</p>}
      {urls && urls.length === 0 && (
        <p className="mt-2 text-xs text-slate-500">No recognized job-posting links found in that content.</p>
      )}
      {urls && urls.length > 0 && (
        <ul className="mt-2 space-y-1">
          {urls.map((u) => (
            <li key={u} className="flex items-center justify-between gap-2 text-xs">
              <span className="truncate text-slate-600">{u}</span>
              <button
                onClick={() => onPickUrl(u)}
                className="shrink-0 rounded border border-slate-300 px-2 py-0.5 font-medium text-slate-700 hover:bg-slate-100"
              >
                Import this
              </button>
            </li>
          ))}
        </ul>
      )}

      {pollError && <p className="mt-1 text-xs text-red-600">{pollError}</p>}
      {pollConfigured === false && (
        <p className="mt-2 text-xs text-amber-700">
          No IMAP mailbox is configured on the backend (set IMAP_HOST/IMAP_USERNAME/IMAP_PASSWORD) — use the paste
          box above instead.
        </p>
      )}
      {pollConfigured === true && pollMessages && pollMessages.length === 0 && (
        <p className="mt-2 text-xs text-slate-500">No recent emails contained a recognized job-posting link.</p>
      )}
      {pollConfigured === true && pollMessages && pollMessages.length > 0 && (
        <ul className="mt-2 space-y-2">
          {pollMessages.map((m, i) => (
            <li key={i} className="text-xs">
              <p className="font-medium text-slate-700">{m.subject}</p>
              <ul className="mt-1 space-y-1">
                {m.urls.map((u) => (
                  <li key={u} className="flex items-center justify-between gap-2">
                    <span className="truncate text-slate-600">{u}</span>
                    <button
                      onClick={() => onPickUrl(u)}
                      className="shrink-0 rounded border border-slate-300 px-2 py-0.5 font-medium text-slate-700 hover:bg-slate-100"
                    >
                      Import this
                    </button>
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function StatTile({
  label,
  value,
  highlight,
}: {
  label: string;
  value: number;
  highlight?: "green" | "red" | "indigo";
}) {
  const style =
    highlight === "green"
      ? "bg-green-50 text-green-700"
      : highlight === "red"
        ? "bg-red-50 text-red-700"
        : highlight === "indigo"
          ? "bg-indigo-50 text-indigo-700"
          : "bg-white text-slate-900";
  return (
    <div className={`rounded-lg border border-slate-200 p-3 text-center shadow-sm ${style}`}>
      <div className="text-2xl font-bold">{value}</div>
      <div className="text-xs text-slate-500">{label}</div>
    </div>
  );
}

function ClassificationDetail({ breakdown }: { breakdown: ClassificationBreakdown }) {
  const seniorityEntries = Object.entries(breakdown.seniority).sort((a, b) => b[1] - a[1]);
  const locationEntries = Object.entries(breakdown.location).sort((a, b) => b[1] - a[1]);
  return (
    <div className="grid grid-cols-1 gap-4 text-xs text-slate-600 sm:grid-cols-3">
      <div>
        <div className="mb-1 font-semibold text-slate-500">Seniority classification</div>
        <div>Role-matched: {breakdown.role_matched}</div>
        <ul className="mt-1 space-y-0.5">
          {seniorityEntries.map(([bucket, count]) => (
            <li key={bucket}>
              {bucket}: {count}
            </li>
          ))}
        </ul>
      </div>
      <div>
        <div className="mb-1 font-semibold text-slate-500">Location classification</div>
        <ul className="space-y-0.5">
          {locationEntries.map(([category, count]) => (
            <li key={category}>
              {category.replace(/_/g, " ")}: {count}
            </li>
          ))}
        </ul>
      </div>
      <div>
        <div className="mb-1 font-semibold text-slate-500">Sample rejected listings</div>
        {breakdown.sample_rejected.length === 0 ? (
          <p className="text-slate-400">None - every fetched posting was saved.</p>
        ) : (
          <ul className="space-y-1">
            {breakdown.sample_rejected.map((sample, i) => (
              <li key={i}>
                <span className="font-medium">{sample.title}</span>
                {sample.location ? ` · ${sample.location}` : ""} — {sample.reason.replace(/_/g, " ")}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function JobCard({ job: initialJob }: { job: Job }) {
  const [job, setJob] = useState(initialJob);
  const [evaluating, setEvaluating] = useState(false);
  const [evalError, setEvalError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => setJob(initialJob), [initialJob]);

  const saveJob = async () => {
    setSaving(true);
    setSaveError(null);
    try {
      const res = await fetch(`${API_URL}/applications`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_id: job.id }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail ?? `Request failed with status ${res.status}`);
      }
      setJob({ ...job, application_status: "interested" });
    } catch (err) {
      setSaveError(String(err));
    } finally {
      setSaving(false);
    }
  };

  const evaluate = async () => {
    setEvaluating(true);
    setEvalError(null);
    try {
      const res = await fetch(`${API_URL}/jobs/${job.id}/evaluate`, { method: "POST" });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.detail ?? `Request failed with status ${res.status}`);
      }
      const data: Job = await res.json();
      setJob(data);
    } catch (err) {
      setEvalError(String(err));
    } finally {
      setEvaluating(false);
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
        </div>
        <div className="flex flex-col items-end gap-1">
          <span className="whitespace-nowrap rounded bg-slate-100 px-2 py-1 text-xs text-slate-600">
            {job.source_name}
          </span>
          {job.is_manual_import && (
            <span className="whitespace-nowrap rounded bg-sky-100 px-2 py-1 text-xs font-medium text-sky-700">
              Manually imported
            </span>
          )}
          <EligibilityBadge eligibility={job.remote_eligibility} />
          {job.possible_duplicate && (
            <span className="whitespace-nowrap rounded bg-amber-100 px-2 py-1 text-xs text-amber-700">
              Possible duplicate
            </span>
          )}
        </div>
      </div>
      <div className="mt-2 flex items-center justify-between text-xs text-slate-400">
        <span>
          Posted: {job.posted_at ? new Date(job.posted_at).toLocaleDateString() : "date unknown"}
          {job.posting_age_days !== null
            ? ` (${job.posting_age_days === 0 ? "today" : `${job.posting_age_days}d ago`})`
            : ""}
        </span>
        <span>Priority: {Math.round(job.priority_score * 100)}%</span>
      </div>

      {job.requirements && <RequirementsSummary requirements={job.requirements} />}

      <div className="mt-2">
        {job.application_status ? (
          <span className="rounded bg-indigo-100 px-2 py-1 text-xs font-medium text-indigo-700">
            Saved — {job.application_status.replace("_", " ")}
          </span>
        ) : (
          <button
            onClick={saveJob}
            disabled={saving}
            className="rounded border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
          >
            {saving ? "Saving…" : "Save job"}
          </button>
        )}
        {saveError && <span className="ml-2 text-xs text-red-600">{saveError}</span>}
      </div>

      {job.match && (
        <div className="mt-3 rounded border border-slate-100 bg-slate-50 p-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Rule-based match
            </span>
            <MatchScoreBadge score={job.match.overall_score} />
          </div>
          {job.match.matching_skills.length > 0 && (
            <p className="mt-1 text-xs text-slate-600">
              <span className="font-medium text-green-700">Matching skills:</span>{" "}
              {job.match.matching_skills.join(", ")}
            </p>
          )}
          {job.match.missing_skills.length > 0 && (
            <p className="mt-1 text-xs text-slate-600">
              <span className="font-medium text-red-700">Missing skills:</span>{" "}
              {job.match.missing_skills.join(", ")}
            </p>
          )}
          <p className="mt-1 text-xs text-slate-400">{job.match.explanation}</p>
        </div>
      )}

      <div className="mt-3">
        {job.ai_evaluation?.status === "succeeded" ? (
          <AIEvaluationCard evaluation={job.ai_evaluation} />
        ) : (
          <div className="flex items-center gap-2">
            <button
              onClick={evaluate}
              disabled={evaluating}
              className="rounded border border-purple-300 bg-purple-50 px-3 py-1 text-xs font-medium text-purple-700 hover:bg-purple-100 disabled:opacity-50"
            >
              {evaluating ? "Evaluating with AI…" : "Evaluate with AI (Groq)"}
            </button>
            {job.ai_evaluation?.status === "failed" && (
              <span className="text-xs text-red-600">
                AI evaluation unavailable: {job.ai_evaluation.error_message}
              </span>
            )}
          </div>
        )}
        {evalError && <p className="mt-1 text-xs text-red-600">{evalError}</p>}
      </div>
    </div>
  );
}

const EXPERIENCE_BUCKET_LABELS: Record<string, string> = {
  no_experience: "No experience required",
  "0-1": "0-1 years required",
  "1-2": "1-2 years required",
  "2-3": "2-3 years required",
  "3+": "3+ years required",
  unknown: "Experience not stated",
};

function RequirementsSummary({ requirements }: { requirements: NonNullable<Job["requirements"]> }) {
  const facts: string[] = [];
  if (requirements.years_experience_min === 0 && requirements.years_experience_max === 0) {
    facts.push("No experience required");
  } else if (requirements.years_experience_min !== null) {
    facts.push(
      requirements.years_experience_max !== null && requirements.years_experience_max !== requirements.years_experience_min
        ? `${requirements.years_experience_min}-${requirements.years_experience_max} years experience`
        : `${requirements.years_experience_min}+ years experience`
    );
  } else {
    facts.push(EXPERIENCE_BUCKET_LABELS[requirements.years_experience_bucket] ?? "Experience not stated");
  }
  if (requirements.years_experience_text) facts.push(`"${requirements.years_experience_text}"`);
  if (requirements.education_requirement) facts.push(requirements.education_requirement);
  if (requirements.employment_type) facts.push(requirements.employment_type.replace("_", " "));
  if (requirements.salary_min !== null) {
    facts.push(
      `${requirements.salary_currency ?? ""} ${requirements.salary_min.toLocaleString()}–${requirements.salary_max?.toLocaleString()}`
    );
  }
  if (requirements.sponsorship_note) facts.push(requirements.sponsorship_note);
  if (requirements.application_deadline_text) facts.push(`Deadline: ${requirements.application_deadline_text}`);

  if (facts.length === 0 && requirements.quality_warnings.length === 0) return null;

  return (
    <div className="mt-2">
      {facts.length > 0 && (
        <p className="text-xs text-slate-500">{facts.join(" · ")}</p>
      )}
      {requirements.quality_warnings.map((warning, i) => (
        <p key={i} className="mt-1 text-xs font-medium text-amber-700">
          ⚠ {warning}
        </p>
      ))}
    </div>
  );
}

function MatchScoreBadge({ score }: { score: number }) {
  const style =
    score >= 70
      ? "bg-green-100 text-green-700"
      : score >= 40
        ? "bg-amber-100 text-amber-700"
        : "bg-red-100 text-red-700";
  return <span className={`rounded px-2 py-1 text-xs font-semibold ${style}`}>{Math.round(score)} / 100</span>;
}

const RECOMMENDATION_STYLES: Record<ApplicationRecommendation, string> = {
  apply: "bg-green-100 text-green-700",
  maybe: "bg-amber-100 text-amber-700",
  skip: "bg-red-100 text-red-700",
};

function AIEvaluationCard({ evaluation }: { evaluation: JobAIEvaluation }) {
  return (
    <div className="rounded border border-purple-100 bg-purple-50 p-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wide text-purple-700">
          AI evaluation ({evaluation.model_used})
        </span>
        {evaluation.application_recommendation && (
          <span
            className={`rounded px-2 py-1 text-xs font-semibold ${
              RECOMMENDATION_STYLES[evaluation.application_recommendation]
            }`}
          >
            {evaluation.application_recommendation}
          </span>
        )}
      </div>
      {evaluation.overall_assessment && (
        <p className="mt-1 text-xs text-slate-700">{evaluation.overall_assessment}</p>
      )}
      {evaluation.matching_skills.length > 0 && (
        <p className="mt-1 text-xs text-slate-600">
          <span className="font-medium text-green-700">Matching skills:</span>{" "}
          {evaluation.matching_skills.join(", ")}
        </p>
      )}
      {evaluation.missing_skills.length > 0 && (
        <p className="mt-1 text-xs text-slate-600">
          <span className="font-medium text-red-700">Missing skills:</span> {evaluation.missing_skills.join(", ")}
        </p>
      )}
      {evaluation.explanation && <p className="mt-1 text-xs text-slate-400">{evaluation.explanation}</p>}
    </div>
  );
}

const ELIGIBILITY_LABELS: Record<RemoteEligibility, string> = {
  worldwide: "Worldwide remote",
  pakistan_eligible: "Pakistan eligible",
  region_restricted: "Region restricted",
  unknown: "Unknown — review",
};

const ELIGIBILITY_STYLES: Record<RemoteEligibility, string> = {
  worldwide: "bg-blue-100 text-blue-700",
  pakistan_eligible: "bg-green-100 text-green-700",
  region_restricted: "bg-red-100 text-red-700",
  unknown: "bg-amber-100 text-amber-700",
};

function EligibilityBadge({ eligibility }: { eligibility: RemoteEligibility }) {
  return (
    <span className={`whitespace-nowrap rounded px-2 py-1 text-xs font-medium ${ELIGIBILITY_STYLES[eligibility]}`}>
      {ELIGIBILITY_LABELS[eligibility]}
    </span>
  );
}

function StatusBadge({ ok, value }: { ok: boolean; value: string }) {
  return (
    <span
      className={`rounded px-2 py-1 text-xs font-medium ${
        ok ? "bg-green-100 text-green-700" : "bg-red-100 text-red-700"
      }`}
    >
      {value}
    </span>
  );
}
