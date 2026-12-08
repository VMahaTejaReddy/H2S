"""Tier 3 Specialist Agents (11-14): Allocation, Fleet Assignment, NetworkX Routing, Dispatch."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import networkx as nx

from app.agents.supply import InventoryLedgerAgent
from app.core.base_agent import AgentResult, BaseAgent
from app.core.contracts import AgentMessage
from app.core.dispatcher import EventDispatcher
from app.core.graph_utils import build_flood_graph, compute_route_metrics
from app.db.database import DatabaseManager, utc_now_iso


class ResourceAllocationAgent(BaseAgent):
    """11. Priority-weighted multi-depot allocation paired with ACID inventory reservation."""

    agent_id = "11.ResourceAllocationAgent"
    role = "Priority-weighted supply-to-demand allocator"

    def __init__(
        self,
        db: DatabaseManager,
        dispatcher: EventDispatcher,
        inventory_agent: InventoryLedgerAgent,
    ) -> None:
        super().__init__(db, dispatcher)
        self.inventory_agent = inventory_agent

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        async with self.db.connect() as conn:
            incidents = await (
                await conn.execute(
                    """
                    SELECT id, node_id, priority, severity_score, needed_sku, needed_qty
                    FROM incidents
                    WHERE scenario_id = ? AND status = 'TRIAGED'
                    ORDER BY priority ASC, severity_score DESC, created_at ASC
                    """,
                    (message.scenario_id,),
                )
            ).fetchall()
            if not incidents:
                return AgentResult(output={"plans": []}, summary="Allocated 0 relief plan(s)")

            stock_rows = await (
                await conn.execute(
                    """
                    SELECT depot_node_id, sku, qty_available
                    FROM inventory_items
                    WHERE scenario_id = ? AND qty_available > 0
                    ORDER BY qty_available DESC
                    """,
                    (message.scenario_id,),
                )
            ).fetchall()
            prior_rows = await (
                await conn.execute(
                    """
                    SELECT incident_id, COUNT(*) AS cnt
                    FROM allocations
                    WHERE scenario_id = ?
                    GROUP BY incident_id
                    """,
                    (message.scenario_id,),
                )
            ).fetchall()

        depots_by_sku: dict[str, list[dict[str, Any]]] = {}
        for row in stock_rows:
            depots_by_sku.setdefault(row["sku"], []).append(dict(row))
        prior_counts = {r["incident_id"]: int(r["cnt"]) for r in prior_rows}

        plans: list[dict[str, Any]] = []
        for inc in incidents:
            depots = depots_by_sku.get(inc["needed_sku"], [])
            if not depots:
                continue
            # Always pick the depot with highest remaining available stock
            depots.sort(key=lambda d: int(d["qty_available"]), reverse=True)
            chosen = depots[0]
            alloc_qty = min(int(inc["needed_qty"]), int(chosen["qty_available"]))
            if alloc_qty <= 0:
                continue

            prior_cnt = prior_counts.get(inc["id"], 0)
            idem_key = (
                f"alloc:{message.scenario_id}:{inc['id']}:"
                f"{chosen['depot_node_id']}:{inc['needed_sku']}:v{prior_cnt}"
            )
            res = await self.inventory_agent.reserve_stock(
                scenario_id=message.scenario_id,
                incident_id=inc["id"],
                depot_node_id=chosen["depot_node_id"],
                sku=inc["needed_sku"],
                quantity=alloc_qty,
                idempotency_key=idem_key,
                trace_id=message.trace_id,
            )
            if not res.get("reserved"):
                continue

            chosen["qty_available"] = int(chosen["qty_available"]) - alloc_qty
            prior_counts[inc["id"]] = prior_cnt + 1

            async with self.db.transaction() as conn:
                await conn.execute(
                    "UPDATE incidents SET status = 'ALLOCATED' WHERE id = ?",
                    (inc["id"],),
                )

            plans.append(
                {
                    "allocation_id": res["allocation_id"],
                    "incident_id": inc["id"],
                    "target_node_id": inc["node_id"],
                    "depot_node_id": chosen["depot_node_id"],
                    "sku": inc["needed_sku"],
                    "quantity": alloc_qty,
                    "priority": inc["priority"],
                }
            )

        return AgentResult(
            output={"plans": plans},
            summary=f"Allocated {len(plans)} relief plan(s)",
        )


class FleetAssignmentAgent(BaseAgent):
    """12. Matches allocated cargo and terrain/cold-chain constraints to available vehicles."""

    agent_id = "12.FleetAssignmentAgent"
    role = "Terrain-aware & cold-chain vehicle matcher"

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        plans = list(message.payload.get("plans", []))
        if not plans:
            return AgentResult(output={"assignments": []}, summary="No allocation plans to assign")

        async with self.db.connect() as conn:
            vehicles = [
                dict(v)
                for v in await (
                    await conn.execute(
                        """
                        SELECT * FROM vehicles
                        WHERE scenario_id = ? AND status = 'IDLE' AND fuel_pct >= 20.0
                        """,
                        (message.scenario_id,),
                    )
                ).fetchall()
            ]
            cc_rows = await (
                await conn.execute(
                    "SELECT sku, MAX(is_cold_chain) AS is_cold_chain FROM inventory_items WHERE scenario_id = ? GROUP BY sku",
                    (message.scenario_id,),
                )
            ).fetchall()
        cold_skus = {r["sku"] for r in cc_rows if int(r["is_cold_chain"]) == 1}
        unit_weights = {
            "WATER_CAN_20L": 20.0,
            "MRE_FOOD_PACK": 2.0,
            "TRAUMA_KIT": 5.0,
            "INSULIN_COLD_BOX": 2.0,
        }

        used_vehicle_ids: set[str] = set()
        assignments: list[dict[str, Any]] = []
        graph_cache: dict[float, nx.DiGraph] = {}

        for plan in plans:
            needs_cold = plan["sku"] in cold_skus
            cargo_kg = unit_weights.get(plan["sku"], 5.0) * int(plan["quantity"])
            candidates = [
                v
                for v in vehicles
                if v["id"] not in used_vehicle_ids
                and (not needs_cold or int(v["cold_chain_capable"]) == 1)
                and float(v["capacity_kg"]) >= cargo_kg
            ]
            if not candidates:
                candidates = [
                    v
                    for v in vehicles
                    if v["id"] not in used_vehicle_ids
                    and (not needs_cold or int(v["cold_chain_capable"]) == 1)
                ]
            if not candidates:
                continue

            # Filter to vehicles that can actually traverse current flood depths
            reachable_candidates: list[dict[str, Any]] = []
            for v in candidates:
                wading = float(v["max_wading_m"])
                if wading not in graph_cache:
                    graph_cache[wading] = await build_flood_graph(
                        self.db, message.scenario_id, max_wading_m=wading
                    )
                g = graph_cache[wading]
                if (
                    plan["depot_node_id"] in g
                    and plan["target_node_id"] in g
                    and nx.has_path(g, plan["depot_node_id"], plan["target_node_id"])
                ):
                    reachable_candidates.append(v)

            pool = reachable_candidates or candidates
            pool.sort(
                key=lambda v: (
                    0 if v["current_node_id"] == plan["depot_node_id"] else 1,
                    -float(v["max_wading_m"]),
                    -float(v["fuel_pct"]),
                )
            )
            chosen = pool[0]
            used_vehicle_ids.add(chosen["id"])
            assignments.append(
                {
                    **plan,
                    "vehicle_id": chosen["id"],
                    "vehicle_callsign": chosen["callsign"],
                    "vehicle_type": chosen["vehicle_type"],
                    "max_wading_m": float(chosen["max_wading_m"]),
                    "vehicle_node_id": chosen["current_node_id"],
                }
            )

        return AgentResult(
            output={"assignments": assignments},
            summary=f"Matched {len(assignments)} vehicle(s) to relief plans",
        )


class DynamicRouteAgent(BaseAgent):
    """13. Computes primary and backup flood-safe routes using NetworkX."""

    agent_id = "13.DynamicRouteAgent"
    role = "NetworkX dynamic flood-aware pathfinder"

    async def compute_routes_for_vehicle(
        self,
        *,
        scenario_id: str,
        origin_node_id: str,
        target_node_id: str,
        max_wading_m: float,
        graph: nx.DiGraph | None = None,
    ) -> dict[str, Any] | None:
        """Compute primary shortest safe path and optional backup route."""
        if graph is None:
            graph = await build_flood_graph(
                self.db, scenario_id, max_wading_m=max_wading_m
            )
        if origin_node_id not in graph or target_node_id not in graph:
            return None
        if not nx.has_path(graph, origin_node_id, target_node_id):
            return None

        primary = nx.shortest_path(
            graph, origin_node_id, target_node_id, weight="weight"
        )
        primary_metrics = compute_route_metrics(graph, primary)

        # Compute alternative backup route by penalizing first intermediate corridor
        backup: list[str] = []
        if len(primary) >= 3:
            alt_graph = graph.copy()
            u, v = primary[0], primary[1]
            if alt_graph.has_edge(u, v):
                alt_graph[u][v]["weight"] = float(alt_graph[u][v]["weight"]) * 4.5
            if nx.has_path(alt_graph, origin_node_id, target_node_id):
                cand = nx.shortest_path(
                    alt_graph, origin_node_id, target_node_id, weight="weight"
                )
                if cand != primary:
                    backup = cand

        origin_data = graph.nodes[origin_node_id]
        dest_data = graph.nodes[target_node_id]
        maps_url = (
            f"https://www.google.com/maps/dir/?api=1"
            f"&origin={origin_data['lat']},{origin_data['lng']}"
            f"&destination={dest_data['lat']},{dest_data['lng']}"
            f"&travelmode=driving"
        )

        return {
            "primary_route": primary,
            "backup_route": backup,
            "eta_min": primary_metrics["eta_min"],
            "distance_km": primary_metrics["distance_km"],
            "risk_score": primary_metrics["risk_score"],
            "google_maps_url": maps_url,
        }

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        assignments = list(message.payload.get("assignments", []))
        routed_ops: list[dict[str, Any]] = []
        graph_cache: dict[float, nx.DiGraph] = {}

        for item in assignments:
            wading = float(item["max_wading_m"])
            if wading not in graph_cache:
                graph_cache[wading] = await build_flood_graph(
                    self.db, message.scenario_id, max_wading_m=wading
                )
            route_info = await self.compute_routes_for_vehicle(
                scenario_id=message.scenario_id,
                origin_node_id=item["depot_node_id"],
                target_node_id=item["target_node_id"],
                max_wading_m=wading,
                graph=graph_cache[wading],
            )
            if route_info is None:
                continue
            routed_ops.append({**item, **route_info})

        return AgentResult(
            output={"routed_operations": routed_ops},
            summary=f"Computed NetworkX primary & backup routes for {len(routed_ops)} operation(s)",
        )


class DispatchExecutionAgent(BaseAgent):
    """14. Stages dispatches for HITL approval, steps active missions, and reroutes on closures."""

    agent_id = "14.DispatchExecutionAgent"
    role = "Dispatch staging, waypoint stepping & dynamic rerouting"

    def __init__(
        self,
        db: DatabaseManager,
        dispatcher: EventDispatcher,
        route_agent: DynamicRouteAgent,
    ) -> None:
        super().__init__(db, dispatcher)
        self.route_agent = route_agent

    async def _stage_operations(
        self, message: AgentMessage, operations: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        staged: list[dict[str, Any]] = []
        for op in operations:
            idem_key = f"dispatch:{message.scenario_id}:{op['incident_id']}:{op['allocation_id']}"

            async def _tx(conn):  # type: ignore[no-untyped-def]
                disp_id = f"DSP-{uuid4().hex[:8].upper()}"
                await conn.execute(
                    """
                    INSERT INTO dispatches (
                        id, scenario_id, trace_id, incident_id, vehicle_id, allocation_id,
                        primary_route_json, backup_route_json, current_waypoint_idx,
                        eta_min, risk_score, google_maps_url, status, idempotency_key, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, 'AWAITING_APPROVAL', ?, ?)
                    """,
                    (
                        disp_id,
                        message.scenario_id,
                        message.trace_id,
                        op["incident_id"],
                        op["vehicle_id"],
                        op["allocation_id"],
                        json.dumps(op["primary_route"]),
                        json.dumps(op["backup_route"]),
                        float(op["eta_min"]),
                        float(op["risk_score"]),
                        op["google_maps_url"],
                        idem_key,
                        utc_now_iso(),
                    ),
                )
                await conn.execute(
                    "UPDATE vehicles SET status = 'LOADING' WHERE id = ?",
                    (op["vehicle_id"],),
                )
                return {**op, "dispatch_id": disp_id, "status": "AWAITING_APPROVAL"}

            created = await self.db.execute_idempotent(
                idem_key, "CREATE_DISPATCH", _tx
            )
            staged.append(created)
        return staged

    async def _step_active_dispatches(self, message: AgentMessage) -> dict[str, Any]:
        progressed = 0
        rerouted = 0
        delivered = 0
        active_list: list[dict[str, Any]] = []

        async with self.db.connect() as conn:
            rows = [
                dict(r)
                for r in await (
                    await conn.execute(
                        """
                        SELECT d.*, v.max_wading_m, v.fuel_pct, i.node_id AS target_node_id
                        FROM dispatches d
                        JOIN vehicles v ON v.id = d.vehicle_id
                        JOIN incidents i ON i.id = d.incident_id
                        WHERE d.scenario_id = ? AND d.status IN ('EN_ROUTE', 'REROUTED')
                        """,
                        (message.scenario_id,),
                    )
                ).fetchall()
            ]
            edges = {
                (e["from_node_id"], e["to_node_id"]): dict(e)
                for e in await (
                    await conn.execute(
                        "SELECT from_node_id, to_node_id, status, current_depth_m FROM map_edges WHERE scenario_id = ?",
                        (message.scenario_id,),
                    )
                ).fetchall()
            }
            nodes = {
                n["id"]: dict(n)
                for n in await (
                    await conn.execute(
                        "SELECT id, lat, lng FROM map_nodes WHERE scenario_id = ?",
                        (message.scenario_id,),
                    )
                ).fetchall()
            }

        for disp in rows:
            route: list[str] = json.loads(disp["primary_route_json"])
            idx = int(disp["current_waypoint_idx"])
            if idx + 1 >= len(route):
                continue

            curr_node = route[idx]
            next_node = route[idx + 1]
            edge = edges.get((curr_node, next_node))
            edge_blocked = (
                edge is None
                or edge["status"] == "CLOSED"
                or float(edge["current_depth_m"]) > float(disp["max_wading_m"])
            )

            new_status = disp["status"]
            if edge_blocked:
                new_route_info = await self.route_agent.compute_routes_for_vehicle(
                    scenario_id=message.scenario_id,
                    origin_node_id=curr_node,
                    target_node_id=disp["target_node_id"],
                    max_wading_m=float(disp["max_wading_m"]),
                )
                if new_route_info is None:
                    await self.write_audit(
                        scenario_id=message.scenario_id,
                        trace_id=message.trace_id,
                        action="REROUTE_BLOCKED",
                        entity_type="dispatch",
                        entity_id=disp["id"],
                        details={"at_node": curr_node, "target": disp["target_node_id"]},
                    )
                    continue
                route = new_route_info["primary_route"]
                idx = 0
                next_node = route[1] if len(route) > 1 else route[0]
                new_status = "REROUTED"
                rerouted += 1
                async with self.db.transaction() as conn:
                    await conn.execute(
                        """
                        UPDATE dispatches
                        SET primary_route_json = ?, backup_route_json = ?,
                            current_waypoint_idx = 0, eta_min = ?, risk_score = ?,
                            status = 'REROUTED', reroute_count = reroute_count + 1
                        WHERE id = ?
                        """,
                        (
                            json.dumps(route),
                            json.dumps(new_route_info["backup_route"]),
                            new_route_info["eta_min"],
                            new_route_info["risk_score"],
                            disp["id"],
                        ),
                    )
                await self.write_audit(
                    scenario_id=message.scenario_id,
                    trace_id=message.trace_id,
                    action="DISPATCH_REROUTED",
                    entity_type="dispatch",
                    entity_id=disp["id"],
                    details={"from_node": curr_node, "new_route": route},
                )

            # Advance vehicle one waypoint along route
            new_idx = min(idx + 1, len(route) - 1)
            arrived_node = route[new_idx]
            coords = nodes[arrived_node]
            is_delivered = new_idx >= len(route) - 1

            async with self.db.transaction() as conn:
                await conn.execute(
                    """
                    UPDATE vehicles
                    SET current_node_id = ?, lat = ?, lng = ?,
                        fuel_pct = MAX(5.0, fuel_pct - 2.5),
                        status = ?
                    WHERE id = ?
                    """,
                    (
                        arrived_node,
                        coords["lat"],
                        coords["lng"],
                        "IDLE" if is_delivered else "EN_ROUTE",
                        disp["vehicle_id"],
                    ),
                )
                await conn.execute(
                    """
                    UPDATE dispatches
                    SET current_waypoint_idx = ?, status = ?
                    WHERE id = ?
                    """,
                    (
                        new_idx,
                        "DELIVERED" if is_delivered else new_status,
                        disp["id"],
                    ),
                )
                if is_delivered:
                    await conn.execute(
                        "UPDATE allocations SET status = 'DELIVERED' WHERE id = ?",
                        (disp["allocation_id"],),
                    )
                    await conn.execute(
                        "UPDATE incidents SET status = 'RESOLVED' WHERE id = ?",
                        (disp["incident_id"],),
                    )
                    delivered += 1
                    await conn.execute(
                        """
                        INSERT INTO audit_logs (
                            id, scenario_id, trace_id, actor, action,
                            entity_type, entity_id, details_json, created_at
                        ) VALUES (?, ?, ?, ?, 'MISSION_DELIVERED', 'dispatch', ?, ?, ?)
                        """,
                        (
                            f"AUD-{uuid4().hex[:10]}",
                            message.scenario_id,
                            message.trace_id,
                            self.agent_id,
                            disp["id"],
                            json.dumps({"arrived_node": arrived_node}),
                            utc_now_iso(),
                        ),
                    )
            progressed += 1
            active_list.append({"dispatch_id": disp["id"], "status": "DELIVERED" if is_delivered else new_status})

        return {
            "progressed": progressed,
            "rerouted": rerouted,
            "delivered": delivered,
            "active": active_list,
        }

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        action = str(message.payload.get("action", "STAGE"))
        if action == "STEP_ACTIVE":
            step_res = await self._step_active_dispatches(message)
            return AgentResult(
                output=step_res,
                summary=f"Stepped {step_res['progressed']} dispatch(es): rerouted={step_res['rerouted']}, delivered={step_res['delivered']}",
            )

        operations = list(message.payload.get("operations", []))
        staged = await self._stage_operations(message, operations)
        return AgentResult(
            output={"staged_dispatches": staged},
            summary=f"Staged {len(staged)} dispatch(es) for mandatory HITL approval",
        )
