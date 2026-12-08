import { useCallback, useEffect, useState } from "react";
import {
  decideApproval,
  fetchSnapshot,
  ingestSos,
  injectChaos,
  resetScenario,
  stepTick,
} from "./api/client";
import { AccessibleBadge } from "./components/AccessibleBadge";
import { ApprovalQueue } from "./features/approvals/ApprovalQueue";
import { DispatchInventoryPanel } from "./features/logistics/DispatchInventoryPanel";
import { FloodLeafletMap } from "./features/map/FloodLeafletMap";
import { AgentMatrixView } from "./features/observability/AgentMatrixView";
import type { SnapshotResponse } from "./types/domain";

type RightTab = "approvals" | "logistics" | "swarm";

export default function App() {
  const [snapshot, setSnapshot] = useState<SnapshotResponse | null>(null);
  const [activeTab, setActiveTab] = useState<RightTab>("approvals");
  const [autoPoll, setAutoPoll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSnapshot = useCallback(async () => {
    try {
      const data = await fetchSnapshot();
      setSnapshot(data);
      setError(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to reach backend");
    }
  }, []);

  useEffect(() => {
    void loadSnapshot();
  }, [loadSnapshot]);

  useEffect(() => {
    if (!autoPoll) return;
    const timer = window.setInterval(async () => {
      try {
        await stepTick(1);
        await loadSnapshot();
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Auto-tick error");
        setAutoPoll(false);
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [autoPoll, loadSnapshot]);

  async function runAction(fn: () => Promise<unknown>) {
    setBusy(true);
    try {
      await fn();
      await loadSnapshot();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      <a
        href="#command-panel"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[2000] focus:rounded focus:bg-sky-600 focus:px-3 focus:py-2 focus:text-xs focus:font-semibold focus:text-white focus:outline-none focus:ring-2 focus:ring-amber-300"
      >
        Skip to Command Panel
      </a>
      <header className="border-b border-slate-800 bg-slate-900/90 px-4 py-3">
        <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-bold tracking-tight text-white">
              RESQ-SWARM · Flood Emergency &amp; Supply Chain Command
            </h1>
            <p className="text-xs text-slate-400">
              {snapshot
                ? `${snapshot.scenario.name} (${snapshot.scenario.region_name}) · Tick ${snapshot.scenario.tick_count} · Mode: ${snapshot.scenario.llm_mode.toUpperCase()}`
                : "Connecting to FastAPI backend..."}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => runAction(() => stepTick(1))}
              className="rounded bg-sky-600 hover:bg-sky-500 disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-white focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
            >
              Step Tick (+1)
            </button>
            <button
              type="button"
              onClick={() => setAutoPoll((v) => !v)}
              className={`rounded border px-3 py-1.5 text-xs font-semibold focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300 ${
                autoPoll
                  ? "border-emerald-500 bg-emerald-950 text-emerald-200"
                  : "border-slate-700 bg-slate-800 text-slate-200"
              }`}
            >
              {autoPoll ? "Pause Auto-Run" : "Auto-Run (2s)"}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => runAction(() => injectChaos("FLASH_FLOOD_SURGE", "SHELTER-SAIDAPET"))}
              className="rounded border border-amber-700 bg-amber-950/70 hover:bg-amber-900 px-2.5 py-1.5 text-xs font-semibold text-amber-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
            >
              Inject Flood Surge
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => runAction(() => injectChaos("CLOSE_ROAD", "E10"))}
              className="rounded border border-red-700 bg-red-950/70 hover:bg-red-900 px-2.5 py-1.5 text-xs font-semibold text-red-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
            >
              Close Velachery Rd
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setAutoPoll(false);
                void runAction(() => resetScenario("off"));
              }}
              className="rounded border border-slate-700 bg-slate-800 hover:bg-slate-700 px-2.5 py-1.5 text-xs font-semibold text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
            >
              Reset
            </button>
          </div>
        </div>
      </header>

      {error && (
        <div role="alert" className="bg-red-950 border-b border-red-800 px-4 py-2 text-xs text-red-200">
          {error}
        </div>
      )}

      {snapshot && (
        <main className="max-w-7xl w-full mx-auto p-4 space-y-4 flex-1">
          {/* KPI Strip */}
          <section aria-label="Operational KPIs" className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2">
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Open Incidents</div>
              <div className="text-lg font-bold">{snapshot.kpis.open_incidents}</div>
            </div>
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Pending Approvals</div>
              <div className="text-lg font-bold text-amber-300">{snapshot.kpis.pending_approvals}</div>
            </div>
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Delivered</div>
              <div className="text-lg font-bold text-emerald-300">{snapshot.kpis.delivered_dispatches}</div>
            </div>
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Closed Roads</div>
              <div className="text-lg font-bold text-red-300">{snapshot.kpis.closed_roads}</div>
            </div>
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Agent Runs</div>
              <div className="text-lg font-bold text-sky-300">{snapshot.kpis.total_agent_runs}</div>
            </div>
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Avg Duration</div>
              <div className="text-lg font-bold">{snapshot.kpis.avg_agent_duration_ms.toFixed(1)} ms</div>
            </div>
          </section>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
            {/* Tactical Map */}
            <div className="lg:col-span-7 space-y-3">
              <FloodLeafletMap
                nodes={snapshot.nodes}
                edges={snapshot.edges}
                vehicles={snapshot.vehicles}
                dispatches={snapshot.dispatches}
              />
            </div>

            {/* Command Sidebar */}
            <aside
              id="command-panel"
              tabIndex={-1}
              aria-label="Command Panel"
              className="lg:col-span-5 rounded-lg border border-slate-800 bg-slate-900/70 p-3 space-y-3 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              <div role="tablist" aria-label="Command Views" className="flex gap-1 border-b border-slate-800 pb-2">
                <button
                  role="tab"
                  aria-selected={activeTab === "approvals"}
                  onClick={() => setActiveTab("approvals")}
                  className={`rounded px-2.5 py-1 text-xs font-semibold flex items-center gap-1.5 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300 ${
                    activeTab === "approvals"
                      ? "bg-sky-600 text-white"
                      : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                  }`}
                >
                  Approvals
                  {snapshot.kpis.pending_approvals > 0 && (
                    <AccessibleBadge label={String(snapshot.kpis.pending_approvals)} tone="warn" />
                  )}
                </button>
                <button
                  role="tab"
                  aria-selected={activeTab === "logistics"}
                  onClick={() => setActiveTab("logistics")}
                  className={`rounded px-2.5 py-1 text-xs font-semibold focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300 ${
                    activeTab === "logistics"
                      ? "bg-sky-600 text-white"
                      : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                  }`}
                >
                  SOS &amp; Logistics
                </button>
                <button
                  role="tab"
                  aria-selected={activeTab === "swarm"}
                  onClick={() => setActiveTab("swarm")}
                  className={`rounded px-2.5 py-1 text-xs font-semibold focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300 ${
                    activeTab === "swarm"
                      ? "bg-sky-600 text-white"
                      : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                  }`}
                >
                  Swarm ({snapshot.agents.length})
                </button>
              </div>

              {activeTab === "approvals" && (
                <ApprovalQueue
                  approvals={snapshot.approvals}
                  busy={busy}
                  onDecide={(id, dec, note) => runAction(() => decideApproval(id, dec, note))}
                />
              )}
              {activeTab === "logistics" && (
                <DispatchInventoryPanel
                  nodes={snapshot.nodes}
                  incidents={snapshot.incidents}
                  dispatches={snapshot.dispatches}
                  inventory={snapshot.inventory}
                  busy={busy}
                  onIngestSos={(txt, nid) => runAction(() => ingestSos(txt, nid))}
                />
              )}
              {activeTab === "swarm" && (
                <AgentMatrixView
                  agents={snapshot.agents}
                  executions={snapshot.agent_executions}
                />
              )}
            </aside>
          </div>
        </main>
      )}
    </div>
  );
}
