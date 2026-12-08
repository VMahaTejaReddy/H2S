# Flood Emergency & Supply Chain Logistics Swarm (RESQ-SWARM)

Autonomous multi-agent flood emergency response and supply-chain logistics system featuring **18 specialist agents (`01–18`) + 1 central orchestrator (`00`)** (**19 registered components**).

- **Local-First & Zero-Cost**: Core flood simulation, dynamic road closures, NetworkX primary/backup rerouting, ACID inventory reservations, and mandatory human-in-the-loop (HITL) dispatch approvals run completely offline with zero external API keys.
- **Optional Online Services**: Google Gemini API free tier (for unstructured SOS parsing in `01.SosIntakeAgent` and operator briefs in `17.ResponderCommsAgent`, with full deterministic fallbacks) and OpenStreetMap tiles via Leaflet.

## Run Locally

### 1. Backend (FastAPI on port `8000`)
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 2. Frontend (React + Vite + Tailwind + Leaflet on port `5173`)
```powershell
cd frontend
npm run dev
```

Open `http://127.0.0.1:5173` in your browser.

### 3. Automated Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
