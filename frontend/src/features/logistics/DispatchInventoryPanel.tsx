import { useState, type FormEvent } from "react";
import { AccessibleBadge } from "../../components/AccessibleBadge";
import type {
  AllocationItem,
  DispatchItem,
  IncidentItem,
  InventoryItem,
  MapNode,
  SupplierItem,
  VehicleItem,
} from "../../types/domain";
import { isSafeMapsUrl, parseStringArray } from "../../utils/json";

interface DispatchInventoryPanelProps {
  nodes: MapNode[];
  incidents: IncidentItem[];
  dispatches: DispatchItem[];
  allocations: AllocationItem[];
  vehicles: VehicleItem[];
  inventory: InventoryItem[];
  suppliers: SupplierItem[];
  onIngestSos: (rawText: string, nodeId?: string) => Promise<void>;
  busy: boolean;
}

const SOS_PRESETS = [
  {
    label: "Adyar Trauma SOS",
    text: "Adyar hospital flooded, 20 injured patients need trauma kits urgently",
    nodeId: "HOSP-ADYAR",
  },
  {
    label: "Kottur Food SOS",
    text: "Kotturpuram school shelter stranded, 80 evacuees need MRE food packs",
    nodeId: "SHELTER-KOTTUR",
  },
];

export function DispatchInventoryPanel({
  nodes,
  incidents,
  dispatches,
  allocations,
  vehicles,
  inventory,
  suppliers,
  onIngestSos,
  busy,
}: DispatchInventoryPanelProps) {
  const [sosText, setSosText] = useState("");
  const [selectedNode, setSelectedNode] = useState("");

  const vehicleMap = new Map(vehicles.map((v) => [v.id, v]));
  const allocMap = new Map(allocations.map((a) => [a.id, a]));

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!sosText.trim()) return;
    await onIngestSos(sosText.trim(), selectedNode || undefined);
    setSosText("");
  }

  return (
    <div className="space-y-4 max-h-[600px] overflow-y-auto pr-0.5">
      <form onSubmit={handleSubmit} className="rounded-lg border border-slate-800 bg-slate-900 p-3 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            Ingest Citizen SOS / Distress
          </h2>
          <div className="flex gap-1.5">
            {SOS_PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => {
                  setSosText(p.text);
                  setSelectedNode(p.nodeId);
                }}
                className="rounded border border-slate-700 bg-slate-800 hover:bg-slate-700 px-2 py-0.5 text-[10px] font-medium text-slate-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <label className="sr-only" htmlFor="sos-textarea">
          SOS emergency message
        </label>
        <textarea
          id="sos-textarea"
          aria-label="SOS emergency message"
          rows={2}
          value={sosText}
          onChange={(e) => setSosText(e.target.value)}
          placeholder="e.g. Adyar hospital basement flooded, 20 injured patients need trauma kits"
          className="w-full rounded border border-slate-700 bg-slate-950 p-2 text-xs text-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
        />
        <div className="flex flex-col sm:flex-row gap-2">
          <select
            aria-label="Target location node"
            value={selectedNode}
            onChange={(e) => setSelectedNode(e.target.value)}
            className="flex-1 rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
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
            className="rounded bg-sky-600 hover:bg-sky-500 disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-white focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
          >
            Dispatch Swarm
          </button>
        </div>
      </form>

      <section aria-labelledby="inc-list-heading" className="space-y-1.5">
        <h3 id="inc-list-heading" className="text-xs font-semibold uppercase tracking-wider text-slate-300">
          Incidents ({incidents.length})
        </h3>
        <div className="max-h-40 overflow-y-auto space-y-1.5">
          {incidents.map((inc) => (
            <div key={inc.id} className="rounded border border-slate-800 bg-slate-900 px-2.5 py-2 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-slate-200">
                  {inc.id} · {inc.node_id}
                </span>
                <AccessibleBadge
                  label={`${inc.priority} · ${inc.status}`}
                  tone={
                    inc.status === "RESOLVED"
                      ? "ok"
                      : inc.priority === "P0"
                        ? "critical"
                        : "warn"
                  }
                />
              </div>
              <p className="text-[11px] text-slate-300 mt-1 line-clamp-1">{inc.raw_text}</p>
              <p className="text-[11px] text-slate-400 mt-0.5 font-mono">
                Need: {inc.needed_qty}× {inc.needed_sku} · Affected: {inc.affected_count} · Score: {inc.severity_score}
              </p>
            </div>
          ))}
        </div>
      </section>

      <section aria-labelledby="disp-list-heading" className="space-y-1.5">
        <h3 id="disp-list-heading" className="text-xs font-semibold uppercase tracking-wider text-slate-300">
          Dispatches &amp; Routes ({dispatches.length})
        </h3>
        {dispatches.length === 0 ? (
          <p className="rounded border border-slate-800 bg-slate-900/60 p-2.5 text-xs text-slate-400">
            No dispatches staged yet.
          </p>
        ) : (
          <div className="max-h-52 overflow-y-auto space-y-1.5">
            {dispatches.map((d) => {
              const route = parseStringArray(d.primary_route_json);
              const backup = parseStringArray(d.backup_route_json);
              const veh = vehicleMap.get(d.vehicle_id);
              const alloc = allocMap.get(d.allocation_id);
              return (
                <div key={d.id} className="rounded border border-slate-800 bg-slate-900 px-2.5 py-2 text-xs space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-semibold text-sky-300">{d.id}</span>
                      {veh && (
                        <span className="text-[11px] text-slate-300">
                          {veh.callsign} ({veh.vehicle_type})
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-1">
                      {d.reroute_count > 0 && (
                        <AccessibleBadge label={`REROUTED ×${d.reroute_count}`} tone="info" />
                      )}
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
                  </div>
                  {alloc && (
                    <div className="text-[11px] font-mono text-slate-400">
                      Cargo: {alloc.quantity}× {alloc.sku} [{alloc.status}] from {alloc.depot_node_id}
                    </div>
                  )}
                  <p className="text-[11px] font-mono text-slate-200 truncate">
                    Primary ({Math.min(d.current_waypoint_idx + 1, route.length)}/{route.length}): {route.join(" → ")}
                  </p>
                  {backup.length > 0 && (
                    <p className="text-[10px] font-mono text-indigo-300 truncate">
                      Backup: {backup.join(" → ")}
                    </p>
                  )}
                  <div className="flex items-center justify-between text-[11px] text-slate-400 pt-0.5">
                    <span>ETA {d.eta_min}m · FloodRisk {d.risk_score.toFixed(2)}</span>
                    {isSafeMapsUrl(d.google_maps_url) && (
                      <a
                        href={d.google_maps_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-sky-400 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300 rounded"
                      >
                        Open in Google Maps ↗
                      </a>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      <section aria-labelledby="inv-list-heading" className="space-y-1.5">
        <h3 id="inv-list-heading" className="text-xs font-semibold uppercase tracking-wider text-slate-300">
          Depot Inventory ({inventory.length})
        </h3>
        <div className="max-h-48 overflow-y-auto rounded border border-slate-800 bg-slate-900 divide-y divide-slate-800 text-[11px]">
          {inventory.map((inv) => {
            const total = Math.max(1, inv.qty_available + inv.qty_reserved);
            const availPct = Math.round((inv.qty_available / total) * 100);
            const isLow = inv.qty_available <= inv.min_threshold;
            return (
              <div key={inv.id} className="px-2.5 py-2 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <span className="font-medium text-slate-200">{inv.sku}</span>
                    <span className="text-slate-400 ml-1.5">({inv.depot_node_id})</span>
                    {inv.is_cold_chain === 1 && (
                      <span className="ml-1.5 text-sky-300">[ColdChain ≤{inv.max_transit_min}m]</span>
                    )}
                    {isLow && <span className="ml-1.5 text-amber-300 font-semibold">[LOW]</span>}
                  </div>
                  <span className="font-mono text-slate-200 shrink-0">
                    <span className="text-emerald-300">{inv.qty_available} avail</span>
                    {" / "}
                    <span className="text-amber-300">{inv.qty_reserved} res</span>
                  </span>
                </div>
                <div
                  role="progressbar"
                  aria-label={`${inv.sku} at ${inv.depot_node_id} availability`}
                  aria-valuenow={availPct}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  className="h-1.5 w-full rounded bg-slate-800 overflow-hidden"
                >
                  <div
                    className={`h-full ${isLow ? "bg-amber-500" : "bg-emerald-500"}`}
                    style={{ width: `${availPct}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {suppliers.length > 0 && (
        <section aria-labelledby="sup-list-heading" className="space-y-1.5">
          <h3 id="sup-list-heading" className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Registered Relief Suppliers ({suppliers.length})
          </h3>
          <div className="rounded border border-slate-800 bg-slate-900 divide-y divide-slate-800 text-[11px]">
            {suppliers.map((s) => (
              <div key={s.id} className="flex items-center justify-between gap-2 px-2.5 py-1.5">
                <div className="min-w-0">
                  <span className="font-medium text-slate-200">{s.name}</span>
                  <span className="text-slate-400 ml-1.5">[{s.supplier_type}] · {s.sku}</span>
                </div>
                <span className="font-mono text-slate-300 shrink-0">
                  {s.qty_available} units · {s.unit_cost_inr === 0 ? "₹0 NGO" : `₹${s.unit_cost_inr}`} · {s.lead_time_min}m
                </span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
