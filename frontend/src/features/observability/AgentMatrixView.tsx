import { AccessibleBadge } from "../../components/AccessibleBadge";
import type { AgentExecutionLog, AgentStat } from "../../types/domain";

interface AgentMatrixViewProps {
  agents: AgentStat[];
  executions: AgentExecutionLog[];
}

export function AgentMatrixView({ agents, executions }: AgentMatrixViewProps) {
  return (
    <section aria-labelledby="agents-heading" className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 id="agents-heading" className="text-sm font-semibold uppercase tracking-wider text-slate-200">
          Registered Swarm Components ({agents.length}/19)
        </h2>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-72 overflow-y-auto pr-1">
        {agents.map((ag) => (
          <div
            key={ag.agent_id}
            className="rounded border border-slate-800 bg-slate-900 p-2.5 text-xs space-y-1"
          >
            <div className="flex items-center justify-between gap-1">
              <span className="font-mono font-semibold text-sky-300 truncate">{ag.agent_id}</span>
              <AccessibleBadge
                label={ag.uses_gemini ? "HYBRID" : "DET"}
                tone={ag.uses_gemini ? "info" : "neutral"}
              />
            </div>
            <p className="text-[11px] text-slate-400 truncate">{ag.role}</p>
            <div className="flex justify-between text-[11px] text-slate-300 pt-1 border-t border-slate-800/80">
              <span>Runs: {ag.run_count}</span>
              <span>Avg: {ag.avg_duration_ms.toFixed(2)} ms</span>
              <span>Err: {ag.error_count}</span>
            </div>
          </div>
        ))}
      </div>

      <div className="space-y-1.5">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          Recent Agent Executions ({executions.length})
        </h3>
        <div className="max-h-56 overflow-y-auto rounded border border-slate-800 bg-slate-950 divide-y divide-slate-900">
          {executions.slice(0, 25).map((ex) => (
            <div key={ex.id} className="px-2.5 py-1.5 text-[11px] flex items-start justify-between gap-2">
              <div className="min-w-0">
                <span className="font-mono text-sky-300">{ex.agent_id}</span>
                <p className="text-slate-300 truncate">{ex.output_summary}</p>
              </div>
              <div className="shrink-0 text-right font-mono text-slate-400">
                <div>{ex.duration_ms.toFixed(1)}ms</div>
                <div className={ex.status === "SUCCESS" ? "text-emerald-400" : "text-red-400"}>
                  {ex.status}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
