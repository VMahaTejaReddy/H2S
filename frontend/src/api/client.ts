import type { SnapshotResponse } from "../types/domain";

const API_BASE = "/api/v1";
export const DEFAULT_SCENARIO_ID = "flood-adyar-01";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body || res.statusText}`);
  }
  return (await res.json()) as T;
}

export function fetchSnapshot(scenarioId = DEFAULT_SCENARIO_ID): Promise<SnapshotResponse> {
  return requestJson<SnapshotResponse>(`${API_BASE}/scenarios/${scenarioId}/snapshot`);
}

export function stepTick(steps = 1, scenarioId = DEFAULT_SCENARIO_ID): Promise<unknown> {
  return requestJson(`${API_BASE}/scenarios/${scenarioId}/tick`, {
    method: "POST",
    body: JSON.stringify({ steps }),
  });
}

export function resetScenario(llmMode: "off" | "gemini" = "off"): Promise<unknown> {
  return requestJson(`${API_BASE}/scenarios/reset`, {
    method: "POST",
    body: JSON.stringify({ llm_mode: llmMode }),
  });
}

export function injectChaos(
  eventType: "FLASH_FLOOD_SURGE" | "CLOSE_ROAD" | "DEPOT_STOCKOUT",
  targetId?: string,
  scenarioId = DEFAULT_SCENARIO_ID
): Promise<unknown> {
  return requestJson(`${API_BASE}/scenarios/${scenarioId}/inject-chaos`, {
    method: "POST",
    body: JSON.stringify({ event_type: eventType, target_id: targetId }),
  });
}

export function ingestSos(
  rawText: string,
  nodeId?: string,
  scenarioId = DEFAULT_SCENARIO_ID
): Promise<unknown> {
  return requestJson(`${API_BASE}/incidents/ingest`, {
    method: "POST",
    body: JSON.stringify({
      scenario_id: scenarioId,
      raw_text: rawText,
      node_id: nodeId || null,
    }),
  });
}

export function decideApproval(
  approvalId: string,
  decision: "APPROVED" | "REJECTED",
  note: string
): Promise<unknown> {
  return requestJson(`${API_BASE}/approvals/${approvalId}/decide`, {
    method: "POST",
    body: JSON.stringify({
      decision,
      operator_name: "OpsCommander",
      note,
    }),
  });
}
