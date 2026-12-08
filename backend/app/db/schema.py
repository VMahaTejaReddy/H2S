"""SQLite DDL schema for the Flood Emergency & Supply Chain Logistics Swarm."""

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS scenarios (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    region_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'READY',
    tick_count INTEGER NOT NULL DEFAULT 0,
    rainfall_mm_hr REAL NOT NULL DEFAULT 35.0,
    llm_mode TEXT NOT NULL DEFAULT 'off',
    llm_tokens_used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS map_nodes (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    node_type TEXT NOT NULL,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    plus_code TEXT NOT NULL,
    elevation_m REAL NOT NULL,
    flood_depth_m REAL NOT NULL DEFAULT 0.0,
    drainage_rate REAL NOT NULL DEFAULT 0.05,
    capacity INTEGER NOT NULL DEFAULT 0,
    occupancy INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS map_edges (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    from_node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
    to_node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
    road_name TEXT NOT NULL,
    distance_km REAL NOT NULL,
    base_travel_min REAL NOT NULL,
    max_safe_depth_m REAL NOT NULL,
    current_depth_m REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL DEFAULT 'OPEN'
);

CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    trace_id TEXT NOT NULL,
    node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
    source_type TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    category TEXT NOT NULL,
    severity_score INTEGER NOT NULL,
    priority TEXT NOT NULL,
    affected_count INTEGER NOT NULL DEFAULT 1,
    needed_sku TEXT NOT NULL,
    needed_qty INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'NEW',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inventory_items (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    depot_node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
    sku TEXT NOT NULL,
    category TEXT NOT NULL,
    qty_available INTEGER NOT NULL,
    qty_reserved INTEGER NOT NULL DEFAULT 0,
    min_threshold INTEGER NOT NULL DEFAULT 10,
    is_cold_chain INTEGER NOT NULL DEFAULT 0,
    max_transit_min INTEGER NOT NULL DEFAULT 999,
    UNIQUE(scenario_id, depot_node_id, sku)
);

CREATE TABLE IF NOT EXISTS suppliers (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    supplier_type TEXT NOT NULL,
    sku TEXT NOT NULL,
    qty_available INTEGER NOT NULL,
    unit_cost_inr REAL NOT NULL DEFAULT 0.0,
    lead_time_min INTEGER NOT NULL DEFAULT 30
);

CREATE TABLE IF NOT EXISTS vehicles (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    callsign TEXT NOT NULL,
    vehicle_type TEXT NOT NULL,
    current_node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    capacity_kg INTEGER NOT NULL,
    max_wading_m REAL NOT NULL,
    fuel_pct REAL NOT NULL DEFAULT 100.0,
    cold_chain_capable INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'IDLE'
);

CREATE TABLE IF NOT EXISTS allocations (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    incident_id TEXT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    depot_node_id TEXT NOT NULL REFERENCES map_nodes(id) ON DELETE CASCADE,
    sku TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'RESERVED',
    idempotency_key TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS dispatches (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    trace_id TEXT NOT NULL,
    incident_id TEXT NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
    vehicle_id TEXT NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
    allocation_id TEXT NOT NULL REFERENCES allocations(id) ON DELETE CASCADE,
    primary_route_json TEXT NOT NULL,
    backup_route_json TEXT NOT NULL,
    current_waypoint_idx INTEGER NOT NULL DEFAULT 0,
    eta_min REAL NOT NULL,
    risk_score REAL NOT NULL,
    google_maps_url TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'AWAITING_APPROVAL',
    reroute_count INTEGER NOT NULL DEFAULT 0,
    idempotency_key TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    dispatch_id TEXT NOT NULL REFERENCES dispatches(id) ON DELETE CASCADE,
    rules_triggered_json TEXT NOT NULL,
    risk_summary TEXT NOT NULL,
    brief_text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING',
    decided_by TEXT,
    decision_note TEXT,
    idempotency_key TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    decided_at TEXT
);

CREATE TABLE IF NOT EXISTS agent_executions (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    trace_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    message_type TEXT NOT NULL,
    execution_mode TEXT NOT NULL,
    status TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    tokens_used INTEGER NOT NULL DEFAULT 0,
    input_summary TEXT NOT NULL,
    output_summary TEXT NOT NULL,
    error_msg TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    trace_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS idempotency_records (
    idempotency_key TEXT PRIMARY KEY,
    operation_type TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_nodes_scenario ON map_nodes(scenario_id);
CREATE INDEX IF NOT EXISTS idx_edges_scenario ON map_edges(scenario_id, status);
CREATE INDEX IF NOT EXISTS idx_incidents_scenario ON incidents(scenario_id, priority, status);
CREATE INDEX IF NOT EXISTS idx_inventory_scenario ON inventory_items(scenario_id, depot_node_id);
CREATE INDEX IF NOT EXISTS idx_dispatches_scenario ON dispatches(scenario_id, status);
CREATE INDEX IF NOT EXISTS idx_approvals_scenario ON approvals(scenario_id, status);
CREATE INDEX IF NOT EXISTS idx_executions_scenario ON agent_executions(scenario_id, trace_id, agent_id);
CREATE INDEX IF NOT EXISTS idx_audit_scenario ON audit_logs(scenario_id, created_at);
"""
