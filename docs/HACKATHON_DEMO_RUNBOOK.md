# RESQ SWARM — Five-Minute Hackathon Demo Runbook

## 1. Demo Overview

**RESQ SWARM** is an autonomous flood-emergency response and supply-chain logistics command system coordinated by **1 central orchestrator (`00`) + 18 specialist agents (`01–18`)** (19 registered components).

This demo proves 10 end-to-end capabilities in under 5 minutes using **100% deterministic local simulation (`LLM_MODE=off`)**:
1. Simulated flood disaster state (**Operation Adyar Lifeline**, Chennai Adyar River Basin).
2. Unstructured SOS ingestion & automated triage (`01`, `04`).
3. Multi-agent collaboration across sensing, supply chain, fleet, routing, and governance (`00–18`).
4. ACID depot inventory reservation (`06`, `11`).
5. Terrain/cold-chain fleet matching (`12`) and NetworkX primary + backup routing (`13`), followed by cold-chain validation (`10`).
6. Mandatory Human-in-the-Loop (HITL) pre-dispatch approval (`15`, `17`).
7. Live dynamic road closure (`Close Velachery Rd`) while dispatches are `EN_ROUTE` (`03`).
8. Real-time NetworkX rerouting onto alternate corridors (`13`, `14`) with persistent reroute KPI tracking (`18`).
9. Relief delivery completion, vehicle release, and stock settlement (`14`, `16`).
10. Full execution provenance (`agent_executions` + `audit_logs`).

---

## 2. Seeded Scenario Details (Simulated Data)

