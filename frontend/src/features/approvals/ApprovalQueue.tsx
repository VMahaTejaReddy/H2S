import { useState } from "react";
import { AccessibleBadge } from "../../components/AccessibleBadge";
import type {
  AllocationItem,
  ApprovalItem,
  DispatchItem,
  IncidentItem,
  VehicleItem,
} from "../../types/domain";

interface ApprovalQueueProps {
  approvals: ApprovalItem[];
  dispatches: DispatchItem[];
  incidents: IncidentItem[];
  allocations: AllocationItem[];
  vehicles: VehicleItem[];
  onDecide: (approvalId: string, decision: "APPROVED" | "REJECTED", note: string) => Promise<void>;
  busy: boolean;
}

function parseJsonArray(raw: string): string[] {
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export function ApprovalQueue({
  approvals,
  dispatches,
  incidents,
  allocations,
  vehicles,
  onDecide,
  busy,
}: ApprovalQueueProps) {
  const [notes, setNotes] = useState<Record<string, string>>({});
  const pending = approvals.filter((a) => a.status === "PENDING");
  const history = approvals.filter((a) => a.status !== "PENDING").slice(0, 6);

  const dispatchMap = new Map(dispatches.map((d) => [d.id, d]));
  const incidentMap = new Map(incidents.map((i) => [i.id, i]));
  const allocationMap = new Map(allocations.map((al) => [al.id, al]));
  const vehicleMap = new Map(vehicles.map((v) => [v.id, v]));

  return (
    <section aria-labelledby="hitl-heading" className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h2 id="hitl-heading" className="text-xs font-semibold uppercase tracking-wider text-slate-200">
          Human Approval Gate ({pending.length} Pending)
        </h2>
        <span className="text-[11px] text-slate-400">Pre-dispatch safety sign-off</span>
      </div>

      <div aria-live="assertive" className="space-y-3 max-h-[520px] overflow-y-auto pr-0.5">
        {pending.length === 0 ? (
          <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4 text-xs text-slate-400 space-y-1">
            <p className="font-medium text-slate-300">No relief operations awaiting authorization.</p>
            <p>Step a simulation tick or ingest an SOS emergency to generate staged dispatches.</p>
          </div>
        ) : (
          pending.map((item) => {
            const rules = parseJsonArray(item.rules_triggered_json);
            const disp = dispatchMap.get(item.dispatch_id);
            const inc = disp ? incidentMap.get(disp.incident_id) : undefined;
            const alloc = disp ? allocationMap.get(disp.allocation_id) : undefined;
            const veh = disp ? vehicleMap.get(disp.vehicle_id) : undefined;
            const primaryRoute = disp ? parseJsonArray(disp.primary_route_json) : [];
            const backupRoute = disp ? parseJsonArray(disp.backup_route_json) : [];

            return (
              <article
                key={item.id}
                className="rounded-lg border border-amber-700/70 bg-slate-900 p-3 space-y-2.5 shadow-sm"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="text-xs font-mono font-semibold text-amber-300 truncate">
                      {item.id}
                    </span>
                    <span className="text-[11px] font-mono text-slate-400 truncate">
                      {item.dispatch_id}
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {inc && (
                      <AccessibleBadge
                        label={inc.priority}
                        tone={inc.priority === "P0" ? "critical" : "warn"}
                      />
                    )}
                    <AccessibleBadge label="AWAITING APPROVAL" tone="warn" />
                  </div>
                </div>

                {/* Linked Incident, Allocation, Vehicle & Route Context */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 rounded bg-slate-950/80 border border-slate-800/80 p-2 text-[11px]">
                  <div>
                    <span className="text-slate-400">Target: </span>
                    <span className="font-medium text-slate-200">{inc?.node_id ?? "—"}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Vehicle: </span>
                    <span className="font-medium text-sky-300">
                      {veh ? `${veh.callsign} (${veh.vehicle_type})` : "—"}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400">Allocation: </span>
                    <span className="font-mono text-slate-200">
                      {alloc ? `${alloc.quantity}× ${alloc.sku} (${alloc.depot_node_id})` : "—"}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400">ETA / Risk: </span>
                    <span className="font-mono text-slate-200">
                      {disp ? `${disp.eta_min}m · ${disp.risk_score.toFixed(2)}` : "—"}
                    </span>
                  </div>
                  {primaryRoute.length > 0 && (
                    <div className="sm:col-span-2 truncate">
                      <span className="text-slate-400">Primary: </span>
                      <span className="font-mono text-sky-300">{primaryRoute.join(" → ")}</span>
                    </div>
                  )}
                  {backupRoute.length > 0 && (
                    <div className="sm:col-span-2 truncate">
                      <span className="text-slate-400">Backup: </span>
                      <span className="font-mono text-indigo-300">{backupRoute.join(" → ")}</span>
                    </div>
                  )}
                </div>

                <p className="text-xs text-slate-200 leading-relaxed">{item.brief_text}</p>

                <div className="flex flex-wrap gap-1">
                  {rules.map((rule) => (
                    <span
                      key={rule}
                      className="rounded border border-slate-700 bg-slate-800/80 px-1.5 py-0.5 text-[10px] font-mono text-slate-300"
                    >
                      {rule}
                    </span>
                  ))}
                </div>

                <label className="block text-[11px] text-slate-400">
                  Authorization note
                  <input
                    type="text"
                    value={notes[item.id] ?? ""}
                    onChange={(e) => setNotes({ ...notes, [item.id]: e.target.value })}
                    placeholder="Optional commander note..."
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
                  />
                </label>

                <div className="flex flex-col sm:flex-row gap-2 pt-1">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onDecide(item.id, "APPROVED", notes[item.id] ?? "Approved by commander")}
                    className="flex-1 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-white focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
                  >
                    Approve Dispatch
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onDecide(item.id, "REJECTED", notes[item.id] ?? "Rejected by commander")}
                    className="flex-1 rounded bg-red-700 hover:bg-red-600 disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-white focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
                  >
                    Reject &amp; Release Stock
                  </button>
                </div>
              </article>
            );
          })
        )}
      </div>

      {history.length > 0 && (
        <div className="space-y-1.5 pt-2 border-t border-slate-800">
          <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Recent Decisions ({history.length})
          </h3>
          <div className="space-y-1 max-h-36 overflow-y-auto">
            {history.map((h) => (
              <div
                key={h.id}
                className="flex items-center justify-between gap-2 rounded bg-slate-900 px-2.5 py-1.5 text-xs border border-slate-800"
              >
                <div className="min-w-0">
                  <span className="font-mono text-slate-200">{h.dispatch_id}</span>
                  {h.decision_note && (
                    <span className="ml-2 text-[11px] text-slate-400 truncate">
                      — {h.decision_note}
                    </span>
                  )}
                </div>
                <AccessibleBadge
                  label={h.status}
                  tone={h.status === "APPROVED" ? "ok" : "critical"}
                />
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
