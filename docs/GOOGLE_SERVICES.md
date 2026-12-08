# Google Services & AI Architecture Documentation

## 1. Honest Summary of Google Services Used

RESQ SWARM uses **exactly one Google Cloud AI service (optional)** and one **zero-key Google Maps URL handoff**:

| Service / Tool | Classification | Required? | Purpose |
| :--- | :--- | :---: | :--- |
| **Google Gemini REST API** (`gemini-2.5-flash`) | Google Cloud AI Service | **No** *(optional, default `LLM_MODE=off`)* | Optional unstructured SOS JSON parsing (`01`) and operator brief polishing (`17`). |
| **Google Maps Deep-Link URLs** (`https://www.google.com/maps/dir/?api=1&...`) | External URL Scheme *(not Google Maps Platform API)* | No | Zero-key driver navigation link on dispatch cards alongside the Leaflet/OSM map. |
| **Leaflet + OpenStreetMap** | Open-Source Library + Open Map Data | Core UI | Interactive map rendering nodes, flood circles, closed roads, and `NetworkX` routes. |
| **Open Location Code (Plus Codes)** | Open-Source Apache-2.0 Standard | Core Offline | Pure-Python offline spatial encoder ([plus_code.py](file:///d:/Vibe%20Coding/H2S/backend/app/utils/plus_code.py)) when street names are flooded. |

---

## 2. How & Why Gemini Is Used (2 of 19 Components)

### 2.1 Which Agents Use Gemini
1. **`01.SosIntakeAgent`** ([intake.py](file:///d:/Vibe%20Coding/H2S/backend/app/agents/intake.py)) — calls `GeminiGateway.generate_json()`
2. **`17.ResponderCommsAgent`** ([governance.py](file:///d:/Vibe%20Coding/H2S/backend/app/agents/governance.py)) — calls `GeminiGateway.generate_text()`

All other **17 components** (`00` orchestrator + `02–16`, `18`) are **100% deterministic Python** and never invoke an LLM.

### 2.2 Why Gemini Is Used Only for Those Tasks
- **Unstructured SOS Extraction (`01`)**: Real distress messages vary widely in phrasing. Structured JSON extraction helps normalize free-form human distress text into canonical fields (`node_id`, `category`, `needed_sku`, `needed_qty`, `affected_count`).
- **Commander Decision Briefs (`17`)**: Summarizes route, Plus Code, flood risk, cold-chain SLA status, and triggered policy rules into a concise 2-sentence brief for the human approver.
- **Why NOT for routing, inventory, or safety gates**: Graph pathfinding (`NetworkX`), ACID stock reservations, and safety thresholds (`15.HumanApprovalGateAgent`) require provable determinism and zero hallucination risk.

### 2.3 How Gemini Improves the Application
- Improves robustness when citizen SOS texts do not match fixed phrasing patterns.
- Improves readability of operator approval cards during high-pressure triage.

### 2.4 What Happens When the API Key Is Unavailable
- In [config.py](file:///d:/Vibe%20Coding/H2S/backend/app/config.py), if `GEMINI_API_KEY` is empty or unset, `llm_mode` automatically resolves to `"off"` and `gemini_available` is `False`.
- Zero network calls are attempted; all 19 components and the complete 5-minute demo run locally with zero external dependencies.

### 2.5 How Deterministic Fallback Preserves the Core Workflow
In [gemini_gateway.py](file:///d:/Vibe%20Coding/H2S/backend/app/core/gemini_gateway.py), [intake.py](file:///d:/Vibe%20Coding/H2S/backend/app/agents/intake.py), and [governance.py](file:///d:/Vibe%20Coding/H2S/backend/app/agents/governance.py):
- **Triggers for fallback**: Missing key, HTTP error (`401`, `429`), timeout (`8.0s`), network failure (`ConnectError`), invalid JSON, non-dict JSON, hallucinated `node_id` / SKU, or non-numeric quantities.
- **Fallback behavior**: `01.SosIntakeAgent` falls back to `_parse_sos_deterministic()` (regex + keyword mapping), and `17.ResponderCommsAgent` falls back to deterministic template briefs, recording `ExecutionMode.GEMINI_FALLBACK` + sanitized reason in `agent_executions`.
- **Circuit Breaker & Budget**: After `3` consecutive failures, `GeminiGateway.is_ready` opens the circuit breaker so subsequent requests skip HTTP calls and fall back immediately; session usage is capped at `15,000` tokens with SHA-256 in-memory caching.

---

## 3. Security & AI Output Isolation

- **Backend-Only Credentials**: `GEMINI_API_KEY` is read solely on the backend and sent exclusively via the `x-goog-api-key` HTTP header (never in URL query strings, frontend code, or API responses).
- **Untrusted Input Handling**: Raw SOS text is capped at `1,000` chars and wrapped in `<sos_text>` delimiters; Gemini JSON output is strictly validated by `_validate_gemini_sos()` against real `map_nodes` IDs and allowed SKUs.
- **Cannot Bypass Safety**: AI outputs cannot approve dispatches, modify inventory directly, or override `NetworkX` road closures (`test_gemini_valid_response_uses_header_auth_caches_and_preserves_hitl_gate`).

---

## 4. Verification Status

- **Verified via Automated Tests ([test_milestone4_gemini.py](file:///d:/Vibe%20Coding/H2S/backend/tests/test_milestone4_gemini.py))**:
  - Offline mode (`GEMINI_API_KEY=""`), mocked HTTP `200` JSON/text with `x-goog-api-key` header check, prompt-injection HITL preservation, `401` invalid key, `ReadTimeout`, `429` rate limit + circuit breaker, `ConnectError`, malformed JSON, and hallucinated node/SKU rejection.
- **Not Verified**: Live production network calls to Google's Gemini endpoint (`generativelanguage.googleapis.com`) have **not** been executed in this release.
