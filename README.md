# RESQ SWARM

**Autonomous Multi-Agent Flood Emergency Response & Supply Chain Logistics System**  
*1 Central Orchestrator (`00`) + 18 Specialised Agents (`01–18`) · Local-First Deterministic Execution · Mandatory Human-in-the-Loop Safety Gate*

> **Local-First Offline Core vs. Internet-Dependent Map Tiles**: All core emergency orchestration (`00`–`18`), SQLite ACID persistence, `NetworkX` flood-aware routing, Open Location Codes (Plus Codes), and Leaflet vector overlays (flood corridors, closures, vehicles, routes) run **100% locally offline with zero paid APIs** (`LLM_MODE=off`). Internet connectivity is required only to load the optional **OpenStreetMap** (`Street`) and **Esri World Imagery** (`Satellite`) background map tiles—or optional backend **Google Gemini** REST enrichment when enabled. When offline, the map remains usable on a dark grid canvas.

> **Simulation Notice**: RESQ SWARM currently operates on a deterministic simulated Chennai Adyar River Basin flood scenario (`flood-adyar-01`). It is a hackathon prototype and is **not** connected to live civic sensors or production emergency dispatch feeds.

---

## 1. Problem Statement & Why It Matters

During sudden-onset urban floods (such as monsoon flooding in coastal river basins), emergency operations centres face four simultaneous failures that directly cost lives and waste scarce relief stock:
1. **Unstructured, Duplicate SOS Reports**: Distress texts arrive without standardized street addresses while submerged landmarks delay triage.
2. **Dynamic Road Closures Mid-Dispatch**: Floodwaters rise dynamically, severing bridges and primary corridors while relief vehicles are already `EN_ROUTE`.
3. **Scarce & Perishable Inventory**: Critical supplies (cold-chain insulin, trauma kits, potable water) sit in uneven depots; concurrent allocations without ACID locking risk overselling or thermal spoilage.
4. **Accountability Under Pressure**: Autonomous dispatch into high-risk flooded corridors without human sign-off endangers rescue crews and cargo.

---

## 2. Proposed Solution — Problem-to-Solution Mapping

RESQ SWARM coordinates **19 registered components** (`00` central orchestrator + `01–18` specialist agents) over an ACID SQLite WAL database, `NetworkX` flood-aware routing, offline Open Location Codes (Plus Codes), and a mandatory human approval gate:

| Problem | RESQ SWARM solution |
| :--- | :--- |
| Unstructured emergency SOS | SOS intake and structured extraction (`01.SosIntakeAgent`, optional Gemini + regex fallback) |
| Flood progression | Flood hydrology simulation (`02.FloodHydrologyAgent` discrete node/edge depth stepper) |
| Blocked roads | Road closure detection (`03.RoadClosureDetectionAgent` marks `OPEN` / `WATERLOGGED` / `CLOSED`) |
| Emergency prioritization | `P0–P3` triage (`04.TriageSeverityAgent` deterministic urgency scoring `0–100`) |
| Evacuation coordination | Evacuation zone agent (`05.EvacuationZoneAgent` flags flooded/overcrowded shelters) |
| Resource shortages | Inventory ledger and demand forecasting (`06.InventoryLedgerAgent`, `07.DemandForecastAgent`) |
| Supplier discovery | `NetworkX` flood-reachable supplier discovery (`08.SupplierDiscoveryAgent`, `09.ProcurementReplenishmentAgent`) |
| Vehicle constraints | Fleet assignment (`12.FleetAssignmentAgent` checks wading depth, payload weight, cold-chain gear, fuel) |
| Unsafe dispatch | Human approval gate (`15.HumanApprovalGateAgent` blocks every dispatch at `AWAITING_APPROVAL`) |
| Route disruption | Dynamic route recalculation (`13.DynamicRouteAgent`, `14.DispatchExecutionAgent` `NetworkX` detours) |
| Delivery monitoring | Dispatch execution and telemetry (`14.DispatchExecutionAgent`, `16.TelemetryWatchdogAgent`) |
| Accountability | Audit and analytics (`18.AuditAnalyticsAgent`, `agent_executions`, `audit_logs`) |

---

## 3. Key Capabilities

