import { useEffect, useState } from "react";

interface HealthResponse {
  status: string;
  database_journal_mode: string;
  scenario_count: number;
  llm_mode: string;
  gemini_configured: boolean;
  registered_components_target: number;
}

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/v1/health")
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<HealthResponse>;
      })
      .then(setHealth)
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Backend unreachable");
      });
  }, []);

  return (
    <main className="min-h-screen bg-slate-950 text-slate-100 p-6">
      <div className="max-w-4xl mx-auto space-y-4">
        <h1 className="text-2xl font-bold tracking-tight">
          Flood Emergency &amp; Supply Chain Logistics Swarm
        </h1>
        <p className="text-sm text-slate-400">
          Milestone 1 Foundation Shell — 18 Specialist Agents + 1 Central Orchestrator
        </p>
        <section
          aria-live="polite"
          className="rounded-lg border border-slate-800 bg-slate-900 p-4"
        >
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300 mb-2">
            Backend Health Status
          </h2>
          {health ? (
            <pre className="text-xs text-emerald-300 overflow-x-auto">
              {JSON.stringify(health, null, 2)}
            </pre>
          ) : (
            <p className="text-xs text-amber-300">
              {error ? `Offline / waiting for backend: ${error}` : "Checking backend..."}
            </p>
          )}
        </section>
      </div>
    </main>
  );
}
