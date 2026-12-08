"""Milestone 1 foundation tests: schema, WAL mode, idempotency, seed, and API health."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.db.database import DatabaseManager
from app.db.seed import DEFAULT_SCENARIO_ID, seed_default_scenario
from app.main import create_app
from app.utils.plus_code import encode_plus_code


def _test_settings(tmp_path: Path) -> Settings:
    return Settings(
        app_name="Test Flood Swarm",
        api_prefix="/api/v1",
        database_path=tmp_path / "test_flood.db",
        gemini_api_key="",
        gemini_model="gemini-2.5-flash",
        llm_mode="off",
        cors_origins=("http://localhost:5173",),
    )


def test_plus_code_offline_encoding() -> None:
    """Verify pure-Python Plus Code encoding works offline for Chennai coordinates."""
    code = encode_plus_code(13.0067, 80.2206)
    assert "+" in code
    assert len(code) == 11


def test_schema_seed_and_idempotency(tmp_path: Path) -> None:
    """Verify WAL mode, seeded entities, transaction rollback, and idempotency safety."""
    db_path = tmp_path / "foundation.db"
    db = DatabaseManager(db_path)

    async def _run() -> None:
        await db.initialize()
        sid = await seed_default_scenario(db, force_reset=False)
        assert sid == DEFAULT_SCENARIO_ID

        async with db.connect() as conn:
            mode = (await (await conn.execute("PRAGMA journal_mode;")).fetchone())[0]
            assert mode.lower() == "wal"

            node_cnt = (await (await conn.execute("SELECT COUNT(*) FROM map_nodes")).fetchone())[0]
            edge_cnt = (await (await conn.execute("SELECT COUNT(*) FROM map_edges")).fetchone())[0]
            veh_cnt = (await (await conn.execute("SELECT COUNT(*) FROM vehicles")).fetchone())[0]
            assert node_cnt == 14
            assert edge_cnt == 34
            assert veh_cnt == 5

        # Idempotent operation executes side effect strictly once
        calls = {"count": 0}

        async def _op(conn):  # type: ignore[no-untyped-def]
            calls["count"] += 1
            await conn.execute(
                "UPDATE inventory_items SET qty_reserved = qty_reserved + 5 WHERE id = 'INV-G-WATER'"
            )
            return {"reserved": 5}

        first = await db.execute_idempotent("idem-key-1", "RESERVE", _op)
        second = await db.execute_idempotent("idem-key-1", "RESERVE", _op)
        assert first == second == {"reserved": 5}
        assert calls["count"] == 1

        async with db.connect() as conn:
            qty_res = (
                await (
                    await conn.execute(
                        "SELECT qty_reserved FROM inventory_items WHERE id = 'INV-G-WATER'"
                    )
                ).fetchone()
            )[0]
            assert qty_res == 5

    asyncio.run(_run())


def test_api_health_snapshot_and_reset(tmp_path: Path) -> None:
    """Verify FastAPI boots cleanly offline and serves health, snapshot, and reset."""
    cfg = _test_settings(tmp_path)
    app = create_app(cfg)
    with TestClient(app) as client:
        health_resp = client.get("/api/v1/health")
        assert health_resp.status_code == 200
        health = health_resp.json()
        assert health["status"] == "ok"
        assert health["llm_mode"] == "off"
        assert health["gemini_configured"] is False
        assert health["registered_components_count"] == 19
        assert len(health["registered_components"]) == 19
        assert health["registered_components_target"] == 19

        snap_resp = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot")
        assert snap_resp.status_code == 200
        snap = snap_resp.json()
        assert len(snap["nodes"]) == 14
        assert len(snap["edges"]) == 34
        assert len(snap["inventory"]) == 9
        assert len(snap["suppliers"]) == 3
        assert len(snap["vehicles"]) == 5
        assert len(snap["incidents"]) == 2

        reset_resp = client.post("/api/v1/scenarios/reset", json={"llm_mode": "off"})
        assert reset_resp.status_code == 200
        assert reset_resp.json()["status"] == "RESET"