- **19-Component Coordinated Swarm**: Real timed execution (`duration_ms` via `time.perf_counter()`) persisted in SQLite (`agent_executions`) — zero fabricated statuses.
- **ACID Inventory & Orphan Rollback**: `BEGIN IMMEDIATE` SQLite transactions + `idempotency_records` prevent overselling; unstageable allocations roll back automatically (`ALLOCATION_ROLLED_BACK`).
- **Post-Route Cold-Chain Validation**: `10.ColdChainComplianceAgent` checks `INSULIN_COLD_BOX` thermal transit limits (`<= 25 min`) **after** routing (`13`) and **before** dispatch approval (`14`/`15`).
- **Dynamic NetworkX Rerouting & Persistent KPI**: Mid-route closures trigger live `NetworkX` detours and increment `dispatches.reroute_count`, preserving unique reroute counts even after `DELIVERED`.
- **Zero-Cost Local-First Operation**: Works 100% offline with `LLM_MODE=off` and optional Google Gemini REST integration.

---

## 4. Architecture Overview

```mermaid
flowchart LR
    UI["React + Vite + TS + Tailwind + Leaflet"] <-->|"REST Polling (/snapshot)"| API["FastAPI (/api/v1/*)"]
    API --> ORCH["00.SwarmOrchestratorAgent"]
    ORCH <--> DISP["EventDispatcher + SQLite WAL (13 Tables)"]
    DISP <--> T1["Tier 1: Intake & Flood (01-05)"]
    DISP <--> T2["Tier 2: Supply & ColdChain (06-10)"]
    DISP <--> T3["Tier 3: Fleet & NetworkX Route (11-14)"]
    DISP <--> T4["Tier 4: HITL Gate, Comms & Audit (15-18)"]
    T1 & T4 -.->|"Optional (Backend Only)"| GEM["Google Gemini REST API (Free Tier)"]
```

- Detailed architecture & data flows: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Complete 19-component I/O specification: [docs/AGENT_REFERENCE.md](docs/AGENT_REFERENCE.md)
- Evaluation readiness matrix: [docs/AI_EVALUATION_READINESS.md](docs/AI_EVALUATION_READINESS.md)

---

## 5. All 19 Registered Components (1 Orchestrator + 18 Specialists)

- **Central Coordinator (`00`)**: `00.SwarmOrchestratorAgent` *(Deterministic)* — sequences Tier 1–4 execution, enforces priority order, and rolls back unstageable reservations.
- **Tier 1 — Sensing & Flood Hydrology (`01–05`)**:
  - `01.SosIntakeAgent` *(Hybrid: Optional Gemini + Regex Fallback)* — SOS parsing & deduplication
  - `02.FloodHydrologyAgent` *(Deterministic)* — discrete floodwater depth progression
  - `03.RoadClosureDetectionAgent` *(Deterministic)* — dynamic `OPEN` / `WATERLOGGED` / `CLOSED` edge transitions
  - `04.TriageSeverityAgent` *(Deterministic)* — `0–100` scoring & `P0–P3` priority assignment
  - `05.EvacuationZoneAgent` *(Deterministic)* — shelter/hospital flood & capacity alerts
- **Tier 2 — Supply Chain & Cold-Chain (`06–10`)**:
  - `06.InventoryLedgerAgent` *(Deterministic ACID)* — idempotent stock reserve & release
  - `07.DemandForecastAgent` *(Deterministic)* — 6-hour burn-rate forecasting
  - `08.SupplierDiscoveryAgent` *(Deterministic + NetworkX)* — flood-reachable NGO/wholesaler ranking
  - `09.ProcurementReplenishmentAgent` *(Deterministic)* — depot restock proposals
  - `10.ColdChainComplianceAgent` *(Deterministic)* — post-routing thermal SLA validation
- **Tier 3 — Allocation, Fleet & Routing (`11–14`)**:
  - `11.ResourceAllocationAgent` *(Deterministic)* — priority-sorted depot matching
  - `12.FleetAssignmentAgent` *(Deterministic + NetworkX)* — payload, cold-chain & wading clearance matching
  - `13.DynamicRouteAgent` *(Deterministic + NetworkX)* — flood-weighted primary & backup paths
  - `14.DispatchExecutionAgent` *(Deterministic)* — `AWAITING_APPROVAL` staging, waypoint stepping & live reroutes
