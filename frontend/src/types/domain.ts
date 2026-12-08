export interface ScenarioInfo {
  id: string;
  name: string;
  region_name: string;
  status: string;
  tick_count: number;
  rainfall_mm_hr: number;
  llm_mode: "off" | "gemini";
  llm_tokens_used: number;
}

export interface MapNode {
  id: string;
  name: string;
  node_type: "DEPOT" | "HOSPITAL" | "SHELTER" | "JUNCTION" | "SUPPLIER";
  lat: number;
  lng: number;
  plus_code: string;
  elevation_m: number;
  flood_depth_m: number;
  capacity: number;
  occupancy: number;
}

export interface MapEdge {
  id: string;
  from_node_id: string;
  to_node_id: string;
  road_name: string;
  distance_km: number;
  base_travel_min: number;
  max_safe_depth_m: number;
  current_depth_m: number;
  status: "OPEN" | "WATERLOGGED" | "CLOSED";
}

export interface IncidentItem {
  id: string;
  node_id: string;
  source_type: string;
  raw_text: string;
  category: string;
  severity_score: number;
  priority: "P0" | "P1" | "P2" | "P3";
  affected_count: number;
  needed_sku: string;
  needed_qty: number;
  status: string;
}

export interface InventoryItem {
  id: string;
  depot_node_id: string;
  sku: string;
  category: string;
  qty_available: number;
  qty_reserved: number;
  min_threshold: number;
  is_cold_chain: number;
  max_transit_min: number;
}

export interface SupplierItem {
  id: string;
  node_id: string;
  name: string;
  supplier_type: string;
  sku: string;
  qty_available: number;
  unit_cost_inr: number;
  lead_time_min: number;
}

export interface VehicleItem {
  id: string;
  callsign: string;
  vehicle_type: string;
  current_node_id: string;
  lat: number;
  lng: number;
  capacity_kg: number;
  max_wading_m: number;
  fuel_pct: number;
  cold_chain_capable: number;
  status: string;
}

export interface AllocationItem {
  id: string;
  incident_id: string;
  depot_node_id: string;
  sku: string;
  quantity: number;
  status: "RESERVED" | "IN_TRANSIT" | "DELIVERED" | "RELEASED";
}

export interface DispatchItem {
  id: string;
  incident_id: string;
  vehicle_id: string;
  allocation_id: string;
  primary_route_json: string;
  backup_route_json: string;
  current_waypoint_idx: number;
  eta_min: number;
  risk_score: number;
  google_maps_url: string;
  status: string;
  reroute_count: number;
}

export interface ApprovalItem {
  id: string;
  dispatch_id: string;
  rules_triggered_json: string;
  risk_summary: string;
  brief_text: string;
  status: "PENDING" | "APPROVED" | "REJECTED";
  decided_by: string | null;
  decision_note: string | null;
}

export interface AgentStat {
  agent_id: string;
  role: string;
  uses_gemini: boolean;
  run_count: number;
  success_count: number;
  error_count: number;
  avg_duration_ms: number;
  last_run_at: string | null;
}

export interface AgentExecutionLog {
  id: string;
  trace_id: string;
  agent_id: string;
  execution_mode: string;
  status: string;
  duration_ms: number;
  output_summary: string;
  error_msg?: string | null;
  created_at: string;
}

export interface ScenarioKpis {
  open_incidents: number;
  resolved_incidents: number;
  pending_approvals: number;
  delivered_dispatches: number;
  rerouted_dispatches: number;
  closed_roads: number;
  total_agent_runs: number;
  avg_agent_duration_ms: number;
  tokens_used: number;
}

export interface SnapshotResponse {
  scenario: ScenarioInfo;
  nodes: MapNode[];
  edges: MapEdge[];
  incidents: IncidentItem[];
  inventory: InventoryItem[];
  suppliers: SupplierItem[];
  vehicles: VehicleItem[];
  allocations: AllocationItem[];
  dispatches: DispatchItem[];
  approvals: ApprovalItem[];
  agent_executions: AgentExecutionLog[];
  kpis: ScenarioKpis;
  agents: AgentStat[];
}
