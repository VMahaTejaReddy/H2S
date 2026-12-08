# RESQ SWARM — System Architecture

## 1. Architectural Overview

RESQ SWARM uses a **local-first modular monolith** organized around an in-process `EventDispatcher`, a central coordinator (`00.SwarmOrchestratorAgent`), **18 executable specialist agents (`01–18`)**, a shared flood-aware `NetworkX` graph engine, and an ACID SQLite WAL store.

```mermaid
flowchart TB
    subgraph FE ["Frontend (React + Vite + TypeScript + Tailwind CSS)"]
        MAP["FloodLeafletMap.tsx (Leaflet + OSM / Offline Grid)"]
        HITL["ApprovalQueue.tsx (Mandatory HITL Sign-Off)"]
        LOG["DispatchInventoryPanel.tsx (SOS, Dispatches, Inventory, Suppliers)"]
        OBS["AgentMatrixView.tsx (00 + 01-18 Status & Execution Trace)"]
    end

    subgraph BE ["Backend (Python + FastAPI + EventDispatcher)"]
        API["FastAPI Gateway (/api/v1/* + Consolidated /snapshot)"]
        DISP["EventDispatcher (In-Process Pub/Sub + agent_executions Persistence)"]
        ORCH["00.SwarmOrchestratorAgent"]

        subgraph T1 ["Tier 1: Sensing & Flood Hydrology"]
            A01["01.SosIntakeAgent (Hybrid)"]
            A02["02.FloodHydrologyAgent"]
            A03["03.RoadClosureDetectionAgent"]
            A04["04.TriageSeverityAgent"]
            A05["05.EvacuationZoneAgent"]
        end

        subgraph T2 ["Tier 2: Supply Chain & Cold-Chain"]
            A06["06.InventoryLedgerAgent (ACID)"]
            A07["07.DemandForecastAgent"]
            A08["08.SupplierDiscoveryAgent (NetworkX)"]
            A09["09.ProcurementReplenishmentAgent"]
            A10["10.ColdChainComplianceAgent"]
        end

        subgraph T3 ["Tier 3: Allocation, Fleet & Routing"]
            A11["11.ResourceAllocationAgent"]
            A12["12.FleetAssignmentAgent (NetworkX)"]
            A13["13.DynamicRouteAgent (NetworkX)"]
            A14["14.DispatchExecutionAgent"]
        end

        subgraph T4 ["Tier 4: Governance, Telemetry, Comms & Audit"]
            A15["15.HumanApprovalGateAgent"]
            A16["16.TelemetryWatchdogAgent"]
            A17["17.ResponderCommsAgent (Hybrid)"]
            A18["18.AuditAnalyticsAgent"]
        end
    end

    subgraph DATA ["Local Persistence & Optional Services"]
        DB[("SQLite WAL (13 Tables incl. idempotency_records)")]
        GEM["Optional Gemini REST API (x-goog-api-key + Fallback)"]
    end

    FE -->|"REST + 2s Auto-Run Polling"| API
    API --> ORCH
    API --> A15
    ORCH <--> DISP
    DISP <--> T1 & T2 & T3 & T4
    T1 & T2 & T3 & T4 --> DB
    DISP -->|"Measured duration_ms"| DB
    A01 -.->|"Optional JSON NLU"| GEM
    A17 -.->|"Optional Brief Text"| GEM
```

---

## 2. Component Responsibilities & Registry