- **Tier 4 — Governance, Telemetry, Comms & Audit (`15–18`)**:
  - `15.HumanApprovalGateAgent` *(Deterministic Policy)* — mandatory HITL gate & `409 Conflict` state guard
  - `16.TelemetryWatchdogAgent` *(Deterministic)* — fuel & flood-risk anomaly monitoring
  - `17.ResponderCommsAgent` *(Hybrid: Optional Gemini + Template Fallback)* — operator approval briefs with Plus Codes
  - `18.AuditAnalyticsAgent` *(Deterministic)* — live SQLite KPI aggregation & cycle audit trail

---

## 6. Technology Stack

| Layer | Stack |
| :--- | :--- |
| **Frontend** | React 18, Vite, TypeScript, Tailwind CSS |
| **Maps & Addressing** | Leaflet with **Street** (OpenStreetMap) / **Satellite** (Esri World Imagery) layer toggle *(dark grid fallback offline)* + pure-Python Open Location Code (Plus Codes) |
| **Backend & Routing** | Python 3.11+ (tested 3.14.7), FastAPI, Uvicorn, Pydantic v2, `NetworkX`, `httpx` |
| **Database** | SQLite (WAL mode via `aiosqlite`, 13 tables including `idempotency_records`) |
| **Optional AI** | Google Gemini REST API (`gemini-2.5-flash`, backend-only, disabled by default) |

---

## 7. AI, Gemini Integration & Google Services Usage

- **Google Services Integrated**:
  1. **Google Gemini REST API** (`gemini-2.5-flash` via `httpx` in [gemini_gateway.py](backend/app/core/gemini_gateway.py)): Optional backend-only integration used solely by `01.SosIntakeAgent` (structured JSON extraction) and `17.ResponderCommsAgent` (2-sentence operator briefs). Uses `x-goog-api-key` headers, SHA-256 caching, `15,000`-token cap, `8.0s` timeout, `_validate_gemini_sos()` strict schema checks, and a 3-failure circuit breaker. **Disabled by default (`LLM_MODE=off`)** with complete deterministic fallbacks. *Live Gemini production API calls have not been verified in this release (offline & mocked tests pass).*
  2. **Google Maps Deep-Link URLs** (`https://www.google.com/maps/dir/?api=1&...`): Plain zero-key external driver navigation links on dispatch cards (**not** a Google Maps Platform API integration).
- **Open Standards**: Leaflet + OpenStreetMap and pure-Python Plus Codes ([plus_code.py](backend/app/utils/plus_code.py)) are open-source / open-standard tools, not Google Cloud services.
- Full details: [docs/GOOGLE_SERVICES.md](docs/GOOGLE_SERVICES.md).

---

## 8. Human-in-the-Loop Safety & Database Transaction Design

- **Mandatory HITL Gate**: Every dispatch enters `AWAITING_APPROVAL` with a `PENDING` approval record; AI cannot authorize dispatches, modify inventory, or override `NetworkX` road closures.
- **Atomic Rollback & State Guards**: `REJECTED` decisions atomically release `qty_reserved` back to `qty_available` and free vehicles to `IDLE`. Conflicting state transitions (e.g., approving a `REJECTED` dispatch or rejecting a `DELIVERED` dispatch) return `HTTP 409 Conflict`.
- **Transaction Safety**: All stock locks, dispatches, and approvals execute inside `BEGIN IMMEDIATE` SQLite transactions wrapped by `DatabaseManager.execute_idempotent()` (`idempotency_records`).

---

## 9. Testing & Accessibility Verification

### Automated Test & Build Results
- **Backend Automated Tests**: `python -m pytest -v` → **22 passed, 0 failed** across `test_foundation.py` (`3`), `test_milestone2_agents.py` (`5`), `test_milestone3_e2e.py` (`5`), `test_milestone4_gemini.py` (`4` mocked/fallback), and `test_milestone4_hardening.py` (`5`).
- **Frontend Unit & Accessibility Source Tests**: `npm test` (`node --test src/utils/*.test.ts`) → **5 passed, 0 failed** (`2` utility/URL-safety tests + `3` structural accessibility tests in [accessibility.test.ts](frontend/src/utils/accessibility.test.ts) verifying `<html lang>`, landmarks, skip link, WAI-ARIA tablist/keyboard handlers, `aria-live` alerts, control labels, `role="progressbar"`, `aria-pressed`, and Leaflet SVG isolation).
- **Frontend Production Build**: `npm run build` (`tsc -b && vite build`) → **37 modules built cleanly**.
- **Continuous Integration**: [.github/workflows/ci.yml](.github/workflows/ci.yml) runs `python -m pytest -v`, `npm test`, and `npm run build` automatically on every push and pull request to `main`.

