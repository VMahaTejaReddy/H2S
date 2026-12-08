# RESQ SWARM

**Autonomous Multi-Agent Flood Emergency Response & Supply Chain Logistics Swarm**

RESQ SWARM coordinates **1 central orchestrator (`00`) and 18 specialised agents (`01–18`)** (19 registered components) to transform noisy flood distress reports into validated supply reservations, terrain-matched fleet assignments, dynamic `NetworkX` routes, and human-approved relief dispatches—running **100% locally and deterministically without paid APIs**, with optional Google Gemini integration.

---

## A. Project Overview

### Problem Statement
During sudden-onset urban floods, emergency operations centres simultaneously battle four coupled failures:
1. Unstructured, duplicate citizen SOS messages lacking standardized addresses.
2. Rapidly submerging road corridors that sever active relief routes mid-transit.
3. Scarce, unevenly distributed depot inventory and perishable cold-chain medicines (e.g., insulin).
4. High-stakes dispatch risks where autonomous systems must never bypass human accountability.

### Proposed Solution & Real-World Relevance
RESQ SWARM models flood response as a deterministic, event-driven multi-agent pipeline backed by ACID SQLite transactions, `NetworkX` flood-aware routing, offline Open Location Codes (Plus Codes), and a mandatory Human-in-the-Loop (HITL) approval gate. Every agent execution is timed and persisted in SQLite (`agent_executions` and `audit_logs`) with zero fabricated metrics.

---

## B. Key Capabilities

- **SOS Intake & Deduplication** (`01.SosIntakeAgent`): Parses unstructured distress text (optional Gemini JSON extraction + regex fallback) and deduplicates matching active requests.
- **Flood & Road-Risk Assessment** (`02.FloodHydrologyAgent`, `03.RoadClosureDetectionAgent`, `05.EvacuationZoneAgent`): Simulates discrete node water-depth progression, classifies roads (`OPEN`, `WATERLOGGED`, `CLOSED`), and flags inundated shelters/hospitals.
- **Emergency Triage** (`04.TriageSeverityAgent`): Scores urgency (`0–100`) and assigns `P0–P3` priority tiers.
- **Demand Forecasting & Inventory Ledger** (`07.DemandForecastAgent`, `06.InventoryLedgerAgent`): Projects 6-hour relief burn rates and executes idempotent, ACID stock reservations and rejection rollbacks.
- **Supplier Discovery & Replenishment** (`08.SupplierDiscoveryAgent`, `09.ProcurementReplenishmentAgent`): Uses `NetworkX` reachability to filter flood-isolated suppliers and rank NGO/commercial hubs by cost and lead time.
- **Resource Allocation & Fleet Assignment** (`11.ResourceAllocationAgent`, `12.FleetAssignmentAgent`): Allocates priority-ordered supplies and matches vehicles (`RESCUE_BOAT`, `HIGH_CLEARANCE_TRUCK`, `AMBULANCE`, `CARGO_DRONE`) by payload, cold-chain support, fuel, and wading depth.
- **Flood-Safe Routing & Cold-Chain Validation** (`13.DynamicRouteAgent`, `10.ColdChainComplianceAgent`): Computes primary and backup `NetworkX` routes, generates Google Maps driver handoff links, and validates cold-chain transit SLAs prior to dispatch approval.
- **Mandatory Human Approval Gate** (`15.HumanApprovalGateAgent`, `17.ResponderCommsAgent`): Blocks every staged dispatch at `AWAITING_APPROVAL` until an operator submits `APPROVED` or `REJECTED` (with automatic stock/vehicle release on rejection and `409 Conflict` protection against invalid state transitions).
- **Dynamic Rerouting & Telemetry Watchdog** (`14.DispatchExecutionAgent`, `16.TelemetryWatchdogAgent`): Detects newly closed edges ahead of `EN_ROUTE` vehicles, computes live `NetworkX` detours, tracks persistent reroute counts, and settles deliveries.
- **Audit & KPI Analytics** (`18.AuditAnalyticsAgent`): Aggregates real SQLite metrics (`open_incidents`, `delivered_dispatches`, `rerouted_dispatches`, `closed_roads`, `total_agent_runs`, `avg_agent_duration_ms`) and writes immutable `audit_logs`.

---

## C. Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 18, Vite, TypeScript, Tailwind CSS |
| **Maps** | Leaflet + OpenStreetMap tiles *(with dark grid offline fallback)* + offline Open Location Code (Plus Codes) |
| **Backend** | Python 3.11+ (verified on 3.14.7), FastAPI, Uvicorn, Pydantic v2, httpx |
| **Graph Routing** | Python `NetworkX` (`nx.DiGraph`, shortest-path with flood risk weights) |
| **Database** | SQLite (WAL mode via `aiosqlite`, `BEGIN IMMEDIATE` transactions, 13 tables) |
| **Optional AI** | Google Gemini REST API (`gemini-2.5-flash` via `x-goog-api-key` header, disabled by default) |

