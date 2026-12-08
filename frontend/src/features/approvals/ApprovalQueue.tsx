import { useState } from "react";
import { AccessibleBadge } from "../../components/AccessibleBadge";
import type { ApprovalItem } from "../../types/domain";

interface ApprovalQueueProps {
  approvals: ApprovalItem[];
  onDecide: (approvalId: string, decision: "APPROVED" | "REJECTED", note: string) => Promise<void>;
  busy: boolean;
}

export function ApprovalQueue({ approvals, onDecide, busy }: ApprovalQueueProps) {
  const [notes, setNotes] = useState<Record<string, string>>({});
  const pending = approvals.filter((a) => a.status === "PENDING");
  const history = approvals.filter((a) => a.status !== "PENDING").slice(0, 5);

  return (
    <section aria-labelledby="hitl-heading" className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 id="hitl-heading" className="text-sm font-semibold uppercase tracking-wider text-slate-200">
          Human Approval Gate ({pending.length} Pending)
        </h2>
      </div>

      <div aria-live="assertive" className="space-y-3">
        {pending.length === 0 ? (
          <p className="rounded border border-slate-800 bg-slate-900/60 p-3 text-xs text-slate-400">
            No dispatches awaiting approval. Advance a simulation tick or submit an SOS to stage relief missions.
          </p>
        ) : (
          pending.map((item) => {
            const rules = JSON.parse(item.rules_triggered_json) as string[];
            return (
              <article
                key={item.id}
                className="rounded-lg border border-amber-700/60 bg-slate-900 p-3 space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-mono text-amber-300">
                    {item.id} · {item.dispatch_id}
                  </span>
                  <AccessibleBadge label="AWAITING APPROVAL" tone="warn" />
                </div>

                <p className="text-xs text-slate-200 leading-relaxed">{item.brief_text}</p>

                <div className="flex flex-wrap gap-1">
                  {rules.map((rule) => (
                    <span
                      key={rule}
                      className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] font-mono text-slate-300"
                    >
                      {rule}
                    </span>
                  ))}
                </div>

                <label className="block text-[11px] text-slate-400">
                  Operator note
                  <input
                    type="text"
                    value={notes[item.id] ?? ""}
                    onChange={(e) => setNotes({ ...notes, [item.id]: e.target.value })}
                    placeholder="Optional authorization rationale..."
                    className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                  />
                </label>

                <div className="flex gap-2 pt-1">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onDecide(item.id, "APPROVED", notes[item.id] ?? "Approved by commander")}
                    className="flex-1 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-white focus-visible:ring-2 focus-visible:ring-emerald-300"
                  >
                    Approve Dispatch
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onDecide(item.id, "REJECTED", notes[item.id] ?? "Rejected by commander")}
                    className="flex-1 rounded bg-red-700 hover:bg-red-600 disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-white focus-visible:ring-2 focus-visible:ring-red-300"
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
          <h3 className="text-xs font-semibold text-slate-400">Recent Decisions</h3>
          {history.map((h) => (
            <div
              key={h.id}
              className="flex items-center justify-between rounded bg-slate-900 px-2.5 py-1.5 text-xs border border-slate-800"
            >
              <span className="truncate text-slate-300 mr-2">{h.dispatch_id}</span>
              <AccessibleBadge
                label={h.status}
                tone={h.status === "APPROVED" ? "ok" : "critical"}
              />
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
