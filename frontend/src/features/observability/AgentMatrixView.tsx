import { useState } from "react";
import { AccessibleBadge } from "../../components/AccessibleBadge";
import type { AgentExecutionLog, AgentStat } from "../../types/domain";

interface AgentMatrixViewProps {
  agents: AgentStat[];
  executions: AgentExecutionLog[];
  busy: boolean;
}

function splitAgentId(agentId: string): { code: string; name: string } {
  const dot = agentId.indexOf(".");
  if (dot === -1) return { code: "--", name: agentId };
  return { code: agentId.slice(0, dot), name: agentId.slice(dot + 1) };
}

function getAgentStateBadge(ag: AgentStat, busy: boolean): { label: string; tone: "critical" | "ok" | "info" | "neutral" } {
  if (ag.error_count > 0) return { label: "ERROR", tone: "critical" };
  if (busy) return { label: "RUNNING", tone: "info" };
  if (ag.run_count > 0) return { label: "EXECUTED", tone: "ok" };
  return { label: "NOT RUN", tone: "neutral" };
}

export function AgentMatrixView({ agents, executions, busy }: AgentMatrixViewProps) {
  const [statusFilter, setStatusFilter] = useState<"ALL" | "SUCCESS" | "FAILED">("ALL");
  const [agentFilter, setAgentFilter] = useState<string>("ALL");

  const orchestrator = agents.find((a) => a.agent_id.startsWith("00."));
  const specialists = agents.filter((a) => !a.agent_id.startsWith("00."));

  const filteredExecutions = executions.filter((ex) => {
    if (statusFilter !== "ALL" && ex.status !== statusFilter) return false;
    if (agentFilter !== "ALL" && ex.agent_id !== agentFilter) return false;
    return true;
  });

  return (
    <section aria-labelledby="agents-heading" className="space-y-4 max-h-[600px] overflow-y-auto pr-0.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="agents-heading" className="text-xs font-semibold uppercase tracking-wider text-slate-200">
          Swarm Components ({agents.length}/19 Registered)
        </h2>
        <span className="text-[11px] text-slate-400">
          1 Orchestrator + {specialists.length} Specialists
        </span>
      </div>

      {/* Central Orchestrator (00) */}
      {orchestrator && (
        <div className="rounded-lg border border-sky-700/60 bg-slate-900 p-3 text-xs space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="rounded bg-sky-950 border border-sky-700 px-1.5 py-0.5 font-mono text-[11px] font-bold text-sky-300">
                00 · COORDINATOR
              </span>
              <span className="font-semibold text-white">
                {splitAgentId(orchestrator.agent_id).name}
              </span>
            </div>
            <div className="flex items-center gap-1.5">
              <AccessibleBadge label="DETERMINISTIC" tone="neutral" />
              <AccessibleBadge {...getAgentStateBadge(orchestrator, busy)} />
            </div>
          </div>
          <p className="text-[11px] text-slate-300">{orchestrator.role}</p>
          <div className="flex flex-wrap gap-4 text-[11px] font-mono text-slate-300 pt-1 border-t border-slate-800">
            <span>Runs: {orchestrator.run_count}</span>
            <span>Success: {orchestrator.success_count}</span>
            <span>Errors: {orchestrator.error_count}</span>
            <span>Avg: {orchestrator.avg_duration_ms.toFixed(2)} ms</span>
          </div>
        </div>
      )}

      {/* 18 Specialist Agents (01-18) */}
      <div className="space-y-1.5">
        <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Specialist Agents (01–18)
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-64 overflow-y-auto pr-1">
          {specialists.map((ag) => {
            const { code, name } = splitAgentId(ag.agent_id);
            const state = getAgentStateBadge(ag, busy);
            return (
              <div
                key={ag.agent_id}
                className="rounded border border-slate-800 bg-slate-900 p-2.5 text-xs space-y-1"
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="font-mono font-semibold text-sky-300 truncate">
                    {code} · {name}
                  </span>
                  <AccessibleBadge
                    label={ag.uses_gemini ? "HYBRID" : "DET"}
                    tone={ag.uses_gemini ? "info" : "neutral"}
                  />
                </div>
                <p className="text-[11px] text-slate-400 truncate" title={ag.role}>
                  {ag.role}
                </p>
                <div className="flex items-center justify-between text-[11px] text-slate-300 pt-1 border-t border-slate-800/80">
                  <span className="font-mono">
                    {ag.run_count} runs · {ag.avg_duration_ms.toFixed(1)}ms
                  </span>
                  <AccessibleBadge label={state.label} tone={state.tone} />
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Real Execution Trace */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Execution Trace ({filteredExecutions.length})
          </h3>
          <div className="flex gap-1.5">
            <select
              aria-label="Filter trace by agent"
              value={agentFilter}
              onChange={(e) => setAgentFilter(e.target.value)}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
            >
              <option value="ALL">All Agents</option>
              {agents.map((a) => (
                <option key={a.agent_id} value={a.agent_id}>
                  {a.agent_id}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter trace by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as "ALL" | "SUCCESS" | "FAILED")}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] text-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300"
            >
              <option value="ALL">All Status</option>
              <option value="SUCCESS">SUCCESS</option>
              <option value="FAILED">FAILED</option>
            </select>
          </div>
        </div>

        <div className="max-h-56 overflow-y-auto rounded border border-slate-800 bg-slate-950 divide-y divide-slate-900">
          {filteredExecutions.length === 0 ? (
            <p className="p-3 text-xs text-slate-400">
              No persisted agent executions match the current filter. Step a tick or ingest an SOS to execute the swarm.
            </p>
          ) : (
            filteredExecutions.slice(0, 40).map((ex) => (
              <div key={ex.id} className="px-2.5 py-2 text-[11px] flex items-start justify-between gap-2">
                <div className="min-w-0 space-y-0.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono font-semibold text-sky-300">{ex.agent_id}</span>
                    <span className="text-[10px] font-mono text-slate-500">{ex.execution_mode}</span>
                    <span className="text-[10px] font-mono text-slate-500">{ex.trace_id}</span>
                  </div>
                  <p className="text-slate-300 break-words">{ex.output_summary}</p>
                  {ex.error_msg && <p className="text-red-300 font-mono">{ex.error_msg}</p>}
                </div>
                <div className="shrink-0 text-right font-mono text-slate-400">
                  <div>{ex.duration_ms.toFixed(1)} ms</div>
                  <div className={ex.status === "SUCCESS" ? "text-emerald-400" : "text-red-400"}>
                    {ex.status}
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </section>
  );
}
