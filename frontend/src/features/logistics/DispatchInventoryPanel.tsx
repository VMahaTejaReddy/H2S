import { useState, type FormEvent } from "react";
import { AccessibleBadge } from "../../components/AccessibleBadge";
import type { DispatchItem, IncidentItem, InventoryItem, MapNode } from "../../types/domain";

interface DispatchInventoryPanelProps {
  nodes: MapNode[];
  incidents: IncidentItem[];
  dispatches: DispatchItem[];
  inventory: InventoryItem[];
  onIngestSos: (rawText: string, nodeId?: string) => Promise<void>;
  busy: boolean;
}

export function DispatchInventoryPanel({
  nodes,
  incidents,
  dispatches,
  inventory,
  onIngestSos,
  busy,
}: DispatchInventoryPanelProps) {
  const [sosText, setSosText] = useState("");
  const [selectedNode, setSelectedNode] = useState("");

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!sosText.trim()) return;
    await onIngestSos(sosText.trim(), selectedNode || undefined);
    setSosText("");
  }

  return (
    <div className="space-y-4">
      <form onSubmit={handleSubmit} className="rounded-lg border border-slate-800 bg-slate-900 p-3 space-y-2">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
          Ingest Citizen SOS / Distress
        </h2>
        <textarea
          rows={2}
          value={sosText}
          onChange={(e) => setSosText(e.target.value)}
          placeholder="e.g. Adyar hospital basement flooded, 20 injured patients need trauma kits"
          className="w-full rounded border border-slate-700 bg-slate-950 p-2 text-xs text-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
        />
        <div className="flex gap-2">
          <select
            aria-label="Target location node"
            value={selectedNode}
            onChange={(e) => setSelectedNode(e.target.value)}
            className="flex-1 rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-slate-100"
          >
            <option value="">Auto-detect node from text</option>
            {nodes
              .filter((n) => n.node_type === "SHELTER" || n.node_type === "HOSPITAL")
              .map((n) => (
                <option key={n.id} value={n.id}>
                  {n.name} ({n.plus_code})
                </option>
              ))}
          </select>
          <button
            type="submit"
            disabled={busy || !sosText.trim()}
            className="rounded bg-sky-600 hover:bg-sky-500 disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-white"
          >
            Dispatch Swarm
          </button>
        </div>
      </form>

      <section className="space-y-1.5">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
          Active Incidents ({incidents.length})
        </h3>
        <div className="max-h-40 overflow-y-auto space-y-1.5">
          {incidents.map((inc) => (
            <div key={inc.id} className="rounded border border-slate-800 bg-slate-900 px-2.5 py-2 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-slate-200">
                  {inc.id} · {inc.node_id}
                </span>
                <AccessibleBadge
                  label={`${inc.priority} · ${inc.status}`}
                  tone={inc.priority === "P0" ? "critical" : "warn"}
                />
              </div>
              <p className="text-[11px] text-slate-400 mt-1">
                Need: {inc.needed_qty}x {inc.needed_sku} ({inc.affected_count} affected)
              </p>
            </div>
          ))}
        </div>
      </section>

      <section className="space-y-1.5">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
          Dispatches &amp; Routes ({dispatches.length})
        </h3>
        <div className="max-h-44 overflow-y-auto space-y-1.5">
          {dispatches.map((d) => {
            const route = JSON.parse(d.primary_route_json) as string[];
            return (
              <div key={d.id} className="rounded border border-slate-800 bg-slate-900 px-2.5 py-2 text-xs space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-sky-300">{d.id}</span>
                  <AccessibleBadge
                    label={d.status}
                    tone={
                      d.status === "DELIVERED"
                        ? "ok"
                        : d.status === "REROUTED"
                          ? "info"
                          : d.status === "REJECTED"
                            ? "critical"
                            : "warn"
                    }
                  />
                </div>
                <p className="text-[11px] text-slate-300 truncate">{route.join(" → ")}</p>
                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span>ETA {d.eta_min}m · Risk {d.risk_score.toFixed(2)}</span>
                  <a
                    href={d.google_maps_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-sky-400 hover:underline"
                  >
                    Open in Google Maps ↗
                  </a>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <section className="space-y-1.5">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
          Depot Inventory ({inventory.length})
        </h3>
        <div className="max-h-40 overflow-y-auto rounded border border-slate-800 bg-slate-900 divide-y divide-slate-800 text-[11px]">
          {inventory.map((inv) => (
            <div key={inv.id} className="flex items-center justify-between px-2.5 py-1.5">
              <div>
                <span className="font-medium text-slate-200">{inv.sku}</span>
                <span className="text-slate-400 ml-1.5">({inv.depot_node_id})</span>
                {inv.is_cold_chain === 1 && (
                  <span className="ml-1.5 text-sky-300">[ColdChain ≤{inv.max_transit_min}m]</span>
                )}
              </div>
              <span className="font-mono text-slate-200">
                {inv.qty_available} avail / {inv.qty_reserved} res
              </span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
