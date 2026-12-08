import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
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
const TAB_ORDER: RightTab[] = ["approvals", "logistics", "swarm"];

export default function App() {
  const [snapshot, setSnapshot] = useState<SnapshotResponse | null>(null);
  const [activeTab, setActiveTab] = useState<RightTab>("approvals");
  const [autoPoll, setAutoPoll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);
  const tabRefs = useRef<Record<RightTab, HTMLButtonElement | null>>({
    approvals: null,
    logistics: null,
    swarm: null,
  });

  function handleTabKeyDown(e: KeyboardEvent<HTMLButtonElement>, current: RightTab) {
    const idx = TAB_ORDER.indexOf(current);
    let nextIdx: number | null = null;
    if (e.key === "ArrowRight") nextIdx = (idx + 1) % TAB_ORDER.length;
    else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + TAB_ORDER.length) % TAB_ORDER.length;
    else if (e.key === "Home") nextIdx = 0;
    else if (e.key === "End") nextIdx = TAB_ORDER.length - 1;

    if (nextIdx !== null) {
      e.preventDefault();
      const nextTab = TAB_ORDER[nextIdx];
      setActiveTab(nextTab);
      tabRefs.current[nextTab]?.focus();
    }
  }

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

  async function runAction(fn: () => Promise<unknown>, successText: string) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await loadSnapshot();
      setStatusNotice(successText);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Action failed");
      setStatusNotice(null);
    } finally {
      setBusy(false);
    }
  }

  const allocatedUnits = snapshot
    ? snapshot.allocations
        .filter((a) => a.status === "RESERVED" || a.status === "IN_TRANSIT")
        .reduce((sum, a) => sum + a.quantity, 0)
    : 0;

  const activeDispatchesCount = snapshot
    ? snapshot.dispatches.filter(
        (d) =>
          d.status === "AWAITING_APPROVAL" ||
          d.status === "EN_ROUTE" ||
          d.status === "REROUTED"
      ).length
    : 0;

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      <a
        href="#command-panel"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[2000] focus:rounded focus:bg-sky-600 focus:px-3 focus:py-2 focus:text-xs focus:font-semibold focus:text-white focus:outline-none focus:ring-2 focus:ring-amber-300"
      >
        Skip to Command Panel
      </a>

      <header className="border-b border-slate-800 bg-slate-900/95 px-4 py-3">
        <div className="max-w-[1600px] mx-auto flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center rounded bg-sky-950 border border-sky-700 px-2 py-0.5 text-[11px] font-mono font-bold tracking-wider text-sky-300">
                RESQ SWARM
              </span>
              <h1 className="text-base sm:text-lg font-bold tracking-tight text-white">
                Flood Emergency &amp; Supply Chain Command Centre
              </h1>
              {snapshot && (
                <AccessibleBadge
                  label={snapshot.scenario.status}
                  tone={snapshot.scenario.status === "RUNNING" ? "ok" : "info"}
                />
              )}
            </div>
            <p className="text-xs text-slate-400">
              {snapshot
                ? `${snapshot.scenario.name} · ${snapshot.scenario.region_name} · Tick ${snapshot.scenario.tick_count} · Rainfall ${snapshot.scenario.rainfall_mm_hr} mm/hr · AI Mode: ${
                    snapshot.scenario.llm_mode === "gemini" ? "GEMINI" : "OFFLINE DETERMINISTIC"
                  }`
                : "Connecting to RESQ SWARM backend..."}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void runAction(() => stepTick(1), "Advanced simulation by 1 tick.")}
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
                  : "border-slate-700 bg-slate-800 text-slate-200 hover:bg-slate-700"
              }`}
            >
              {autoPoll ? "Pause Auto-Run" : "Auto-Run (2s)"}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void runAction(
                  () => injectChaos("FLASH_FLOOD_SURGE", "SHELTER-SAIDAPET"),
                  "Injected flash flood surge at Saidapet Shelter."
                )
              }
              className="rounded border border-amber-700 bg-amber-950/70 hover:bg-amber-900 disabled:opacity-50 px-2.5 py-1.5 text-xs font-semibold text-amber-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
            >
              Inject Flood Surge
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void runAction(
                  () => injectChaos("CLOSE_ROAD", "E10"),
                  "Closed Velachery Main Road (E10); rerouting evaluated."
                )
              }
              className="rounded border border-red-700 bg-red-950/70 hover:bg-red-900 disabled:opacity-50 px-2.5 py-1.5 text-xs font-semibold text-red-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
            >
              Close Velachery Rd
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setAutoPoll(false);
                void runAction(() => resetScenario("off"), "Reset scenario to seeded baseline.");
              }}
              className="rounded border border-slate-700 bg-slate-800 hover:bg-slate-700 disabled:opacity-50 px-2.5 py-1.5 text-xs font-semibold text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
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

      {statusNotice && !error && (
        <div
          aria-live="polite"
          className="bg-slate-900 border-b border-slate-800 px-4 py-1.5 text-xs text-emerald-300"
        >
          <div className="max-w-[1600px] mx-auto flex items-center justify-between gap-2">
            <span>{statusNotice}</span>
            <button
              type="button"
              onClick={() => setStatusNotice(null)}
              className="text-[11px] text-slate-400 hover:text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300 rounded px-1"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {snapshot && (
        <main className="max-w-[1600px] w-full mx-auto p-3 sm:p-4 space-y-4 flex-1">
          {/* Operational KPI Strip — 100% Backend-Backed */}
          <section
            aria-label="Operational KPIs"
            className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-8 gap-2"
          >
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Active Incidents</div>
              <div className="text-lg font-bold text-white">{snapshot.kpis.open_incidents}</div>
              <div className="text-[10px] text-slate-500">{snapshot.kpis.resolved_incidents} resolved</div>
            </div>
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Units Allocated</div>
              <div className="text-lg font-bold text-sky-300">{allocatedUnits}</div>
              <div className="text-[10px] text-slate-500">reserved / transit</div>
            </div>
            <div
              className={`rounded border p-2.5 ${
                snapshot.kpis.pending_approvals > 0
                  ? "border-amber-700/80 bg-amber-950/30"
                  : "border-slate-800 bg-slate-900"
              }`}
            >
              <div className="text-[11px] text-slate-400">Pending Approvals</div>
              <div className="text-lg font-bold text-amber-300">{snapshot.kpis.pending_approvals}</div>
              <div className="text-[10px] text-slate-500">HITL gated</div>
            </div>
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Active Dispatches</div>
              <div className="text-lg font-bold text-slate-100">{activeDispatchesCount}</div>
              <div className="text-[10px] text-slate-500">staged / en-route</div>
            </div>
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Delivered</div>
              <div className="text-lg font-bold text-emerald-300">{snapshot.kpis.delivered_dispatches}</div>
              <div className="text-[10px] text-slate-500">missions complete</div>
            </div>
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Rerouted</div>
              <div className="text-lg font-bold text-fuchsia-300">{snapshot.kpis.rerouted_dispatches}</div>
              <div className="text-[10px] text-slate-500">unique dispatches</div>
            </div>
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Closed Roads</div>
              <div className="text-lg font-bold text-red-300">{snapshot.kpis.closed_roads}</div>
              <div className="text-[10px] text-slate-500">directed segments</div>
            </div>
            <div className="rounded border border-slate-800 bg-slate-900 p-2.5">
              <div className="text-[11px] text-slate-400">Agent Runs</div>
              <div className="text-lg font-bold text-sky-300">{snapshot.kpis.total_agent_runs}</div>
              <div className="text-[10px] text-slate-500">
                avg {snapshot.kpis.avg_agent_duration_ms.toFixed(1)} ms
              </div>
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
              className="lg:col-span-5 rounded-lg border border-slate-800 bg-slate-900/75 p-3 space-y-3 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 shadow-sm"
            >
              <div role="tablist" aria-label="Command Views" className="flex flex-wrap gap-1 border-b border-slate-800 pb-2">
                <button
                  ref={(el) => { tabRefs.current.approvals = el; }}
                  id="tab-approvals"
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "approvals"}
                  aria-controls="panel-approvals"
                  tabIndex={activeTab === "approvals" ? 0 : -1}
                  onKeyDown={(e) => handleTabKeyDown(e, "approvals")}
                  onClick={() => setActiveTab("approvals")}
                  className={`rounded px-2.5 py-1.5 text-xs font-semibold flex items-center gap-1.5 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300 ${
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
                  ref={(el) => { tabRefs.current.logistics = el; }}
                  id="tab-logistics"
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "logistics"}
                  aria-controls="panel-logistics"
                  tabIndex={activeTab === "logistics" ? 0 : -1}
                  onKeyDown={(e) => handleTabKeyDown(e, "logistics")}
                  onClick={() => setActiveTab("logistics")}
                  className={`rounded px-2.5 py-1.5 text-xs font-semibold focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300 ${
                    activeTab === "logistics"
                      ? "bg-sky-600 text-white"
                      : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                  }`}
                >
                  SOS &amp; Logistics
                </button>
                <button
                  ref={(el) => { tabRefs.current.swarm = el; }}
                  id="tab-swarm"
                  type="button"
                  role="tab"
                  aria-selected={activeTab === "swarm"}
                  aria-controls="panel-swarm"
                  tabIndex={activeTab === "swarm" ? 0 : -1}
                  onKeyDown={(e) => handleTabKeyDown(e, "swarm")}
                  onClick={() => setActiveTab("swarm")}
                  className={`rounded px-2.5 py-1.5 text-xs font-semibold focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300 ${
                    activeTab === "swarm"
                      ? "bg-sky-600 text-white"
                      : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                  }`}
                >
                  Swarm ({snapshot.agents.length})
                </button>
              </div>

              {activeTab === "approvals" && (
                <div role="tabpanel" id="panel-approvals" aria-labelledby="tab-approvals">
                  <ApprovalQueue
                    approvals={snapshot.approvals}
                    dispatches={snapshot.dispatches}
                    incidents={snapshot.incidents}
                    allocations={snapshot.allocations}
                    vehicles={snapshot.vehicles}
                    busy={busy}
                    onDecide={(id, dec, note) =>
                      runAction(
                        () => decideApproval(id, dec, note),
                        `Approval ${id} marked ${dec}.`
                      )
                    }
                  />
                </div>
              )}
              {activeTab === "logistics" && (
                <div role="tabpanel" id="panel-logistics" aria-labelledby="tab-logistics">
                  <DispatchInventoryPanel
                    nodes={snapshot.nodes}
                    incidents={snapshot.incidents}
                    dispatches={snapshot.dispatches}
                    allocations={snapshot.allocations}
                    vehicles={snapshot.vehicles}
                    inventory={snapshot.inventory}
                    suppliers={snapshot.suppliers}
                    busy={busy}
                    onIngestSos={(txt, nid) =>
                      runAction(() => ingestSos(txt, nid), "SOS ingested and processed by swarm.")
                    }
                  />
                </div>
              )}
              {activeTab === "swarm" && (
                <div role="tabpanel" id="panel-swarm" aria-labelledby="tab-swarm">
                  <AgentMatrixView
                    agents={snapshot.agents}
                    executions={snapshot.agent_executions}
                    busy={busy}
                  />
                </div>
              )}
            </aside>
          </div>
        </main>
      )}
    </div>
  );
}
