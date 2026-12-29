"use client";

import { useCallback, useEffect, useState } from "react";

type HealthResponse = {
  status: string;
  database: string;
  detail?: string;
};

type RemoteEligibility = "worldwide" | "pakistan_eligible" | "region_restricted" | "unknown";

type Job = {
  id: number;
  source_name: string;
  title: string;
  company: string | null;
  location: string | null;
  url: string | null;
  posted_at: string | null;
  discovered_at: string;
  remote_eligibility: RemoteEligibility;
  priority_score: number;
};

type PaginatedJobs = {
  items: Job[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
};

type DiscoveryResult = {
  discovery_run_id: number;
  status: string;
  sources: {
    source: string;
    status: string;
    fetched: number;
    matched: number;
    created: number;
    updated: number;
    error?: string;
  }[];
};

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export default function Home() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [jobs, setJobs] = useState<PaginatedJobs | null>(null);
  const [jobsError, setJobsError] = useState<string | null>(null);

  const [discovering, setDiscovering] = useState(false);
  const [discoveryResult, setDiscoveryResult] = useState<DiscoveryResult | null>(null);

  const loadHealth = useCallback(() => {
    fetch(`${API_URL}/health`)
      .then((res) => res.json())
      .then((data: HealthResponse) => setHealth(data))
      .catch((err) => setHealthError(String(err)));
  }, []);

  const loadJobs = useCallback(() => {
    fetch(`${API_URL}/jobs?page=1&page_size=20`)
      .then((res) => res.json())
      .then((data: PaginatedJobs) => setJobs(data))
      .catch((err) => setJobsError(String(err)));
  }, []);

  useEffect(() => {
    loadHealth();
    loadJobs();
  }, [loadHealth, loadJobs]);

  const runDiscovery = async () => {
    setDiscovering(true);
    setDiscoveryResult(null);
    try {
      const res = await fetch(`${API_URL}/discovery/run`, { method: "POST" });
      const data: DiscoveryResult = await res.json();
      setDiscoveryResult(data);
      loadJobs();
    } catch (err) {
      setJobsError(String(err));
    } finally {
      setDiscovering(false);
    }
  };

  const isOk = health?.status === "ok";

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-6 p-8">
      <div>
        <h1 className="text-3xl font-bold">JobPilot AI</h1>
        <p className="text-slate-500">Phase 2.5 — job discovery with location-aware ranking</p>
      </div>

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

      {discoveryResult && (
        <div className="rounded-lg border border-slate-200 bg-white p-4 text-sm shadow-sm">
          <p className="mb-2 font-medium">
            Discovery run #{discoveryResult.discovery_run_id} — {discoveryResult.status}
          </p>
          <ul className="space-y-1">
            {discoveryResult.sources.map((s) => (
              <li key={s.source} className="flex justify-between text-slate-600">
                <span>{s.source}</span>
                <span>
                  {s.status} — fetched {s.fetched}, matched {s.matched}, created {s.created}, updated{" "}
                  {s.updated}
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
          No jobs yet. Click &quot;Run Discovery&quot; to fetch from configured sources.
        </p>
      )}

      <div className="flex flex-col gap-3">
        {jobs?.items.map((job) => (
          <JobCard key={job.id} job={job} />
        ))}
      </div>
    </main>
  );
}

function JobCard({ job }: { job: Job }) {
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
          <EligibilityBadge eligibility={job.remote_eligibility} />
        </div>
      </div>
      <div className="mt-2 flex items-center justify-between text-xs text-slate-400">
        <span>Posted: {job.posted_at ? new Date(job.posted_at).toLocaleDateString() : "unknown"}</span>
        <span>Priority: {Math.round(job.priority_score * 100)}%</span>
      </div>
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
