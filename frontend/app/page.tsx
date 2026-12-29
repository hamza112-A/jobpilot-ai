"use client";

import { useEffect, useState } from "react";

type HealthResponse = {
  status: string;
  database: string;
  detail?: string;
};

export default function Home() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

    fetch(`${apiUrl}/health`)
      .then((res) => res.json())
      .then((data: HealthResponse) => setHealth(data))
      .catch((err) => setError(String(err)));
  }, []);

  const isOk = health?.status === "ok";

  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-6 p-8">
      <h1 className="text-3xl font-bold">JobPilot AI</h1>
      <p className="text-slate-500">Phase 0 — infrastructure health check</p>

      <div className="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="mb-3 text-lg font-semibold">Backend Health</h2>

        {error && (
          <p className="text-red-600">Failed to reach backend: {error}</p>
        )}

        {!error && !health && <p className="text-slate-400">Checking…</p>}

        {health && (
          <div className="space-y-2">
            <StatusRow label="API" ok={isOk} value={health.status} />
            <StatusRow
              label="Database"
              ok={health.database === "connected"}
              value={health.database}
            />
            {health.detail && (
              <p className="text-sm text-red-500">{health.detail}</p>
            )}
          </div>
        )}
      </div>
    </main>
  );
}

function StatusRow({
  label,
  ok,
  value,
}: {
  label: string;
  ok: boolean;
  value: string;
}) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-slate-600">{label}</span>
      <span
        className={`rounded px-2 py-1 text-sm font-medium ${
          ok ? "bg-green-100 text-green-700" : "bg-red-100 text-red-700"
        }`}
      >
        {value}
      </span>
    </div>
  );
}
