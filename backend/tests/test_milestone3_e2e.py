"""Milestone 3 E2E & Integration Tests: 19 agents, NetworkX rerouting, HITL approval/rejection, Gemini #2 fallback."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.core.gemini_gateway import GeminiGateway
from app.db.seed import DEFAULT_SCENARIO_ID
from app.main import create_app


def _test_settings(tmp_path: Path, *, gemini_key: str = "", llm_mode: str = "off") -> Settings:
    return Settings(
        app_name="Test Flood Swarm M3",
        api_prefix="/api/v1",
        database_path=tmp_path / "m3_e2e.db",
        gemini_api_key=gemini_key,
        gemini_model="gemini-2.5-flash",
        llm_mode=llm_mode,
        cors_origins=("http://localhost:5173",),
    )


def test_all_19_components_registered_and_listed(tmp_path: Path) -> None:
    """Verify exactly 18 specialist agents (01-18) + 1 orchestrator (00) are registered."""
    app = create_app(_test_settings(tmp_path))
    with TestClient(app) as client:
        health = client.get("/api/v1/health").json()
        assert health["registered_components_count"] == 19
        assert health["registered_components_target"] == 19

        agents = client.get("/api/v1/agents").json()
        assert len(agents) == 19
        assert agents[0]["agent_id"] == "00.SwarmOrchestratorAgent"
        assert agents[-1]["agent_id"] == "18.AuditAnalyticsAgent"


def test_e2e_flood_response_rerouting_approval_and_delivery(tmp_path: Path) -> None:
    """
    Mandatory End-to-End Test:
    1. Ingest SOS incident -> executes Tier 1-4 agents & logs genuine executions
    2. Resource allocation reserves inventory
    3. Primary corridor road closure -> NetworkX reroutes dispatch dynamically
    4. Mandatory HITL approval gates execution until APPROVED
    5. Tick progression delivers cargo, resolves incident, and releases vehicle
    """
    app = create_app(_test_settings(tmp_path))
    with TestClient(app) as client:
        # Step 1: Ingest new SOS distress at Adyar Hospital
        ingest = client.post(
            "/api/v1/incidents/ingest",
            json={
                "scenario_id": DEFAULT_SCENARIO_ID,
                "raw_text": "Adyar General Hospital flooded, 20 injured patients need trauma kits urgently",
                "node_id": "HOSP-ADYAR",
            },
        )
        assert ingest.status_code == 200
        ingest_data = ingest.json()
        trace_id = ingest_data["trace_id"]
        stages = ingest_data["stages_executed"]
        for expected in (
            "01.SosIntakeAgent",
            "03.RoadClosureDetectionAgent",
            "04.TriageSeverityAgent",
            "11.ResourceAllocationAgent",
            "12.FleetAssignmentAgent",
            "13.DynamicRouteAgent",
            "10.ColdChainComplianceAgent",
            "14.DispatchExecutionAgent",
            "15.HumanApprovalGateAgent",
            "17.ResponderCommsAgent",
            "18.AuditAnalyticsAgent",
        ):
            assert expected in stages

        # Verify ColdChain executed after DynamicRoute and before DispatchExecution
        assert stages.index("13.DynamicRouteAgent") < stages.index("10.ColdChainComplianceAgent")
        assert stages.index("10.ColdChainComplianceAgent") < stages.index("14.DispatchExecutionAgent")

        # Verify genuine execution records for that trace
        execs = client.get(
            f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/executions",
            params={"trace_id": trace_id},
        ).json()
        assert len(execs) >= 12
        assert all(row["status"] == "SUCCESS" and row["duration_ms"] > 0 for row in execs)

        # Step 2 & 4: Snapshot shows reserved allocations and PENDING HITL approvals (not yet EN_ROUTE)
        snap = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
        assert len(snap["allocations"]) >= 1
        pending = [a for a in snap["approvals"] if a["status"] == "PENDING"]
        assert len(pending) >= 1
        assert all(d["status"] == "AWAITING_APPROVAL" for d in snap["dispatches"])

        # Pick the dispatch targeting HOSP-ADYAR (or first pending dispatch)
        target_dispatch = next(
            (d for d in snap["dispatches"] if "HOSP-ADYAR" in d["primary_route_json"]),
            snap["dispatches"][0],
        )
        target_approval = next(
            a for a in pending if a["dispatch_id"] == target_dispatch["id"]
        )
        route_before = json.loads(target_dispatch["primary_route_json"])
        assert len(route_before) >= 2
        assert "google.com/maps/dir/" in target_dispatch["google_maps_url"]

        # Approve target dispatch (and verify idempotency on retry)
        dec_payload = {
            "decision": "APPROVED",
            "operator_name": "OpsLead",
            "note": "Cleared for urgent flood relief",
            "idempotency_key": "e2e-approve-1",
        }
        dec1 = client.post(
            f"/api/v1/approvals/{target_approval['id']}/decide", json=dec_payload
        )
        dec2 = client.post(
            f"/api/v1/approvals/{target_approval['id']}/decide", json=dec_payload
        )
        assert dec1.status_code == 200
        assert dec1.json()["dispatch_status"] == "EN_ROUTE"
        assert dec2.json()["dispatch_status"] == "EN_ROUTE"

        # Step 3: Inject road closure right on the dispatch's next planned corridor!
        # Find edge matching route_before[0] -> route_before[1]
        edge_to_close = next(
            e
            for e in snap["edges"]
            if e["from_node_id"] == route_before[0] and e["to_node_id"] == route_before[1]
        )
        prefix = edge_to_close["id"].split("-")[0]
        chaos = client.post(
            f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/inject-chaos",
            json={"event_type": "CLOSE_ROAD", "target_id": prefix},
        )
        assert chaos.status_code == 200

        # Step 5: Advance ticks -> DispatchExecution detects closed edge, reroutes via NetworkX, and delivers
        tick = client.post(
            f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/tick",
            json={"steps": 6},
        )
        assert tick.status_code == 200

        final_snap = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
        final_disp = next(
            d for d in final_snap["dispatches"] if d["id"] == target_dispatch["id"]
        )
        assert final_disp["status"] == "DELIVERED"
        assert final_disp["reroute_count"] >= 1
        assert final_snap["kpis"]["delivered_dispatches"] >= 1
        assert final_snap["kpis"]["rerouted_dispatches"] >= 1

        # Verify road closure, NetworkX reroute, approval, and delivery appear in audit logs
        audit_actions = {a["action"] for a in final_snap["audit_logs"]}
        assert "APPROVAL_APPROVED" in audit_actions
        assert "DISPATCH_REROUTED" in audit_actions
        assert "MISSION_DELIVERED" in audit_actions


def test_hitl_rejection_releases_inventory_and_frees_vehicle(tmp_path: Path) -> None:
    """Verify REJECTED HITL decision atomically restores depot stock and frees vehicle."""
    app = create_app(_test_settings(tmp_path))
    with TestClient(app) as client:
        client.post(
            "/api/v1/scenarios/flood-adyar-01/tick",
            json={"steps": 1},
        )
        snap_before = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
        pending = [a for a in snap_before["approvals"] if a["status"] == "PENDING"]
        assert len(pending) >= 1
        app_card = pending[0]
        disp = next(d for d in snap_before["dispatches"] if d["id"] == app_card["dispatch_id"])
        alloc = next(al for al in snap_before["allocations"] if al["id"] == disp["allocation_id"])
        inv_before = next(
            i
            for i in snap_before["inventory"]
            if i["depot_node_id"] == alloc["depot_node_id"] and i["sku"] == alloc["sku"]
        )

        rej = client.post(
            f"/api/v1/approvals/{app_card['id']}/decide",
            json={
                "decision": "REJECTED",
                "operator_name": "SafetyLead",
                "note": "Hold convoy due to surge warning",
            },
        )
        assert rej.status_code == 200
        assert rej.json()["dispatch_status"] == "REJECTED"

        snap_after = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
        inv_after = next(
            i
            for i in snap_after["inventory"]
            if i["depot_node_id"] == alloc["depot_node_id"] and i["sku"] == alloc["sku"]
        )
        veh_after = next(v for v in snap_after["vehicles"] if v["id"] == disp["vehicle_id"])
        assert inv_after["qty_available"] == inv_before["qty_available"] + alloc["quantity"]
        assert inv_after["qty_reserved"] == inv_before["qty_reserved"] - alloc["quantity"]
        assert veh_after["status"] == "IDLE"


def test_comms_agent_gemini_fallback(tmp_path: Path) -> None:
    """Verify 17.ResponderCommsAgent falls back cleanly to template brief when Gemini fails."""
    app = create_app(_test_settings(tmp_path, gemini_key="fake-key", llm_mode="gemini"))
    with TestClient(app) as client:
        with patch.object(
            GeminiGateway, "generate_text", new=AsyncMock(return_value=(None, 0))
        ):
            res = client.post(
                "/api/v1/scenarios/flood-adyar-01/tick",
                json={"steps": 1},
            )
            assert res.status_code == 200

        execs = client.get(
            f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/executions",
            params={"agent_id": "17.ResponderCommsAgent"},
        ).json()
        assert len(execs) >= 1
        assert execs[0]["execution_mode"] == "GEMINI_FALLBACK"
        assert execs[0]["status"] == "SUCCESS"


def test_repeated_reroutes_count_as_one_unique_rerouted_dispatch(tmp_path: Path) -> None:
    """Verify REROUTED -> DELIVERED preserves KPI and repeated reroutes count as 1 dispatch."""
    app = create_app(_test_settings(tmp_path))
    with TestClient(app) as client:
        # Stage SOS at HOSP-ADYAR (assigns DEPOT-TAMBARAM -> JUNC-KATHIPARA -> ...)
        client.post(
            "/api/v1/incidents/ingest",
            json={
                "scenario_id": DEFAULT_SCENARIO_ID,
                "raw_text": "Adyar hospital needs 10 trauma kits urgently",
                "node_id": "HOSP-ADYAR",
            },
        )
        snap0 = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
        disp = next(d for d in snap0["dispatches"] if "HOSP-ADYAR" in d["primary_route_json"])
        appr = next(a for a in snap0["approvals"] if a["dispatch_id"] == disp["id"])
        client.post(
            f"/api/v1/approvals/{appr['id']}/decide",
            json={"decision": "APPROVED", "operator_name": "Ops", "note": "Go"},
        )

        # Reroute #1: close initial first edge (route[0] -> route[1])
        route0 = json.loads(disp["primary_route_json"])
        e1 = next(
            e for e in snap0["edges"]
            if e["from_node_id"] == route0[0] and e["to_node_id"] == route0[1]
        )
        client.post(
            f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/inject-chaos",
            json={"event_type": "CLOSE_ROAD", "target_id": e1["id"].split("-")[0]},
        )
        client.post(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/tick", json={"steps": 1})

        snap1 = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
        d1 = next(d for d in snap1["dispatches"] if d["id"] == disp["id"])
        assert d1["status"] == "REROUTED"
        assert d1["reroute_count"] == 1
        assert snap1["kpis"]["rerouted_dispatches"] == 1

        # Reroute #2: close the NEXT planned edge on the newly rerouted path!
        route1 = json.loads(d1["primary_route_json"])
        idx1 = int(d1["current_waypoint_idx"])
        assert idx1 + 1 < len(route1)
        e2 = next(
            e for e in snap1["edges"]
            if e["from_node_id"] == route1[idx1] and e["to_node_id"] == route1[idx1 + 1]
        )
        client.post(
            f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/inject-chaos",
            json={"event_type": "CLOSE_ROAD", "target_id": e2["id"].split("-")[0]},
        )
        client.post(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/tick", json={"steps": 1})

        snap2 = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
        d2 = next(d for d in snap2["dispatches"] if d["id"] == disp["id"])
        assert d2["reroute_count"] == 2
        # Multiple reroutes of the SAME dispatch must still count as 1 unique rerouted dispatch
        assert snap2["kpis"]["rerouted_dispatches"] == 1

        # Finish remaining ticks to DELIVERED and verify KPI persists
        client.post(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/tick", json={"steps": 6})
        snap3 = client.get(f"/api/v1/scenarios/{DEFAULT_SCENARIO_ID}/snapshot").json()
        d3 = next(d for d in snap3["dispatches"] if d["id"] == disp["id"])
        assert d3["status"] == "DELIVERED"
        assert d3["reroute_count"] == 2
        assert snap3["kpis"]["rerouted_dispatches"] == 1