---

## D. Architecture Overview

- **Frontend Command Centre (`frontend/src/`)**: Polls `GET /api/v1/scenarios/{id}/snapshot`, renders the interactive Leaflet tactical map, exposes SOS intake & chaos simulation controls, surfaces the mandatory HITL Approval Queue, and displays live `00 + 01–18` execution logs.
- **Backend API & Orchestration (`backend/app/`)**: FastAPI REST gateway (`main.py`), lightweight in-process `EventDispatcher` (`core/dispatcher.py`), `BaseAgent` telemetry wrapper (`core/base_agent.py`), and `build_swarm_orchestrator` (`agents/registry.py`).
- **Database (`backend/app/db/`)**: Local SQLite WAL store (`schema.py`, `database.py`, `seed.py`) with `idempotency_records` ensuring transaction-safe retries.
- **External Integrations**: Optional backend-only Google Gemini REST API (`core/gemini_gateway.py`) and optional OpenStreetMap tile CDN in Leaflet.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for Mermaid diagrams and detailed workflows.

---

## E. Agent Architecture (19 Registered Components)

`00.SwarmOrchestratorAgent` coordinates **18 specialist agents (`01–18`)** across four tiers:

1. **Tier 1 — Sensing, Flood Hydrology & Triage**: `01.SosIntakeAgent`, `02.FloodHydrologyAgent`, `03.RoadClosureDetectionAgent`, `04.TriageSeverityAgent`, `05.EvacuationZoneAgent`.
2. **Tier 2 — Supply Chain & Cold-Chain**: `06.InventoryLedgerAgent`, `07.DemandForecastAgent`, `08.SupplierDiscoveryAgent`, `09.ProcurementReplenishmentAgent`, `10.ColdChainComplianceAgent` *(runs post-allocation & post-routing, pre-approval)*.
3. **Tier 3 — Allocation, Fleet & NetworkX Routing**: `11.ResourceAllocationAgent`, `12.FleetAssignmentAgent`, `13.DynamicRouteAgent`, `14.DispatchExecutionAgent`.
4. **Tier 4 — Governance, Telemetry, Comms & Audit**: `15.HumanApprovalGateAgent`, `16.TelemetryWatchdogAgent`, `17.ResponderCommsAgent`, `18.AuditAnalyticsAgent`.

If `12.FleetAssignmentAgent` or `13.DynamicRouteAgent` cannot assign a vehicle or flood-safe path for a reserved allocation, `00.SwarmOrchestratorAgent` automatically rolls back the reservation via `06.InventoryLedgerAgent` and logs `ALLOCATION_ROLLED_BACK`.

See [docs/AGENT_REFERENCE.md](docs/AGENT_REFERENCE.md) for the complete 19-component input/output matrix.

---

## F. Installation and Startup

### Prerequisites
- Python 3.11+ (tested with Python 3.14.7)
- Node.js 20+ and npm

### 1. Backend Setup & Run
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 2. Frontend Setup & Run
```powershell
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

Open **`http://127.0.0.1:5173`** in your browser.

### 3. Environment Variables (Optional)
Copy `.env.example` to `.env` only if enabling optional Gemini mode:
- `GEMINI_API_KEY` *(default empty — offline deterministic mode)*
- `GEMINI_MODEL` *(default `gemini-2.5-flash`)*
- `LLM_MODE` *(`off` default; `gemini` only activates if `GEMINI_API_KEY` is non-empty)*
- `DATABASE_PATH` *(default `backend/data/flood_swarm.db`)*
- `CORS_ORIGINS` *(default `http://localhost:5173,http://127.0.0.1:5173`)*

### 4. Run Automated Tests & Frontend Build
```powershell
# Backend suite (22 tests)
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend TypeScript check & production build
cd ..\frontend
npm run build
```

---

## G. Gemini Configuration & Deterministic Fallback

- **Gemini is strictly optional and disabled by default (`LLM_MODE=off`)**.
- All API keys are read exclusively on the backend (`backend/app/config.py`) and transmitted only via the `x-goog-api-key` header (`backend/app/core/gemini_gateway.py`). Zero credentials exist in frontend code or API responses.
- If `GEMINI_API_KEY` is missing, invalid (`401`), rate-limited (`429`), timed out (`8.0s`), or returns malformed/hallucinated output, `01.SosIntakeAgent` and `17.ResponderCommsAgent` automatically fall back to deterministic regex/template logic (`GEMINI_FALLBACK`), and a 3-failure circuit breaker prevents stalled cycles.
- AI output is treated as untrusted data and can never approve dispatches, bypass inventory locks, or override flood-safe routing.

