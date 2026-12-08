"""Milestone 2 tests: EventDispatcher, Orchestrator 00, and Tier 1-2 agents (01-10)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app.agents.intake import (
    EvacuationZoneAgent,
    FloodHydrologyAgent,
    RoadClosureDetectionAgent,
    SosIntakeAgent,
    TriageSeverityAgent,
)
from app.agents.orchestrator import SwarmOrchestratorAgent
from app.agents.supply import (
    ColdChainComplianceAgent,
    DemandForecastAgent,
    InventoryLedgerAgent,
    ProcurementReplenishmentAgent,
    SupplierDiscoveryAgent,
)
from app.config import Settings
from app.core.contracts import AgentMessage, ExecutionMode, MessageType
from app.core.dispatcher import EventDispatcher
from app.core.gemini_gateway import GeminiGateway
from app.db.database import DatabaseManager
from app.db.seed import DEFAULT_SCENARIO_ID, seed_default_scenario


def _settings(tmp_path: Path, *, gemini_key: str = "", llm_mode: str = "off") -> Settings:
    return Settings(
        app_name="Test Flood Swarm",
        api_prefix="/api/v1",
        database_path=tmp_path / "m2_test.db",
        gemini_api_key=gemini_key,
        gemini_model="gemini-2.5-flash",
        llm_mode=llm_mode,
        cors_origins=("http://localhost:5173",),
    )


def _wire_m2(db: DatabaseManager, cfg: Settings) -> tuple[SwarmOrchestratorAgent, GeminiGateway]:
    dispatcher = EventDispatcher(db)
    gemini = GeminiGateway(cfg)
    orch = SwarmOrchestratorAgent(db, dispatcher)
    for agent in (
        SosIntakeAgent(db, dispatcher, gemini),
        FloodHydrologyAgent(db, dispatcher),
        RoadClosureDetectionAgent(db, dispatcher),
        TriageSeverityAgent(db, dispatcher),
        EvacuationZoneAgent(db, dispatcher),
        InventoryLedgerAgent(db, dispatcher),
        DemandForecastAgent(db, dispatcher),
        SupplierDiscoveryAgent(db, dispatcher),
        ProcurementReplenishmentAgent(db, dispatcher),
        ColdChainComplianceAgent(db, dispatcher),
    ):
        orch.register(agent)
    return orch, gemini


def test_orchestrator_tier1_tier2_offline_and_execution_logs(tmp_path: Path) -> None:
    """Verify Orchestrator 00 coordinates Agents 01-09 offline and persists real durations."""
    cfg = _settings(tmp_path)
    db = DatabaseManager(cfg.database_path)

    async def _run() -> None:
        await db.initialize()
        await seed_default_scenario(db)
        orch, _ = _wire_m2(db, cfg)
        assert len(orch.registered_ids()) == 11  # 00 + 01..10

        sos_msg = AgentMessage(
            scenario_id=DEFAULT_SCENARIO_ID,
            trace_id="trace-m2-sos",
            sender="API",
            recipient=orch.agent_id,
            message_type=MessageType.COMMAND,
            payload={
                "trigger": "SOS_INTAKE",
                "raw_text": "Flooded ward at Mylapore hospital, 35 injured people need trauma kits",
            },
        )
        res = await orch.execute(sos_msg)
        assert "01.SosIntakeAgent" in res.output["stages_executed"]
        assert "04.TriageSeverityAgent" in res.output["stages_executed"]
        assert "06.InventoryLedgerAgent" in res.output["stages_executed"]

        # Verify genuine execution rows with real positive duration_ms
        async with db.connect() as conn:
            rows = await (
                await conn.execute(
                    "SELECT agent_id, execution_mode, status, duration_ms FROM agent_executions WHERE trace_id = ?",
                    ("trace-m2-sos",),
                )
            ).fetchall()
        assert len(rows) >= 6
        for row in rows:
            assert row["status"] == "SUCCESS"
            assert row["execution_mode"] == ExecutionMode.DETERMINISTIC.value
            assert float(row["duration_ms"]) > 0.0

    asyncio.run(_run())


def test_hydrology_closures_and_evacuation_trigger(tmp_path: Path) -> None:
    """Verify rising floodwater closes low-elevation corridors and triggers evacuation."""
    cfg = _settings(tmp_path)
    db = DatabaseManager(cfg.database_path)

    async def _run() -> None:
        await db.initialize()
        await seed_default_scenario(db)
        orch, _ = _wire_m2(db, cfg)

        # Inject flash flood surge at Saidapet Shelter
        surge_msg = AgentMessage(
            scenario_id=DEFAULT_SCENARIO_ID,
            trace_id="trace-surge",
            sender="API",
            recipient=orch.agent_id,
            payload={
                "trigger": "CHAOS_SURGE",
                "advance_tick": True,
                "surge_node_id": "SHELTER-SAIDAPET",
                "surge_delta_m": 0.60,
            },
        )
        await orch.execute(surge_msg)

        async with db.connect() as conn:
            closed = await (
                await conn.execute(
                    "SELECT id FROM map_edges WHERE scenario_id = ? AND status = 'CLOSED'",
                    (DEFAULT_SCENARIO_ID,),
                )
            ).fetchall()
            evac = await (
                await conn.execute(
                    "SELECT id FROM incidents WHERE scenario_id = ? AND source_type = 'EVAC_AUTO'",
                    (DEFAULT_SCENARIO_ID,),
                )
            ).fetchall()

        assert len(closed) >= 2
        assert len(evac) >= 1

    asyncio.run(_run())


def test_inventory_acid_and_supplier_reachability(tmp_path: Path) -> None:
    """Verify ACID inventory reserve/release idempotency and NetworkX supplier filtering."""
    cfg = _settings(tmp_path)
    db = DatabaseManager(cfg.database_path)

    async def _run() -> None:
        await db.initialize()
        await seed_default_scenario(db)
        orch, _ = _wire_m2(db, cfg)
        inv_agent: InventoryLedgerAgent = orch.agents["06.InventoryLedgerAgent"]  # type: ignore[assignment]
        sup_agent: SupplierDiscoveryAgent = orch.agents["08.SupplierDiscoveryAgent"]  # type: ignore[assignment]

        res1 = await inv_agent.reserve_stock(
            scenario_id=DEFAULT_SCENARIO_ID,
            incident_id="INC-SEED-01",
            depot_node_id="DEPOT-GUINDY",
            sku="INSULIN_COLD_BOX",
            quantity=8,
            idempotency_key="idem-res-01",
            trace_id="trace-inv",
        )
        res2 = await inv_agent.reserve_stock(
            scenario_id=DEFAULT_SCENARIO_ID,
            incident_id="INC-SEED-01",
            depot_node_id="DEPOT-GUINDY",
            sku="INSULIN_COLD_BOX",
            quantity=8,
            idempotency_key="idem-res-01",
            trace_id="trace-inv",
        )
        assert res1["reserved"] is True
        assert res1 == res2

        # Release on rejection restores stock cleanly
        rel = await inv_agent.release_stock(
            scenario_id=DEFAULT_SCENARIO_ID,
            allocation_id=res1["allocation_id"],
            idempotency_key="idem-rel-01",
            trace_id="trace-inv",
        )
        assert rel["released"] is True
        assert rel["quantity_restored"] == 8

        # Isolate PharmaCold link (E16) and verify SupplierDiscovery filters it out
        async with db.transaction() as conn:
            await conn.execute(
                "UPDATE map_edges SET status = 'CLOSED' WHERE id LIKE 'E16%'"
            )
        sup_res = await sup_agent.execute(
            AgentMessage(
                scenario_id=DEFAULT_SCENARIO_ID,
                trace_id="trace-sup",
                sender="00",
                recipient=sup_agent.agent_id,
                payload={
                    "shortages": [
                        {"depot_node_id": "DEPOT-GUINDY", "sku": "INSULIN_COLD_BOX", "deficit": 15},
                        {"depot_node_id": "DEPOT-GUINDY", "sku": "TRAUMA_KIT", "deficit": 20},
                    ]
                },
            )
        )
        ranked_ids = [s["supplier_id"] for s in sup_res.output["ranked_suppliers"]]
        assert "SUP-03" not in ranked_ids  # Isolated by closed E16
        assert "SUP-01" in ranked_ids      # Red Cross remains reachable

    asyncio.run(_run())


def test_cold_chain_and_gemini_fallback(tmp_path: Path) -> None:
    """Verify ColdChainComplianceAgent SLA checks and Gemini fallback safety."""
    cfg = _settings(tmp_path, gemini_key="fake-key", llm_mode="gemini")
    db = DatabaseManager(cfg.database_path)

    async def _run() -> None:
        await db.initialize()
        await seed_default_scenario(db)
        async with db.transaction() as conn:
            await conn.execute("UPDATE scenarios SET llm_mode = 'gemini'")
        orch, _ = _wire_m2(db, cfg)

        # Simulate Gemini API error -> must fall back seamlessly to deterministic regex
        with patch.object(
            GeminiGateway, "generate_json", new=AsyncMock(return_value=(None, 0))
        ):
            sos_agent = orch.agents["01.SosIntakeAgent"]
            out = await sos_agent.execute(
                AgentMessage(
                    scenario_id=DEFAULT_SCENARIO_ID,
                    trace_id="trace-fb",
                    sender="API",
                    recipient="01.SosIntakeAgent",
                    payload={"raw_text": "Kotturpuram camp needs 30 MRE food packs immediately"},
                )
            )
            assert out.execution_mode == ExecutionMode.GEMINI_FALLBACK
            assert out.output["node_id"] == "SHELTER-KOTTUR"
            assert out.output["needed_sku"] == "MRE_FOOD_PACK"

        cc_agent = orch.agents["10.ColdChainComplianceAgent"]
        cc_res = await cc_agent.execute(
            AgentMessage(
                scenario_id=DEFAULT_SCENARIO_ID,
                trace_id="trace-cc",
                sender="00",
                recipient="10.ColdChainComplianceAgent",
                payload={
                    "operations": [
                        {"sku": "INSULIN_COLD_BOX", "eta_min": 12.0},
                        {"sku": "INSULIN_COLD_BOX", "eta_min": 31.0},
                    ]
                },
            )
        )
        ops = cc_res.output["operations"]
        assert ops[0]["cold_chain_status"] == "COMPLIANT"
        assert ops[1]["cold_chain_status"] == "BREACH"
        assert cc_res.output["violations"] == 1

    asyncio.run(_run())


def test_failure_handling_and_dependency_order(tmp_path: Path) -> None:
    """Verify BaseAgent records real FAILED status on errors and Orchestrator preserves DAG order."""
    import pytest

    cfg = _settings(tmp_path)
    db = DatabaseManager(cfg.database_path)

    async def _run() -> None:
        await db.initialize()
        await seed_default_scenario(db)
        orch, _ = _wire_m2(db, cfg)

        # 1. Trigger a real validation failure inside 01.SosIntakeAgent (empty raw_text)
        sos_agent = orch.agents["01.SosIntakeAgent"]
        with pytest.raises(ValueError, match="raw_text is required"):
            await sos_agent.execute(
                AgentMessage(
                    scenario_id=DEFAULT_SCENARIO_ID,
                    trace_id="trace-fail-01",
                    sender="API",
                    recipient=sos_agent.agent_id,
                    payload={"raw_text": ""},
                )
            )

        async with db.connect() as conn:
            fail_row = await (
                await conn.execute(
                    "SELECT agent_id, status, duration_ms, error_msg FROM agent_executions WHERE trace_id = ?",
                    ("trace-fail-01",),
                )
            ).fetchone()
        assert fail_row is not None
        assert fail_row["agent_id"] == "01.SosIntakeAgent"
        assert fail_row["status"] == "FAILED"
        assert float(fail_row["duration_ms"]) > 0.0
        assert "raw_text is required" in (fail_row["error_msg"] or "")

        # 2. Force a low-stock condition so SupplierDiscovery (08) & Replenishment (09) also trigger on TICK
        async with db.transaction() as conn:
            await conn.execute(
                "UPDATE inventory_items SET qty_available = 2 WHERE id = 'INV-G-TRAUMA'"
            )

        tick_res = await orch.execute(
            AgentMessage(
                scenario_id=DEFAULT_SCENARIO_ID,
                trace_id="trace-order-01",
                sender="API",
                recipient=orch.agent_id,
                payload={"trigger": "TICK", "advance_tick": True},
            )
        )
        expected_order = [
            "02.FloodHydrologyAgent",
            "03.RoadClosureDetectionAgent",
            "05.EvacuationZoneAgent",
            "04.TriageSeverityAgent",
            "07.DemandForecastAgent",
            "06.InventoryLedgerAgent",
            "08.SupplierDiscoveryAgent",
            "09.ProcurementReplenishmentAgent",
        ]
        assert tick_res.output["stages_executed"] == expected_order

        # Verify persisted execution order in agent_executions matches dependency order
        async with db.connect() as conn:
            exec_rows = await (
                await conn.execute(
                    "SELECT agent_id FROM agent_executions WHERE trace_id = ? ORDER BY created_at ASC, rowid ASC",
                    ("trace-order-01",),
                )
            ).fetchall()
        persisted_agents = [r["agent_id"] for r in exec_rows]
        assert persisted_agents == [*expected_order, "00.SwarmOrchestratorAgent"]

        # 3. Invalid scenario_id must surface domain ValueError rather than SQLite FK IntegrityError
        hydro_agent = orch.agents["02.FloodHydrologyAgent"]
        with pytest.raises(ValueError, match="Unknown scenario"):
            await hydro_agent.execute(
                AgentMessage(
                    scenario_id="non-existent-scenario",
                    trace_id="trace-bad-scenario",
                    sender="API",
                    recipient=hydro_agent.agent_id,
                    payload={"advance_tick": True},
                )
            )

    asyncio.run(_run())
