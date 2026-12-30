"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { API_URL, AnalyticsOverview } from "../lib/types";

function formatPercent(value: number | null): string {
  return value === null ? "—" : `${Math.round(value * 100)}%`;
}

export default function AnalyticsPage() {
  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const load = useCallback(() => {
    const params = new URLSearchParams();
    if (dateFrom) params.set("date_from", dateFrom);
    if (dateTo) params.set("date_to", dateTo);
    fetch(`${API_URL}/analytics/overview?${params.toString()}`)
      .then((res) => res.json())
      .then((body: AnalyticsOverview) => setData(body))
      .catch((err) => setError(String(err)));
  }, [dateFrom, dateTo]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <main className="mx-auto flex min-h-screen max-w-4xl flex-col gap-6 p-8">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-3xl font-bold">Analytics</h1>
          <p className="text-slate-500">Live figures from the database only — an empty board means nothing has been discovered yet, not a bug.</p>
        </div>
        <div className="flex items-center gap-4">
          <Link href="/applications" className="text-sm text-slate-600 hover:underline">
            ← Application tracker
          </Link>
          <Link href="/" className="text-sm text-slate-600 hover:underline">
            Jobs
          </Link>
        </div>
      </div>

      {error && <p className="text-red-600">{error}</p>}

      <div className="flex flex-wrap items-center gap-3">
        <label className="text-sm text-slate-600">
          From{" "}
          <input type="date" className="input" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
        </label>
        <label className="text-sm text-slate-600">
          To <input type="date" className="input" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
        </label>
        {(dateFrom || dateTo) && (
          <button
            onClick={() => {
              setDateFrom("");
              setDateTo("");
            }}
            className="text-sm text-slate-500 hover:underline"
          >
            Clear
          </button>
        )}
      </div>

      {data && (
        <>
          <section>
            <h2 className="mb-2 text-lg font-semibold">Discovery</h2>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <StatTile label="Jobs discovered" value={data.total_jobs_discovered} />
              <StatTile label="Saved" value={data.applications.total_saved} />
              <StatTile label="Interviews" value={data.applications.active_interviews} />
              <StatTile label="Offers" value={data.applications.offers} highlight="green" />
            </div>
          </section>

          <BarSection title="Jobs by source" items={data.jobs_by_source.map((s) => ({ label: s.source, value: s.count }))} />
          <BarSection
            title="Jobs by remote eligibility"
            items={data.jobs_by_remote_eligibility.map((s) => ({ label: s.eligibility, value: s.count }))}
          />
          <BarSection title="Jobs by score range" items={data.jobs_by_score_bucket.map((s) => ({ label: s.bucket, value: s.count }))} />
          <BarSection
            title="Jobs discovered over time"
            items={data.jobs_discovered_over_time.map((s) => ({ label: s.date, value: s.count }))}
          />

          <section>
            <h2 className="mb-2 text-lg font-semibold">Application conversion</h2>
            <p className="mb-2 text-xs text-slate-400">
              Best-effort funnel ratios from current application statuses only — not a judgment on match quality.
            </p>
            <div className="grid grid-cols-3 gap-3">
              <StatTile label="Saved → Applied" value={formatPercent(data.conversion_rates.saved_to_applied)} />
              <StatTile label="Applied → Interview" value={formatPercent(data.conversion_rates.applied_to_interview)} />
              <StatTile label="Interview → Offer" value={formatPercent(data.conversion_rates.interview_to_offer)} />
            </div>
          </section>
        </>
      )}

      <style jsx global>{`
        .input {
          border: 1px solid #e2e8f0;
          border-radius: 0.375rem;
          padding: 0.4rem;
          font-size: 0.875rem;
        }
      `}</style>
    </main>
  );
}

function StatTile({ label, value, highlight }: { label: string; value: number | string; highlight?: "green" }) {
  const style = highlight === "green" ? "bg-green-50 text-green-700" : "bg-white text-slate-900";
  return (
    <div className={`rounded-lg border border-slate-200 p-3 text-center shadow-sm ${style}`}>
      <div className="text-2xl font-bold">{value}</div>
      <div className="text-xs text-slate-500">{label}</div>
    </div>
  );
}

function BarSection({ title, items }: { title: string; items: { label: string; value: number }[] }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  if (items.length === 0 || items.every((i) => i.value === 0)) {
    return (
      <section>
        <h2 className="mb-2 text-lg font-semibold">{title}</h2>
        <p className="text-sm text-slate-400">No data yet.</p>
      </section>
    );
  }
  return (
    <section>
      <h2 className="mb-2 text-lg font-semibold">{title}</h2>
      <div className="flex flex-col gap-1.5">
        {items.map((item) => (
          <div key={item.label} className="flex items-center gap-2 text-sm">
            <span className="w-32 shrink-0 truncate text-slate-600">{item.label}</span>
            <div className="h-4 flex-1 rounded bg-slate-100">
              <div
                className="h-4 rounded bg-indigo-400"
                style={{ width: `${(item.value / max) * 100}%` }}
              />
            </div>
            <span className="w-8 shrink-0 text-right text-slate-500">{item.value}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