---

## H. Five-Minute Hackathon Demo

Follow the step-by-step presenter script, expected KPI table, and backup procedures in [docs/HACKATHON_DEMO_RUNBOOK.md](docs/HACKATHON_DEMO_RUNBOOK.md) (and slides in [RESQ_SWARM_HACKATHON_PRESENTATION.pptx](RESQ_SWARM_HACKATHON_PRESENTATION.pptx)):
1. Reset seeded scenario (**Operation Adyar Lifeline**, `Tick 0`).
2. Submit **`Adyar Trauma SOS`** → watch 19-component swarm allocate `48` units and hold `3` dispatches at `AWAITING_APPROVAL`.
3. Inspect `Swarm (19)` execution durations and approve the `3` staged dispatches in `Approvals`.
4. Click **`Close Velachery Rd`** while vehicles are `EN_ROUTE`, then step `5` ticks → observe live `NetworkX` rerouting (`Rerouted: 2`), evacuation alert detection, and completed deliveries (`Delivered: 3`, `Agent Runs: 85`).

---

## Screenshots & Visual Walkthrough

### 1. Baseline Command Centre (`Tick 0`, `READY`)
Initial simulated Chennai Adyar Basin network (`14` nodes, `34` directed corridors, `9` depot inventory items, `3` relief suppliers, `5` vehicles, `2` seeded incidents):

![Baseline Command Centre](docs/screenshots/01_command_centre.png)

### 2. SOS Intake & Mandatory Human Approval Gate (`Pending Approvals: 3`)
After submitting **Adyar Trauma SOS**, the swarm reserves `48` units across depots, computes `NetworkX` primary (cyan) and backup (dashed indigo) routes, validates cold-chain SLA margins, and holds all `3` dispatches at `AWAITING_APPROVAL`:

![Human Approval Queue](docs/screenshots/02_approval_queue.png)

### 3. Dynamic Road Closure & NetworkX Rerouting (`Close Velachery Rd`)
Closing `Velachery Main Road (E10)` while dispatches are `EN_ROUTE` triggers `03.RoadClosureDetectionAgent` and `13.DynamicRouteAgent` to compute live detours via `Kathipara Cloverleaf` (`Rerouted: 2`):

![Dynamic Road Closure and Rerouting](docs/screenshots/03_dynamic_reroute_map.png)

### 4. Live 19-Component Swarm Monitor (`00 + 01–18`)
Displays `00 · COORDINATOR (SwarmOrchestratorAgent)` separated from the `18` specialist agents (`01–18`), showing real SQLite `duration_ms` timings and filterable execution trace logs:

![Swarm 19 Component Monitor](docs/screenshots/04_swarm_monitor.png)

### 5. Completed Deliveries, Persistent Reroute KPI & Inventory Ledger (`Tick 5`)
All `3` approved dispatches reach `DELIVERED` (`Delivered: 3`, `Rerouted: 2` persisted, `Closed Roads: 4`, `Agent Runs: 85`), while `05.EvacuationZoneAgent` flags a new flood evacuation alert (`Pending Approvals: 1`):

![Final Delivery and Audit State](docs/screenshots/05_delivery_and_audit.png)

### 6. Mobile Responsive Command View (`390×844`)
Zero horizontal overflow, keyboard skip-link support, and accessible focus indicators across mobile and desktop viewports:

![Mobile Responsive Layout](docs/screenshots/06_mobile_responsive.png)

---

## I. Known Limitations

1. **Simulated Scenario Data**: All nodes, flood depths, road corridors, inventory, suppliers, vehicles, and SOS alerts represent a simulated Chennai Adyar Basin scenario (`flood-adyar-01`), not live government disaster feeds.
2. **No Production Operator Auth**: Designed as a single-operator local hackathon command console without user/JWT authentication.
3. **Single-Node SQLite**: Uses `BEGIN IMMEDIATE` WAL transactions for local concurrency safety rather than distributed multi-host writes.
4. **Live Gemini Endpoint Not Verified**: Offline mode (`off`), mocked HTTP 200 JSON/text parsing, and failure/fallback modes are tested (`22` passing tests), while live requests against Google's production Gemini endpoint have not been executed in this release.
5. **OpenStreetMap Tile Connectivity**: Base map street tiles require internet access to `tile.openstreetmap.org`; when offline, Leaflet falls back to the dark coordinate canvas while all vector overlays remain operational.
6. **In-Memory Gemini Cache**: `GeminiGateway` caches prompt hashes in process memory (cleared on backend restart).

---

## J. License

Released under the [MIT License](LICENSE).
