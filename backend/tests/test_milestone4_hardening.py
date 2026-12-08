"""Milestone 4.1 Security, Concurrency, State-Transition & Failure-Recovery Tests."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents.orchestrator import SwarmOrchestratorAgent
from app.agents.supply import InventoryLedgerAgent
from app.config import Settings
from app.core.contracts import AgentMessage, MessageType
from app.db.database import DatabaseManager
from app.db.seed import DEFAULT_SCENARIO_ID, seed_default_scenario
from app.main import create_app


def _test_settings(tmp_path: Path, *, gemini_key: str = "", llm_mode: str = "off") -> Settings:
    return Settings(
        app_name="Test Flood Swarm M4.1",
        api_prefix="/api/v1",
        database_path=tmp_path / "m4_hardening.db",
        gemini_api_key=gemini_key,
        gemini_model="gemini-2.5-flash",
        llm_mode=llm_mode,
        cors_origins=("http://localhost:5173",),
    )


def test_api_input_validation_and_unknown_identifiers(tmp_path: Path) -> None:
    """Verify API rejects invalid IDs, blank SOS text, unknown nodes, and invalid chaos targets."""
    app = create_app(_test_settings(tmp_path))
    with TestClient(app) as client:
        # Unknown scenario ID -> 404 across endpoints
        assert client.get("/api/v1/scenarios/missing-scenario/snapshot").status_code == 404
        assert client.post("/api/v1/scenarios/missing-scenario/tick", json={"steps": 1}).status_code == 404
        assert client.get("/api/v1/agents", params={"scenario_id": "missing-scenario"}).status_code == 404

        # Malformed scenario ID -> 400
        assert client.get("/api/v1/scenarios/bad$id!/snapshot").status_code == 400

        # Invalid SOS payloads (whitespace-only, bad source_type, non-existent node)
        assert (
            client.post(
                "/api/v1/incidents/ingest",
                json={"scenario_id": DEFAULT_SCENARIO_ID, "raw_text": "   "},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/incidents/ingest",
                json={
                    "scenario_id": DEFAULT_SCENARIO_ID,
                    "raw_text": "Urgent water needed",
                    "source_type": "UNTRUSTED_TYPE",
                },
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/incidents/ingest",
                json={
                    "scenario_id": DEFAULT_SCENARIO_ID,
                    "raw_text": "Urgent water needed",
                    "node_id": "NON-EXISTENT-NODE",
                },
            ).status_code
            == 404
        )

        # Invalid tick steps & invalid chaos target
        assert (
            client.post(
                f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/tick", json={"steps": 99}
            ).status_code
            == 422
        )
        assert (
            client.post(
                f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/inject-chaos",
                json={"event_type": "CLOSE_ROAD", "target_id": "NO-SUCH-ROAD"},
            ).status_code
            == 404
        )


def test_approval_invalid_state_transitions_and_idempotency(tmp_path: Path) -> None:
    """Verify approving a rejected dispatch and rejecting a delivered dispatch return 409 Conflict."""
    app = create_app(_test_settings(tmp_path))
    with TestClient(app) as client:
        client.post(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/tick", json={"steps": 1})
        snap = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
        pending = [a for a in snap["approvals"] if a["status"] == "PENDING"]
        assert len(pending) >= 2

        app_reject = pending[0]
        app_deliver = pending[1]

        # 1. Reject first approval -> 200; duplicate reject -> 200 idempotent; subsequent approve -> 409
        r1 = client.post(
            f"/api/v1/approvals/{app_reject['id']}/decide",
            json={"decision": "REJECTED", "operator_name": "Lead", "note": "Hold"},
        )
        assert r1.status_code == 200
        r_dup = client.post(
            f"/api/v1/approvals/{app_reject['id']}/decide",
            json={
                "decision": "REJECTED",
                "operator_name": "Lead",
                "note": "Hold",
                "idempotency_key": "new-key-same-decision",
            },
        )
        assert r_dup.status_code == 200
        assert r_dup.json()["already_decided"] is True

        r_conflict = client.post(
            f"/api/v1/approvals/{app_reject['id']}/decide",
            json={
                "decision": "APPROVED",
                "operator_name": "Lead",
                "note": "Override",
                "idempotency_key": "conflicting-approve",
            },
        )
        assert r_conflict.status_code == 409

        # 2. Approve second dispatch -> deliver -> rejecting delivered dispatch -> 409
        a1 = client.post(
            f"/api/v1/approvals/{app_deliver['id']}/decide",
            json={"decision": "APPROVED", "operator_name": "Lead", "note": "Go"},
        )
        assert a1.status_code == 200
        client.post(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/tick", json={"steps": 6})
        snap_after = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
        disp_after = next(
            d for d in snap_after["dispatches"] if d["id"] == app_deliver["dispatch_id"]
        )
        assert disp_after["status"] == "DELIVERED"

        r_rej_delivered = client.post(
            f"/api/v1/approvals/{app_deliver['id']}/decide",
            json={
                "decision": "REJECTED",
                "operator_name": "Lead",
                "note": "Too late",
                "idempotency_key": "reject-delivered",
            },
        )
        assert r_rej_delivered.status_code == 409


def test_concurrent_inventory_reservation_cannot_oversell_and_tx_rollback(tmp_path: Path) -> None:
    """Verify concurrent reservations cannot oversell stock and DB transaction rollbacks hold."""
    cfg = _test_settings(tmp_path)
    db = DatabaseManager(cfg.database_path)

    async def _run() -> None:
        await db.initialize()
        await seed_default_scenario(db)
        from app.core.dispatcher import EventDispatcher

        ledger = InventoryLedgerAgent(db, EventDispatcher(db))

        # DEPOT-TNAGAR has 14 INSULIN_COLD_BOX; launch 3 concurrent requests of 8 each (24 > 14)
        results = await asyncio.gather(
            ledger.reserve_stock(
                scenario_id=DEFAULT_SCENARIO_ID,
                incident_id="INC-SEED-01",
                depot_node_id="DEPOT-TNAGAR",
                sku="INSULIN_COLD_BOX",
                quantity=8,
                idempotency_key="conc-1",
                trace_id="t-conc",
            ),
            ledger.reserve_stock(
                scenario_id=DEFAULT_SCENARIO_ID,
                incident_id="INC-SEED-01",
                depot_node_id="DEPOT-TNAGAR",
                sku="INSULIN_COLD_BOX",
                quantity=8,
                idempotency_key="conc-2",
                trace_id="t-conc",
            ),
            ledger.reserve_stock(
                scenario_id=DEFAULT_SCENARIO_ID,
                incident_id="INC-SEED-01",
                depot_node_id="DEPOT-TNAGAR",
                sku="INSULIN_COLD_BOX",
                quantity=8,
                idempotency_key="conc-3",
                trace_id="t-conc",
            ),
        )
        succeeded = [r for r in results if r.get("reserved")]
        failed = [r for r in results if not r.get("reserved")]
        assert len(succeeded) == 1
        assert len(failed) == 2

        # Negative quantity rejected
        with pytest.raises(ValueError, match="positive"):
            await ledger.reserve_stock(
                scenario_id=DEFAULT_SCENARIO_ID,
                incident_id="INC-SEED-01",
                depot_node_id="DEPOT-TNAGAR",
                sku="INSULIN_COLD_BOX",
                quantity=-5,
                idempotency_key="neg-1",
                trace_id="t-conc",
            )

        # Mid-transaction DB failure rolls back cleanly without corrupting inventory
        with pytest.raises(RuntimeError, match="Simulated DB failure"):
            async with db.transaction() as conn:
                await conn.execute(
                    "UPDATE inventory_items SET qty_available = 0 WHERE id = 'INV-T-INSULIN'"
                )
                raise RuntimeError("Simulated DB failure")

        async with db.connect() as conn:
            row = await (
                await conn.execute(
                    "SELECT qty_available, qty_reserved FROM inventory_items WHERE id = 'INV-T-INSULIN'"
                )
            ).fetchone()
        assert row["qty_available"] == 6
        assert row["qty_reserved"] == 8

    asyncio.run(_run())


def test_rollback_when_no_vehicle_or_no_flood_safe_route(tmp_path: Path) -> None:
    """Verify orphaned allocations roll back cleanly when no vehicle or safe route exists."""
    cfg = _test_settings(tmp_path)
    db = DatabaseManager(cfg.database_path)

    async def _run() -> None:
        await db.initialize()
        await seed_default_scenario(db)
        from app.agents.registry import build_swarm_orchestrator

        orch: SwarmOrchestratorAgent = build_swarm_orchestrator(db, cfg)

        # 1. Mark all vehicles MAINTENANCE -> no available vehicle
        async with db.transaction() as conn:
            await conn.execute("UPDATE vehicles SET status = 'MAINTENANCE'")

        await orch.execute(
            AgentMessage(
                scenario_id=DEFAULT_SCENARIO_ID,
                trace_id="trace-no-veh",
                sender="TEST",
                recipient=orch.agent_id,
                message_type=MessageType.COMMAND,
                payload={"trigger": "TICK", "advance_tick": False},
            )
        )

        async with db.connect() as conn:
            reserved_sum = (
                await (
                    await conn.execute(
                        "SELECT COALESCE(SUM(qty_reserved), 0) FROM inventory_items WHERE scenario_id = ?",
                        (DEFAULT_SCENARIO_ID,),
                    )
                ).fetchone()
            )[0]
            inc_statuses = [
                r["status"]
                for r in await (
                    await conn.execute("SELECT status FROM incidents WHERE scenario_id = ?", (DEFAULT_SCENARIO_ID,))
                ).fetchall()
            ]
            rollback_audits = (
                await (
                    await conn.execute(
                        "SELECT COUNT(*) FROM audit_logs WHERE action = 'ALLOCATION_ROLLED_BACK'"
                    )
                ).fetchone()
            )[0]

        assert reserved_sum == 0
        assert all(s == "TRIAGED" for s in inc_statuses)
        assert rollback_audits >= 1

        # 2. Restore vehicles, but flood ALL road corridors -> no flood-safe route for trucks/boats
        # (and disable drone by setting it MAINTENANCE)
        async with db.transaction() as conn:
            await conn.execute("UPDATE vehicles SET status = 'IDLE'")
            await conn.execute("UPDATE vehicles SET status = 'MAINTENANCE' WHERE id = 'VEH-DRONE-01'")
            await conn.execute("UPDATE map_edges SET current_depth_m = 5.0, status = 'CLOSED'")

        await orch.execute(
            AgentMessage(
                scenario_id=DEFAULT_SCENARIO_ID,
                trace_id="trace-no-route",
                sender="TEST",
                recipient=orch.agent_id,
                message_type=MessageType.COMMAND,
                payload={"trigger": "TICK", "advance_tick": False},
            )
        )
        async with db.connect() as conn:
            reserved_after = (
                await (
                    await conn.execute(
                        "SELECT COALESCE(SUM(qty_reserved), 0) FROM inventory_items WHERE scenario_id = ?",
                        (DEFAULT_SCENARIO_ID,),
                    )
                ).fetchone()
            )[0]
        assert reserved_after == 0

    asyncio.run(_run())


def test_security_headers_and_no_secret_leakage(tmp_path: Path) -> None:
    """Verify CORS restrictions, defensive HTTP headers, query bounds, and no leaked secrets."""
    app = create_app(_test_settings(tmp_path, gemini_key="SUPER-SECRET-DEMO-KEY", llm_mode="gemini"))
    with TestClient(app) as client:
        health_resp = client.get("/api/v1/health")
        assert health_resp.headers.get("x-content-type-options") == "nosniff"
        assert health_resp.headers.get("x-frame-options") == "DENY"
        assert health_resp.headers.get("cache-control") == "no-store"

        health = health_resp.json()
        health_dump = str(health)
        assert "SUPER-SECRET-DEMO-KEY" not in health_dump
        assert health["gemini_configured"] is True

        snap = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
        assert "SUPER-SECRET-DEMO-KEY" not in str(snap)

        # Oversized execution filter rejected with 422
        too_long = "A" * 100
        assert (
            client.get(
                f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/executions",
                params={"agent_id": too_long},
            ).status_code
            == 422
        )

        # Verify CORS does not allow arbitrary wildcard origins with credentials
        preflight = client.options(
            "/api/v1/health",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert "access-control-allow-origin" not in preflight.headers