### Automated Live Browser DOM & Keyboard Audit (`http://127.0.0.1:5173/`)
Observed in an interactive Chromium browser pass (`0` console errors, `0` failed requests across `48` network calls):
- **Landmarks & Document Metadata**: `<html lang="en">`, `1` `<header>`, `1` `<main>`, `1` `<aside>`, and `1` `<h1>`.
- **Interactive Control Accessible Names**: Verified `14` visible baseline interactive controls (`Approvals` tab), `18` in `SOS & Logistics` (including explicit `aria-label` on `#sos-textarea` and `#Target location node`), and `2` in `Swarm (19)`.
- **Skip Link & Focus Management**: First `Tab` reveals `<a href="#command-panel">Skip to Command Panel</a>`; pressing `Enter` moves focus to `#command-panel` (`tabindex="-1"`).
- **WAI-ARIA Tablist (`#tab-approvals`, `#tab-logistics`, `#tab-swarm`)**: Verified `1` `role="tablist"`, `3` `role="tab"` elements, and full `ArrowRight` / `End` / `Home` keyboard switching updating `aria-selected` and visible `role="tabpanel"` content.
- **Progress Bars & Toggle State**: Verified `9 / 9` `[role="progressbar"]` inventory bars expose non-empty `aria-label`, `aria-valuemin="0"`, `aria-valuemax="100"`, and numeric `aria-valuenow`; verified **Street / Satellite** buttons toggle `aria-pressed` cleanly via `Enter` and `Space`.
- **Decorative Map Vector Isolation**: Verified `1 / 1` `.leaflet-overlay-pane svg` and `42 / 42` `.leaflet-overlay-pane path` elements carry `tabindex="-1"` and `aria-hidden="true"`, preventing keyboard tab traps.
- **Mobile Viewport (`390×844`)**: Measured `header`/`main` width `375.2px` and zero horizontal scroll overflow (`body` `x === 0` after horizontal wheel test).

> **Scope Disclaimer**: These checks verify automated DOM/ARIA structure, keyboard navigation, and mobile overflow locally; an external `axe-core` WCAG 2.1 AA audit and assistive screen-reader testing (NVDA / VoiceOver / JAWS) have **not** yet been completed, so full WCAG compliance is not claimed.

### Manual Keyboard & Screen-Reader Verification Checklist
- [x] Press `Tab` on initial load → confirm **Skip to Command Panel** becomes visible; press `Enter` → confirm focus jumps to the right Command Panel.
- [x] Press `ArrowRight`, `ArrowLeft`, `Home`, and `End` inside **Approvals / SOS & Logistics / Swarm (19)** tabs → confirm tab focus and visible panel switch together.
- [x] Toggle **Street / Satellite** on the map using `Enter` and `Space` → confirm visual focus ring and active `aria-pressed` state update.
- [x] Tab past Leaflet zoom `+`/`-` controls → confirm focus skips flood/route vector overlays (`tabindex="-1"`) without getting trapped.
- [ ] Run an external `axe-core` / Lighthouse accessibility scan on the built production bundle and archive the zero-critical-violation report.
- [ ] Complete end-to-end announcement testing with **NVDA** (Windows) or **VoiceOver** (macOS) for `aria-live="assertive"` dispatch alerts, `#sos-textarea`, and inventory `role="progressbar"` readouts.

---

## 10. Screenshots

### 1. Baseline Command Centre (`Tick 0`, `READY`)
Initial simulated Chennai Adyar Basin network (`14` nodes, `34` directed edges, `9` depot items, `3` relief suppliers, `5` fleet units, `2` seeded incidents):

![Baseline Command Centre](docs/screenshots/01_command_centre.png)

### 2. SOS Intake & Mandatory Human Approval Gate (`Pending Approvals: 3`)
After **Adyar Trauma SOS**, `48` units are reserved, primary (cyan) & backup (dashed indigo) `NetworkX` routes render, and all `3` dispatches pause at `AWAITING_APPROVAL`:

![Human Approval Queue](docs/screenshots/02_approval_queue.png)