- **Scenario ID**: `flood-adyar-01` (*Operation Adyar Lifeline — Chennai Adyar River Basin*)
- **Note**: All node flood depths, road statuses, inventory counts, suppliers, vehicles, and SOS distress calls are **synthetic simulated hackathon data** seeded deterministically by [seed.py](file:///d:/Vibe%20Coding/H2S/backend/app/db/seed.py).
- **Network Topology**: 14 nodes (3 Depots, 2 Hospitals, 3 Flood Shelters, 3 Suppliers, 3 Road Junctions) and 34 directed corridors (`E01–E17` bidirectional), with offline Open Location Codes (Plus Codes).
- **Seeded Fleet (5 units)**: `BOAT-01` (`2.50m` wading), `TRUCK-01` (`0.85m`, cold-chain), `AMB-01` (`0.45m`, cold-chain), `TRUCK-02` (`0.85m`), `DRONE-01` (`9.99m`, `25kg`, cold-chain).
- **Seeded Incidents (2)**:
  - `INC-SEED-01` (`SHELTER-VELACHERY`, `P0`, `8× INSULIN_COLD_BOX`, cold-chain <= `25 min`).
  - `INC-SEED-02` (`SHELTER-SAIDAPET`, `P1`, `30× WATER_CAN_20L`).

---

## 3. Startup Instructions

Open two PowerShell terminals in `d:\Vibe Coding\H2S`:

### Terminal 1 — Backend (FastAPI on `127.0.0.1:8000`)
```powershell
cd "d:\Vibe Coding\H2S\backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
*(Run via `python.exe -m uvicorn` directly so Windows App Control does not block `.venv\Scripts\uvicorn.exe`.)*

### Terminal 2 — Frontend (Vite + React on `127.0.0.1:5173`)
```powershell
cd "d:\Vibe Coding\H2S\frontend"
npm run dev -- --host 127.0.0.1 --port 5173
```

Open **`http://127.0.0.1:5173`** at `1440×900` (or full screen). Click **`Reset`** once before stepping on stage to confirm `Tick 0`, `READY`, and `Agent Runs: 0`.

---

## 4. Exact Five-Minute Presentation Sequence

### 0:00–0:30 — Problem & Scenario Introduction
- **What the presenter says**:
  > "During urban floods like Chennai's Adyar Basin, dispatchers face three failures at once: noisy SOS texts, rapidly closing roads, and perishable medical supplies like insulin. RESQ SWARM solves this with 18 specialised Python agents coordinated by a central orchestrator—running deterministically offline with zero paid API dependencies, plus optional Gemini support."
- **What the presenter clicks**:
  - Point to the header (`RESQ SWARM`, `Operation Adyar Lifeline`, `Tick 0`, `AI Mode: OFFLINE DETERMINISTIC`) and click **`Reset`** if not already at `Tick 0`.
- **What judges should observe**:
  - Live Operations Map showing depots (blue), hospitals (rose), shelters (amber), suppliers (violet), vehicles (teal), and green open corridors (`Open: 16 · Waterlogged: 1 · Closed: 0`).
- **Expected KPIs**:
  - `Active Incidents: 2` | `Units Allocated: 0` | `Pending Approvals: 0` | `Active Dispatches: 0` | `Delivered: 0` | `Rerouted: 0` | `Closed Roads: 0` | `Agent Runs: 0`.

---

### 0:30–1:15 — SOS Intake & Emergency Triage
- **What the presenter says**:
  > "A hospital reports flooding and urgent trauma casualties. Watch our intake, triage, inventory, fleet, NetworkX routing, and cold-chain agents process both the new SOS and existing shelter emergencies."
- **What the presenter clicks**:
  1. Click **`SOS & Logistics`** tab in the Command Panel.
  2. Click the **`Adyar Trauma SOS`** preset button (populates *"Adyar hospital flooded, 20 injured patients need trauma kits urgently"* and selects `HOSP-ADYAR`).
  3. Click **`Dispatch Swarm`**.
- **What judges should observe**:
  - Green confirmation banner (`"SOS ingested and processed by swarm."`).
  - `Incidents (3)` now lists the new `HOSP-ADYAR` `TRAUMA_KIT` request (`ALLOCATED`) alongside `INC-SEED-01` (`INSULIN_COLD_BOX`) and `INC-SEED-02` (`WATER_CAN_20L`).
  - **Crucial safety point**: `Active Dispatches` is `3`, yet **zero vehicles are moving** because `15.HumanApprovalGateAgent` holds every mission at `AWAITING_APPROVAL`.
- **Expected KPIs**:
  - `Active Incidents: 3` | `Units Allocated: 48` (`8 + 30 + 10`) | `Pending Approvals: 3` | `Active Dispatches: 3` | `Agent Runs: 15`.

---

### 1:15–2:00 — Agent Swarm Collaboration & Resource Allocation
- **What the presenter says**:
  > "Notice every metric comes from real Python execution—not simulated statuses. Let's inspect the 19 registered components and exact execution durations."
- **What the presenter clicks**:
  1. Click **`Swarm (19)`** tab.
  2. Scroll briefly through **`00 · COORDINATOR (SwarmOrchestratorAgent)`**, the **18 Specialist Agents (`01–18`)**, and the **Execution Trace** list.
  3. *(Optional quick check)* Click **`SOS & Logistics`** to briefly highlight `Depot Inventory` (`qty_reserved` updated atomically) and `Registered Relief Suppliers (3)` (`₹0 NGO` vs commercial).
- **What judges should observe**:
  - `00.SwarmOrchestratorAgent` clearly separated from `01–18`.
  - Real `ms` durations and `DETERMINISTIC` / `SUCCESS` rows in Execution Trace (e.g., `11.ResourceAllocationAgent`, `12.FleetAssignmentAgent`, `13.DynamicRouteAgent`, `10.ColdChainComplianceAgent` verifying `INSULIN_COLD_BOX <= 25m` after routing and before approval).
- **Expected KPIs**:
  - Unchanged (`Units Allocated: 48`, `Pending Approvals: 3`, `Agent Runs: 15`).

---

### 2:00–2:45 — Mandatory Human Approval & Dispatch
- **What the presenter says**:
  > "Autonomous systems should assist, not bypass human command. Every staged convoy shows its target Plus Code, vehicle wading limit, primary and backup NetworkX routes, and triggered policy rules before a single vehicle rolls."
- **What the presenter clicks**:
  1. Click **`Approvals`** tab (`Approvals 3`).
  2. Point out the card details (`Target`, `Vehicle`, `Allocation`, `Primary` & `Backup` routes, `Rules`, `Brief`).
  3. Click **`Approve Dispatch`** on all 3 pending approval cards (`APR-*`).
- **What judges should observe**:
  - Each approval moves into `Recent Decisions` (`APPROVED`), `Pending Approvals` drops `3 → 0`, and blue/cyan route polylines stay active on the map as vehicles move to `EN_ROUTE`.
  - *(Optional 15-second bonus if time permits)*: Mention that **`Reject & Release Stock`** atomically restores reserved inventory back to `qty_available` and returns `409 Conflict` if someone tries to re-approve a rejected mission.
- **Expected KPIs**:
  - `Pending Approvals: 0` | `Active Dispatches: 3` | `Units Allocated: 48` | `Delivered: 0`.

---

### 2:45–3:45 — Unexpected Road Closure & Dynamic NetworkX Rerouting
- **What the presenter says**:
  > "Now our convoys are rolling—and suddenly Velachery Main Road floods and closes. Watch our road-closure detector and NetworkX pathfinder recalculate safe detours live."
- **What the presenter clicks**:
  1. Click **`Close Velachery Rd`** in the top bar.
  2. Point out the red dotted closed corridor on the map (`Closed Roads: 2`).
  3. Click **`Step Tick (+1)`** once (wait ~0.5s for refresh).
- **What judges should observe**:
  - On the map, Velachery Main Road turns red dotted (`CLOSED`), and `DRONE-01` + `TRUCK-02` routes turn **magenta (`Rerouted`)** via `JUNC-KATHIPARA` (`Kathipara Cloverleaf`).
  - Rising floodwaters at Saidapet Shelter also trigger `05.EvacuationZoneAgent` (`INC-EVAC-*`, `45× MRE_FOOD_PACK`), demonstrating continuous situational awareness (`Pending Approvals: 1`).
- **Expected KPIs (after Tick 1)**:
  - `Closed Roads: 2` (or `4` as Saidapet rises) | `Rerouted: 2` | `Delivered: 1` (1-hop/fast leg completes or advances) | `Units Allocated: 93`.

---

### 3:45–4:30 — Delivery Completion & Updated KPIs
- **What the presenter says**:
  > "As we advance the remaining simulation ticks, vehicles navigate their rerouted corridors, complete deliveries, release fleet capacity, and resolve the incidents."
- **What the presenter clicks**:
  1. Click **`Step Tick (+1)`** 4 more times (to `Tick 5`, ~0.5s between clicks).
  2. Click **`SOS & Logistics`** tab and scroll to **Dispatches & Routes** so judges see `REROUTED ×1` + `DELIVERED` badges and `Open in Google Maps ↗`.
- **What judges should observe**:
  - `Delivered: 3`, `Rerouted: 2` (**persisted even after `DELIVERED`**), `Active Incidents: 1` (`3 resolved`), `Closed Roads: 4`, `Agent Runs: 85`.
- **Expected KPIs (at Tick 5)**:
  - `Active Incidents: 1 (3 resolved)` | `Units Allocated: 45` (new `INC-EVAC` reserved) | `Pending Approvals: 1` | `Active Dispatches: 1` | `Delivered: 3` | `Rerouted: 2` | `Closed Roads: 4` | `Agent Runs: 85`.

---

### 4:30–5:00 — Architecture, Safety, Auditability & Impact
- **What the presenter says**:
  > "Notice the `Rerouted: 2` KPI stayed accurate even after delivery completed—backed by persistent SQLite audit logs and 22 automated tests covering concurrency, invalid state transitions, and AI fallback. RESQ SWARM runs completely offline on zero budget, keeps humans in control of every relief dispatch, and scales cleanly across any city road network."
- **What the presenter clicks**:
  - Click **`Swarm (19)`** tab and filter Execution Trace by `Status: SUCCESS` or `14.DispatchExecutionAgent` to show `DISPATCH_REROUTED` / `Stepped ... rerouted=..., delivered=...` records.

---

## 5. Expected KPI Progression Summary

| Stage | Tick | Active Inc (Resolved) | Units Alloc | Pending Approvals | Active Dispatches | Delivered | Rerouted | Closed Roads | Agent Runs |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Initial Reset** | `0` | `2 (0)` | `0` | `0` | `0` | `0` | `0` | `0` | `0` |
| **After Adyar SOS** | `0` | `3 (0)` | `48` | `3` | `3` | `0` | `0` | `0` | `15` |
| **After 3 Approvals** | `0` | `3 (0)` | `48` | `0` | `3` | `0` | `0` | `0` | `15` |
| **After Close Velachery Rd** | `0` | `3 (0)` | `48` | `0` | `3` | `0` | `0` | `2` | `25` |
| **After 5× Step Tick (+1)** | `5` | `1 (3)` | `45` | `1` | `1` | `3` | `2` | `4` | `85` |

---

## 6. Backup Procedures & Troubleshooting

| Failure Scenario | Immediate Mitigation / Backup Action |
| :--- | :--- |
| **Backend fails to start (`WinError 10048` port in use)** | Port `8000` is already occupied. Check with `Get-NetTCPConnection -LocalPort 8000` or probe `http://127.0.0.1:8000/api/v1/health`. If stale, stop the old Python process and restart `uvicorn`. |
| **Backend blocked by Windows App Control (`uvicorn.exe` error)** | Always launch via `.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`, never `.venv\Scripts\uvicorn.exe`. |
| **Frontend fails to start or blank page** | Confirm Node `v24+` and run `npm run build` in `frontend/` to verify compilation; serve built bundle via `npm run preview -- --port 5173` if `vite` dev HMR hits port conflict. |
| **Slow scenario execution or rapid-click ignored** | Each `Step Tick (+1)` takes `~1.5–2.2s` end-to-end while buttons disable (`busy=true`). Wait for the green `"Advanced simulation by 1 tick."` banner before clicking again, or use **`Auto-Run (2s)`**. |
| **Failed Gemini connection / rate limit** | Primary demo uses `LLM_MODE=off` (zero external AI calls). If testing with Gemini enabled and a failure occurs, `GeminiGateway` automatically switches to deterministic fallback (`GEMINI_FALLBACK`) within 8s without interrupting the demo. |
| **Unexpected API error / incorrect initial state** | Click **`Reset`** in the header (calls `POST /api/v1/scenarios/reset`). If SQLite is locked or corrupted, stop backend, delete `backend/data/flood_swarm.db*`, and restart backend to re-seed cleanly. |
| **Offline venue Wi-Fi (OSM map tiles blank)** | Leaflet falls back automatically to the `#020617` dark tactical grid while all nodes, roads, flood rings, NetworkX routes, and vehicles remain 100% visible and interactive. |

---

## 7. Known Limitations

1. **Pre-Approval Road Closures**: Closing Velachery Road *before* clicking `Approve Dispatch` will re-evaluate routes only once dispatches are `EN_ROUTE` (or on next staging). Follow the runbook order (**Approve → Close Velachery Rd → Step Tick**).
2. **Corridors vs. Directed Segments**: The map header counts bidirectional road corridors (`Closed: 1` -> `2`), while the KPI strip counts directed SQLite `map_edges` (`Closed Roads: 2` -> `4`, 2 directed edges per corridor).
3. **Supplier Agents (`08`, `09`) Not Triggered by Default**: Because seeded depot inventories exceed the initial 3 incident quantities, `08.SupplierDiscoveryAgent` and `09.ProcurementReplenishmentAgent` show `0` runs during the standard 5-minute script unless `DEPOT_STOCKOUT` chaos is injected (both are verified in `pytest`).
4. **Live Gemini API**: Optional and disabled by default (`LLM_MODE=off`); live Gemini calls require a valid `GEMINI_API_KEY` in `.env`.

---

## 8. Pre-Stage Demo Readiness Checklist

- [ ] Backend running cleanly on `http://127.0.0.1:8000` (`GET /api/v1/health` returns `19/19` components, `llm_mode="off"`).
- [ ] Frontend running cleanly on `http://127.0.0.1:5173` with zero browser console errors.
- [ ] Clicked **`Reset`** once (`Tick 0`, `Active Incidents: 2`, `Agent Runs: 0`).
- [ ] Browser zoom at `100%` (`1440×900` or `1920×1080`), **Approvals** tab ready, `Auto-Run` paused.
- [ ] `pytest -v` (`22 passed`) and `npm run build` verified prior to presentation.
