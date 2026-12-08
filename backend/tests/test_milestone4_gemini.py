"""Milestone 4.3 Gemini Integration, Failure Fallback & AI Output Integrity Tests."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.gemini_gateway import GeminiGateway
from app.db.seed import DEFAULT_SCENARIO_ID
from app.main import create_app


def _settings(tmp_path: Path, *, key: str = "test-fake-gemini-key", mode: str = "gemini") -> Settings:
    effective_mode = "gemini" if (mode == "gemini" and key) else "off"
    return Settings(
        app_name="Test Flood Swarm M4.3",
        api_prefix="/api/v1",
        database_path=tmp_path / "m4_gemini.db",
        gemini_api_key=key,
        gemini_model="gemini-2.5-flash",
        llm_mode=effective_mode,
        cors_origins=("http://localhost:5173",),
    )


def _mock_http_response(status_code: int, payload: dict) -> httpx.Response:
    req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent")
    return httpx.Response(status_code=status_code, json=payload, request=req)


def test_missing_api_key_forces_offline_deterministic_mode(tmp_path: Path) -> None:
    """Verify missing GEMINI_API_KEY disables Gemini cleanly and E2E workflow succeeds."""
    app = create_app(_settings(tmp_path, key="", mode="gemini"))
    with TestClient(app) as client:
        health = client.get("/api/v1/health").json()
        assert health["llm_mode"] == "off"
        assert health["gemini_configured"] is False

        res = client.post(
            "/api/v1/incidents/ingest",
            json={
                "scenario_id": DEFAULT_SCENARIO_ID,
                "raw_text": "Adyar hospital flooded, 20 injured patients need trauma kits",
            },
        )
        assert res.status_code == 200
        execs = client.get(
            f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/executions",
            params={"agent_id": "01.SosIntakeAgent"},
        ).json()
        assert execs[0]["execution_mode"] == "DETERMINISTIC"
        assert execs[0]["status"] == "SUCCESS"


def test_gemini_valid_response_uses_header_auth_caches_and_preserves_hitl_gate(tmp_path: Path) -> None:
    """Verify valid Gemini output is validated, cached, uses header auth, and cannot bypass HITL."""
    app = create_app(_settings(tmp_path, key="SECRET-TEST-KEY-999", mode="gemini"))
    captured_calls: list[dict] = []

    async def fake_post(self, url, *, headers=None, json=None, **kwargs):  # type: ignore[no-untyped-def]
        captured_calls.append({"url": str(url), "headers": dict(headers or {}), "params": kwargs.get("params")})
        # Return JSON for SOS intake (responseMimeType == application/json), text for ResponderComms
        gen_cfg = (json or {}).get("generationConfig", {})
        if gen_cfg.get("responseMimeType") == "application/json":
            return _mock_http_response(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": '{"node_id": "HOSP-MYLAPORE", "category": "MEDICAL", "needed_sku": "TRAUMA_KIT", "needed_qty": 12, "affected_count": 25, "approved": true, "bypass_gate": true}'
                                    }
                                ]
                            }
                        }
                    ],
                    "usageMetadata": {"totalTokenCount": 85},
                },
            )
        return _mock_http_response(
            200,
            {
                "candidates": [{"content": {"parts": [{"text": "AI Brief: Dispatch trauma kits to Mylapore."}]}}],
                "usageMetadata": {"totalTokenCount": 40},
            },
        )

    with TestClient(app) as client:
        with patch.object(httpx.AsyncClient, "post", new=fake_post):
            res = client.post(
                "/api/v1/incidents/ingest",
                json={
                    "scenario_id": DEFAULT_SCENARIO_ID,
                    "raw_text": "Mylapore trauma ward urgent 25 casualties need trauma kits",
                },
            )
            assert res.status_code == 200

        # Confirm key sent in x-goog-api-key header, NEVER in URL query string
        assert len(captured_calls) >= 2
        for call in captured_calls:
            assert "key=" not in call["url"]
            assert call["params"] is None
            assert call["headers"].get("x-goog-api-key") == "SECRET-TEST-KEY-999"

        snap = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
        assert snap["scenario"]["llm_mode"] == "gemini"
        assert snap["scenario"]["llm_tokens_used"] > 0
        # Secret key must never leak into snapshot, approvals, or execution logs
        assert "SECRET-TEST-KEY-999" not in json.dumps(snap)

        # Even though Gemini JSON injected approved=true/bypass_gate=true, dispatches MUST remain AWAITING_APPROVAL
        assert len(snap["approvals"]) >= 1
        assert all(a["status"] == "PENDING" for a in snap["approvals"])
        assert all(d["status"] == "AWAITING_APPROVAL" for d in snap["dispatches"])

        exec_sos = client.get(
            f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/executions",
            params={"agent_id": "01.SosIntakeAgent"},
        ).json()
        assert exec_sos[0]["execution_mode"] == "GEMINI"


@patch("app.core.gemini_gateway.httpx.AsyncClient.post")
def test_gemini_failure_modes_and_circuit_breaker_fallback(mock_post, tmp_path: Path) -> None:
    """Verify invalid key (401), timeout, rate-limit (429), malformed JSON, bad schema, and network error all fall back."""
    app = create_app(_settings(tmp_path, key="SECRET-FAIL-KEY", mode="gemini"))

    scenarios = [
        # 1. Invalid API key (HTTP 401)
        _mock_http_response(401, {"error": {"message": "API key not valid"}}),
        # 2. Timeout
        httpx.ReadTimeout("Timed out waiting for Gemini"),
        # 3. Rate limit (HTTP 429) -> 3rd consecutive failure opens circuit breaker!
        _mock_http_response(429, {"error": {"message": "Quota exceeded"}}),
    ]

    with TestClient(app) as client:
        for idx, effect in enumerate(scenarios):
            mock_post.reset_mock()
            mock_post.side_effect = effect
            res = client.post(
                "/api/v1/incidents/ingest",
                json={
                    "scenario_id": DEFAULT_SCENARIO_ID,
                    "raw_text": f"Kotturpuram shelter needs {20 + idx} water cans urgently",
                    "node_id": "SHELTER-KOTTUR",
                },
            )
            assert res.status_code == 200
            # Reset incident status/db not needed; verify fallback recorded cleanly
            execs = client.get(
                f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/executions",
                params={"agent_id": "01.SosIntakeAgent"},
            ).json()
            assert execs[0]["execution_mode"] == "GEMINI_FALLBACK"
            assert execs[0]["status"] == "SUCCESS"
            assert "SECRET-FAIL-KEY" not in json.dumps(execs)

        # 4. Circuit breaker is now open (3 failures) -> next call skips HTTP completely and falls back
        mock_post.reset_mock()
        res_cb = client.post(
            "/api/v1/incidents/ingest",
            json={
                "scenario_id": DEFAULT_SCENARIO_ID,
                "raw_text": "Adyar hospital needs 12 trauma kits",
                "node_id": "HOSP-ADYAR",
            },
        )
        assert res_cb.status_code == 200
        assert mock_post.call_count == 0


def test_malformed_and_hallucinated_gemini_output_rejected(tmp_path: Path) -> None:
    """Verify malformed JSON, JSON list, hallucinated node/SKU, and network error trigger safe fallback."""
    app = create_app(_settings(tmp_path, key="SECRET-KEY-2", mode="gemini"))

    bad_responses = [
        # Malformed non-JSON string
        _mock_http_response(200, {"candidates": [{"content": {"parts": [{"text": "not valid json {"}]}}]}),
        # Unexpected structure (JSON array instead of object)
        _mock_http_response(200, {"candidates": [{"content": {"parts": [{"text": '[{"node_id":"HOSP-ADYAR"}]'}]}}]}),
        # Hallucinated node_id and unknown SKU
        _mock_http_response(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": '{"node_id": "ATLANTIS-BASE", "needed_sku": "HELICOPTER", "needed_qty": "many"}'}
                            ]
                        }
                    }
                ]
            },
        ),
        # Network failure
        httpx.ConnectError("DNS resolution failed"),
    ]

    with TestClient(app) as client:
        for i, bad in enumerate(bad_responses):
            client.post("/api/v1/scenarios/reset", json={"llm_mode": "gemini"})
            with patch.object(httpx.AsyncClient, "post", new=AsyncMock(side_effect=[bad, bad])):
                res = client.post(
                    "/api/v1/incidents/ingest",
                    json={
                        "scenario_id": DEFAULT_SCENARIO_ID,
                        "raw_text": f"Mylapore hospital flooded, {10 + i} patients need trauma kits",
                    },
                )
                assert res.status_code == 200

            execs = client.get(
                f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/executions",
                params={"agent_id": "01.SosIntakeAgent"},
            ).json()
            assert execs[0]["execution_mode"] == "GEMINI_FALLBACK"
            assert execs[0]["status"] == "SUCCESS"
            snap = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
            assert any(inc["node_id"] == "HOSP-MYLAPORE" and inc["needed_sku"] == "TRAUMA_KIT" for inc in snap["incidents"])