### 3. Dynamic Road Closure & NetworkX Rerouting — Intermediate Run (`Close Velachery Rd`)
Closing `Velachery Main Road (E10)` triggers `03.RoadClosureDetectionAgent` and `13.DynamicRouteAgent` to compute live detours via `Kathipara Cloverleaf`. In this intermediate rehearsal state (after approving `2` of the `3` initial dispatches and advancing to `Tick 5`), `Delivered: 2`, `Rerouted: 1`, `Closed Roads: 4`, and `Agent Runs: 76`, while a new automated shelter evacuation alert remains gated at `Pending Approvals: 1`:

![Dynamic Road Closure and Rerouting](docs/screenshots/03_dynamic_reroute_map.png)

### 4. Live 19-Component Swarm Monitor (`00 + 01–18`, Full `Tick 5` Run)
Separates `00 · COORDINATOR (SwarmOrchestratorAgent)` from all `18` specialist agents (`01–18`) with measured `duration_ms` timings and filterable execution logs (`Delivered: 3`, `Rerouted: 2`, `Closed Roads: 4`, `Agent Runs: 85`):

![Swarm 19 Component Monitor](docs/screenshots/04_swarm_monitor.png)

### 5. Completed Deliveries, Persistent Reroute KPI & Inventory (Full `Tick 5` Run)
Approving all `3` initial dispatches before `Close Velachery Rd` drives every initial mission to `DELIVERED` (`Delivered: 3`, `Rerouted: 2` persisted, `Closed Roads: 4`, `Agent Runs: 85`) while `05.EvacuationZoneAgent` flags a new flood alert (`Pending Approvals: 1`):

![Final Delivery and Audit State](docs/screenshots/05_delivery_and_audit.png)

### 6. Mobile Responsive View (`390×844`)
Clean vertical stacking, visible focus indicators, and zero horizontal overflow:

![Mobile Responsive Layout](docs/screenshots/06_mobile_responsive.png)

### 7. Satellite Map View (`Street / Satellite` Layer Toggle, `Tick 2`)
Switching the map header toggle to **Satellite** overlays live flood zones, closed `Velachery Rd`, active vehicles, and `NetworkX` detours (`Tick 2`, `Delivered: 1`, `Rerouted: 2`, `Closed Roads: 2`, `Agent Runs: 46`) over high-resolution **Esri World Imagery** satellite terrain:

![Satellite Map View](docs/screenshots/07_satellite_view.png)

---

## 11. Installation, Startup & Demo Instructions

### Prerequisites
- Python `3.11+` (tested `3.14.7`) and Node.js `20+` (tested `v24.20.0`)

### Run Locally
```powershell
# Terminal 1 — Backend (FastAPI on port 8000)
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Frontend (Vite on port 5173)
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

Open **`http://127.0.0.1:5173`**. Follow the full 5-minute script and backup procedures in [docs/HACKATHON_DEMO_RUNBOOK.md](docs/HACKATHON_DEMO_RUNBOOK.md) (presentation deck: [RESQ_SWARM_HACKATHON_PRESENTATION.pptx](RESQ_SWARM_HACKATHON_PRESENTATION.pptx)).

### Run All Verification Commands
```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest -v
cd ..\frontend; npm test; npm run build
```

---

## 12. Known Limitations & Future Improvements

1. **Simulated Scenario Data**: All nodes, flood depths, stock, fleet, and SOS messages are simulated (`flood-adyar-01`), not live disaster feeds.
2. **No Operator Authentication**: Single-operator local console without user/JWT authentication or multi-role RBAC.
3. **Single-Node SQLite**: Uses `BEGIN IMMEDIATE` WAL locking for local concurrency rather than multi-host distributed writes.
4. **Live Gemini Endpoint Unverified**: Offline mode, mocked `200` responses, and `7` failure/fallback cases are tested; live calls to Google's production endpoint have not been verified.
5. **Public Map Tile Connectivity**: Street (`tile.openstreetmap.org`) and Satellite (`server.arcgisonline.com`) tiles require internet access (all vector routes, vehicles, and flood overlays continue working offline on the dark grid canvas).
6. **Future Roadmap**: WebSocket push via `EventDispatcher` hooks, live river-gauge/IoT feeds, commander RBAC, and live free-tier Gemini benchmarking.

---

## License

Released under the [MIT License](LICENSE).
