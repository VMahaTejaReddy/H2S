# Flood Emergency & Supply Chain Logistics Swarm

Autonomous multi-agent flood emergency response and supply-chain logistics system featuring **18 specialist agents (`01–18`) + 1 central orchestrator (`00`)** (19 registered components).

- **Local-First & Zero-Cost**: Core flood simulation, dynamic road closures, NetworkX rerouting, ACID inventory reservations, and human-in-the-loop approvals work completely offline with zero external API keys.
- **Optional Online Services**: Google Gemini API free tier (for unstructured SOS parsing and operator approval briefs, with deterministic fallbacks) and OpenStreetMap tiles via Leaflet.

## Milestone 1 Setup

### Backend
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