- **Agent Registry ([registry.py](file:///d:/Vibe%20Coding/H2S/backend/app/agents/registry.py))**: `build_swarm_orchestrator(db, settings)` instantiates `00.SwarmOrchestratorAgent` and registers all 18 specialist agents (`01–18`) at FastAPI startup (`lifespan`), enabling `/api/v1/health` and `/api/v1/agents` to report live registration (`19/19`) and actual SQLite run statistics.
- **BaseAgent Telemetry ([base_agent.py](file:///d:/Vibe%20Coding/H2S/backend/app/core/base_agent.py))**: Every component inherits `BaseAgent.execute(AgentMessage)`, which times `run_logic()` via `time.perf_counter()`, records `SUCCESS`/`FAILED`, `execution_mode` (`DETERMINISTIC`, `GEMINI`, `GEMINI_FALLBACK`), `tokens_used`, `input_summary`, `output_summary`, and `error_msg` into `agent_executions`, and guards `sqlite3.IntegrityError` so invalid `scenario_id` calls surface domain errors cleanly.
- **EventDispatcher ([dispatcher.py](file:///d:/Vibe%20Coding/H2S/backend/app/core/dispatcher.py))**: Logs structured `AgentMessage` envelopes, notifies optional observer hooks (extensible for future WebSockets), and writes `agent_executions` rows.

---

## 3. Orchestrator Execution Model & Agent Dependency Flow

`00.SwarmOrchestratorAgent` executes deterministic stages based on trigger (`SOS_INTAKE`, `TICK`, `CHAOS_SURGE`):

```mermaid
flowchart LR
    TRIG(["Trigger: SOS_INTAKE / TICK / CHAOS_SURGE"]) --> A01["01.SosIntake (if SOS_INTAKE)"]
    TRIG --> A02["02.FloodHydrology (if TICK/CHAOS_SURGE)"]
    A01 & A02 --> A03["03.RoadClosureDetection"]
    A03 --> A05["05.EvacuationZone"]
    A05 --> A04["04.TriageSeverity"]
    A04 --> A07["07.DemandForecast"]
    A07 --> A06["06.InventoryLedger (AUDIT)"]
    A06 -->|"Shortage Detected"| A08["08.SupplierDiscovery"]
    A08 --> A09["09.ProcurementReplenishment"]

    A06 --> A11["11.ResourceAllocation (RESERVE)"]
    A11 --> A12["12.FleetAssignment"]
    A12 --> A13["13.DynamicRoute (NetworkX)"]
    A13 --> A10["10.ColdChainCompliance"]
    A10 --> A14["14.DispatchExecution (STAGE)"]
    A14 --> A15["15.HumanApprovalGate (PENDING)"]
    A15 --> A17["17.ResponderComms (Brief)"]

    A11 -.->|"No Vehicle or No Route"| RB["06.InventoryLedger (RELEASE) + Reset Incident to TRIAGED"]

    TRIG -->|"if TICK"| STEP["14.DispatchExecution (STEP_ACTIVE / Reroute)"]
    STEP --> A16["16.TelemetryWatchdog"]
    A17 & A16 --> A18["18.AuditAnalytics"]
```

---

## 4. End-to-End Key Workflows

### 4.1 SOS Intake to Delivery
1. `POST /api/v1/incidents/ingest` validates the payload and invokes `00.SwarmOrchestratorAgent` (`SOS_INTAKE`).
2. `01.SosIntakeAgent` parses the text (regex or validated Gemini JSON) and writes a `NEW` incident unless deduplicated.
3. `03`, `05`, and `04` update road closures, check shelter inundation, and triage `NEW` incidents (`P0–P3`).
4. `11.ResourceAllocationAgent` reserves depot stock atomically (`06.InventoryLedgerAgent`), `12.FleetAssignmentAgent` matches a capable vehicle using `build_flood_graph`, and `13.DynamicRouteAgent` computes primary + backup `NetworkX` routes and a Google Maps driver URL.
5. `10.ColdChainComplianceAgent` validates thermal SLA margins (`max_transit_min`) **after** routing and **before** staging.
6. `14.DispatchExecutionAgent` creates a `dispatches` record in `AWAITING_APPROVAL`, `15.HumanApprovalGateAgent` creates a `PENDING` approval card, and `17.ResponderCommsAgent` writes the operator brief.

### 4.2 Inventory Reservation, Idempotency & Rollback
- All stock mutations, dispatch creations, and approval decisions execute inside SQLite `BEGIN IMMEDIATE` transactions wrapped by `DatabaseManager.execute_idempotent()` (`idempotency_records`).
- Duplicate requests with matching `idempotency_key` and `operation_type` return the stored result without re-executing mutations; reusing a key across conflicting `operation_type` values raises `ValueError`.
- If `12` or `13` fails to match a vehicle or safe route for an allocated plan, `00.SwarmOrchestratorAgent` immediately calls `06.InventoryLedgerAgent.release_stock()`, restores the incident to `TRIAGED`, and logs `ALLOCATION_ROLLED_BACK`.

### 4.3 Human Approval Gate & Conflict Protection
- `POST /api/v1/approvals/{id}/decide` calls `HumanApprovalGateAgent.decide_approval`:
  - `APPROVED`: Transitions `approvals` → `APPROVED`, `dispatches` → `EN_ROUTE`, `vehicles` → `EN_ROUTE`, `allocations` → `IN_TRANSIT`.
  - `REJECTED`: Transitions `approvals` → `REJECTED`, `dispatches` → `REJECTED`, `vehicles` → `IDLE`, `incidents` → `ON_HOLD`, and atomically restores `inventory_items.qty_available` (`allocations.status = 'RELEASED'`).
  - Conflicting decisions (e.g., approving a `REJECTED` dispatch or rejecting a `DELIVERED` dispatch) raise `ConflictStateError` (`HTTP 409`).

### 4.4 Road Closure & Dynamic NetworkX Rerouting
- `02.FloodHydrologyAgent` updates node/edge water depths per tick; `03.RoadClosureDetectionAgent` transitions edges (`OPEN`, `WATERLOGGED`, `CLOSED`) when `current_depth_m >= max_safe_depth_m` or on `CLOSE_ROAD` chaos injection.
- During `STEP_ACTIVE`, `14.DispatchExecutionAgent` checks if the next edge (`route[idx] -> route[idx+1]`) is `CLOSED` or exceeds `vehicle.max_wading_m`. If blocked, it invokes `13.DynamicRouteAgent.compute_routes_for_vehicle`, updates `primary_route_json`, sets `status = 'REROUTED'`, increments `reroute_count = reroute_count + 1`, and writes `DISPATCH_REROUTED` to `audit_logs`.
- `18.AuditAnalyticsAgent.compute_kpis` counts `WHERE reroute_count > 0 OR status = 'REROUTED'`, preserving unique rerouted dispatch counts after `DELIVERED`.

---

## 5. Gemini Integration & Deterministic Fallback

- [gemini_gateway.py](file:///d:/Vibe%20Coding/H2S/backend/app/core/gemini_gateway.py) calls `generativelanguage.googleapis.com` exclusively from the backend using `x-goog-api-key` headers (`timeout=8.0s`).
- `01.SosIntakeAgent` wraps raw text in `<sos_text>` delimiters and strictly validates returned JSON via `_validate_gemini_sos()` (known node ID, valid SKU, clamped integers).
- Any missing key, HTTP error (`401`/`429`), timeout, network error, or invalid schema triggers `GEMINI_FALLBACK` and a 3-failure circuit breaker.

---

## 6. Database Persistence & Audit Trail

13 SQLite WAL tables ([schema.py](file:///d:/Vibe%20Coding/H2S/backend/app/db/schema.py)):
- **Domain & Graph**: `scenarios`, `map_nodes`, `map_edges`, `incidents`, `inventory_items`, `suppliers`, `vehicles`
- **Operations & Governance**: `allocations`, `dispatches` (including `reroute_count`), `approvals`, `idempotency_records`
- **Observability**: `agent_executions`, `audit_logs`
