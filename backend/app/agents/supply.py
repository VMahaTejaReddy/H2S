"""Tier 2 Specialist Agents (06-10): Inventory, Forecast, Supplier Discovery, Replenishment, Cold Chain."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import networkx as nx

from app.core.base_agent import AgentResult, BaseAgent
from app.core.contracts import AgentMessage
from app.core.graph_utils import build_flood_graph


class InventoryLedgerAgent(BaseAgent):
    """06. Transactional ACID inventory ledger with idempotent reserve and release."""

    agent_id = "06.InventoryLedgerAgent"
    role = "ACID depot stock ledger and reservation manager"

    async def reserve_stock(
        self,
        *,
        scenario_id: str,
        incident_id: str,
        depot_node_id: str,
        sku: str,
        quantity: int,
        idempotency_key: str,
        trace_id: str,
    ) -> dict[str, Any]:
        """Atomically reserve inventory once per idempotency_key."""
        if quantity <= 0:
            raise ValueError("Reservation quantity must be positive")

        async def _tx(conn):  # type: ignore[no-untyped-def]
            row = await (
                await conn.execute(
                    """
                    SELECT id, qty_available, qty_reserved
                    FROM inventory_items
                    WHERE scenario_id = ? AND depot_node_id = ? AND sku = ?
                    """,
                    (scenario_id, depot_node_id, sku),
                )
            ).fetchone()
            if row is None or int(row["qty_available"]) < quantity:
                avail = int(row["qty_available"]) if row else 0
                return {"reserved": False, "reason": f"Insufficient {sku}: avail={avail}, req={quantity}"}

            await conn.execute(
                """
                UPDATE inventory_items
                SET qty_available = qty_available - ?, qty_reserved = qty_reserved + ?
                WHERE id = ?
                """,
                (quantity, quantity, row["id"]),
            )
            alloc_id = f"ALLOC-{uuid4().hex[:8].upper()}"
            await conn.execute(
                """
                INSERT INTO allocations (
                    id, scenario_id, incident_id, depot_node_id, sku, quantity, status, idempotency_key
                ) VALUES (?, ?, ?, ?, ?, ?, 'RESERVED', ?)
                """,
                (alloc_id, scenario_id, incident_id, depot_node_id, sku, quantity, idempotency_key),
            )
            return {
                "reserved": True,
                "allocation_id": alloc_id,
                "depot_node_id": depot_node_id,
                "sku": sku,
                "quantity": quantity,
            }

        res = await self.db.execute_idempotent(idempotency_key, "RESERVE_STOCK", _tx)
        if res.get("reserved"):
            await self.write_audit(
                scenario_id=scenario_id,
                trace_id=trace_id,
                action="STOCK_RESERVED",
                entity_type="allocation",
                entity_id=str(res["allocation_id"]),
                details=res,
            )
        return res

    async def release_stock(
        self,
        *,
        scenario_id: str,
        allocation_id: str,
        idempotency_key: str,
        trace_id: str,
    ) -> dict[str, Any]:
        """Atomically release reserved inventory back to available once per idempotency_key."""

        async def _tx(conn):  # type: ignore[no-untyped-def]
            alloc = await (
                await conn.execute(
                    "SELECT * FROM allocations WHERE id = ? AND scenario_id = ?",
                    (allocation_id, scenario_id),
                )
            ).fetchone()
            if alloc is None:
                return {"released": False, "reason": "Allocation not found"}
            if alloc["status"] == "RELEASED":
                return {"released": True, "allocation_id": allocation_id, "already_released": True}
            if alloc["status"] != "RESERVED":
                return {
                    "released": False,
                    "reason": f"Cannot release allocation in status {alloc['status']}",
                }

            qty = int(alloc["quantity"])
            await conn.execute(
                """
                UPDATE inventory_items
                SET qty_available = qty_available + ?,
                    qty_reserved = MAX(0, qty_reserved - ?)
                WHERE scenario_id = ? AND depot_node_id = ? AND sku = ?
                """,
                (qty, qty, scenario_id, alloc["depot_node_id"], alloc["sku"]),
            )
            await conn.execute(
                "UPDATE allocations SET status = 'RELEASED' WHERE id = ?",
                (allocation_id,),
            )
            return {"released": True, "allocation_id": allocation_id, "quantity_restored": qty}

        res = await self.db.execute_idempotent(idempotency_key, "RELEASE_STOCK", _tx)
        if res.get("released"):
            await self.write_audit(
                scenario_id=scenario_id,
                trace_id=trace_id,
                action="STOCK_RELEASED",
                entity_type="allocation",
                entity_id=allocation_id,
                details=res,
            )
        return res

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        action = str(message.payload.get("action", "AUDIT"))
        if action == "RESERVE":
            res = await self.reserve_stock(
                scenario_id=message.scenario_id,
                incident_id=str(message.payload["incident_id"]),
                depot_node_id=str(message.payload["depot_node_id"]),
                sku=str(message.payload["sku"]),
                quantity=int(message.payload["quantity"]),
                idempotency_key=message.idempotency_key,
                trace_id=message.trace_id,
            )
            return AgentResult(
                output=res,
                summary=f"Reserve {message.payload.get('sku')}: {res.get('reserved')}",
            )

        if action == "RELEASE":
            res = await self.release_stock(
                scenario_id=message.scenario_id,
                allocation_id=str(message.payload["allocation_id"]),
                idempotency_key=message.idempotency_key,
                trace_id=message.trace_id,
            )
            return AgentResult(
                output=res,
                summary=f"Release {message.payload.get('allocation_id')}: {res.get('released')}",
            )

        # Default AUDIT: detect low-threshold items and unmet SKU demand
        async with self.db.connect() as conn:
            inv_rows = [
                dict(r)
                for r in await (
                    await conn.execute(
                        "SELECT * FROM inventory_items WHERE scenario_id = ?",
                        (message.scenario_id,),
                    )
                ).fetchall()
            ]
            open_inc = await (
                await conn.execute(
                    """
                    SELECT needed_sku, SUM(needed_qty) AS total_needed
                    FROM incidents
                    WHERE scenario_id = ? AND status IN ('NEW', 'TRIAGED')
                    GROUP BY needed_sku
                    """,
                    (message.scenario_id,),
                )
            ).fetchall()

        totals_by_sku: dict[str, int] = {}
        shortages: list[dict[str, Any]] = []
        for item in inv_rows:
            sku = item["sku"]
            totals_by_sku[sku] = totals_by_sku.get(sku, 0) + int(item["qty_available"])
            if int(item["qty_available"]) <= int(item["min_threshold"]):
                shortages.append(
                    {
                        "depot_node_id": item["depot_node_id"],
                        "sku": sku,
                        "qty_available": item["qty_available"],
                        "deficit": max(10, int(item["min_threshold"]) * 2 - int(item["qty_available"])),
                    }
                )

        for req in open_inc:
            sku = req["needed_sku"]
            needed = int(req["total_needed"])
            avail = totals_by_sku.get(sku, 0)
            if avail < needed:
                shortages.append(
                    {
                        "depot_node_id": "DEPOT-GUINDY",
                        "sku": sku,
                        "qty_available": avail,
                        "deficit": needed - avail + 10,
                    }
                )

        return AgentResult(
            output={"inventory": inv_rows, "shortages": shortages},
            summary=f"Audited {len(inv_rows)} stock rows; shortages={len(shortages)}",
        )


class DemandForecastAgent(BaseAgent):
    """07. Projects 6-hour relief consumption per active incident zone."""

    agent_id = "07.DemandForecastAgent"
    role = "Short-horizon flood demand burn-rate forecaster"

    _BURN_PER_PERSON_6H = {
        "WATER_CAN_20L": 0.25,
        "MRE_FOOD_PACK": 1.0,
        "TRAUMA_KIT": 0.15,
        "INSULIN_COLD_BOX": 0.5,
    }

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        async with self.db.connect() as conn:
            rows = await (
                await conn.execute(
                    """
                    SELECT id, node_id, priority, affected_count, needed_sku, needed_qty
                    FROM incidents
                    WHERE scenario_id = ? AND status IN ('NEW', 'TRIAGED')
                    ORDER BY priority, severity_score DESC
                    """,
                    (message.scenario_id,),
                )
            ).fetchall()

        forecasts: list[dict[str, Any]] = []
        for r in rows:
            rate = self._BURN_PER_PERSON_6H.get(r["needed_sku"], 0.3)
            projected = max(int(r["needed_qty"]), int(round(int(r["affected_count"]) * rate)))
            forecasts.append(
                {
                    "incident_id": r["id"],
                    "node_id": r["node_id"],
                    "sku": r["needed_sku"],
                    "immediate_qty": int(r["needed_qty"]),
                    "projected_6h_qty": projected,
                }
            )

        return AgentResult(
            output={"forecasts": forecasts},
            summary=f"Computed 6h forecasts for {len(forecasts)} active incident(s)",
        )


class SupplierDiscoveryAgent(BaseAgent):
    """08. Finds flood-reachable suppliers matching stock shortages using NetworkX."""

    agent_id = "08.SupplierDiscoveryAgent"
    role = "Flood-reachable supplier discovery & ranking"

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        shortages = list(message.payload.get("shortages", []))
        if not shortages:
            return AgentResult(
                output={"ranked_suppliers": []},
                summary="No shortages requiring supplier discovery",
            )

        graph = await build_flood_graph(self.db, message.scenario_id, max_wading_m=0.85)
        async with self.db.connect() as conn:
            suppliers = [
                dict(s)
                for s in await (
                    await conn.execute(
                        "SELECT * FROM suppliers WHERE scenario_id = ?",
                        (message.scenario_id,),
                    )
                ).fetchall()
            ]

        ranked: list[dict[str, Any]] = []
        for short in shortages:
            sku = short["sku"]
            target_depot = short.get("depot_node_id", "DEPOT-GUINDY")
            for sup in suppliers:
                if sup["sku"] != sku or int(sup["qty_available"]) <= 0:
                    continue
                reachable = (
                    sup["node_id"] in graph
                    and target_depot in graph
                    and nx.has_path(graph, sup["node_id"], target_depot)
                )
                if not reachable:
                    continue
                path_len = nx.shortest_path_length(graph, sup["node_id"], target_depot, weight="weight")
                ranked.append(
                    {
                        "supplier_id": sup["id"],
                        "supplier_name": sup["name"],
                        "supplier_type": sup["supplier_type"],
                        "from_node_id": sup["node_id"],
                        "target_depot_id": target_depot,
                        "sku": sku,
                        "available_qty": int(sup["qty_available"]),
                        "requested_qty": min(int(sup["qty_available"]), int(short.get("deficit", 20))),
                        "unit_cost_inr": float(sup["unit_cost_inr"]),
                        "lead_time_min": int(sup["lead_time_min"]),
                        "transit_min": round(float(path_len), 2),
                    }
                )

        ranked.sort(key=lambda x: (x["unit_cost_inr"], x["lead_time_min"] + x["transit_min"]))
        return AgentResult(
            output={"ranked_suppliers": ranked},
            summary=f"Discovered {len(ranked)} reachable supplier match(es)",
        )


class ProcurementReplenishmentAgent(BaseAgent):
    """09. Converts ranked reachable suppliers into depot replenishment proposals."""

    agent_id = "09.ProcurementReplenishmentAgent"
    role = "Depot replenishment order planner"

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        ranked = list(message.payload.get("ranked_suppliers", []))
        proposals: list[dict[str, Any]] = []
        seen_skus: set[tuple[str, str]] = set()

        for sup in ranked:
            key = (sup["target_depot_id"], sup["sku"])
            if key in seen_skus:
                continue
            seen_skus.add(key)
            proposals.append(
                {
                    "proposal_id": f"REP-{uuid4().hex[:8].upper()}",
                    "supplier_id": sup["supplier_id"],
                    "supplier_name": sup["supplier_name"],
                    "target_depot_id": sup["target_depot_id"],
                    "sku": sup["sku"],
                    "quantity": sup["requested_qty"],
                    "estimated_cost_inr": round(sup["requested_qty"] * sup["unit_cost_inr"], 2),
                    "requires_approval": sup["unit_cost_inr"] > 0,
                }
            )

        if proposals:
            await self.write_audit(
                scenario_id=message.scenario_id,
                trace_id=message.trace_id,
                action="REPLENISHMENT_PROPOSED",
                entity_type="procurement",
                entity_id=proposals[0]["proposal_id"],
                details={"proposals": proposals},
            )

        return AgentResult(
            output={"replenishment_proposals": proposals},
            summary=f"Generated {len(proposals)} replenishment proposal(s)",
        )


class ColdChainComplianceAgent(BaseAgent):
    """10. Validates cold-chain thermal limits AFTER allocation & routing, BEFORE dispatch/approval."""

    agent_id = "10.ColdChainComplianceAgent"
    role = "Cold-chain transit SLA validator"

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        operations = list(message.payload.get("operations", []))
        if not operations:
            return AgentResult(
                output={"operations": [], "violations": 0},
                summary="No operations requiring cold-chain check",
            )

        async with self.db.connect() as conn:
            cc_rows = await (
                await conn.execute(
                    """
                    SELECT sku, is_cold_chain, MIN(max_transit_min) AS max_transit_min
                    FROM inventory_items
                    WHERE scenario_id = ?
                    GROUP BY sku, is_cold_chain
                    """,
                    (message.scenario_id,),
                )
            ).fetchall()
        cc_meta = {r["sku"]: dict(r) for r in cc_rows}

        violations = 0
        validated: list[dict[str, Any]] = []
        for op in operations:
            sku = op.get("sku", "")
            meta = cc_meta.get(sku, {"is_cold_chain": 0, "max_transit_min": 999})
            eta_min = float(op.get("eta_min", 0.0))
            is_cold = bool(meta["is_cold_chain"])
            max_transit = float(meta["max_transit_min"])

            if not is_cold:
                op["cold_chain_status"] = "NOT_APPLICABLE"
                op["cold_chain_margin_min"] = None
            else:
                margin = round(max_transit - eta_min, 2)
                op["cold_chain_margin_min"] = margin
                if margin < 0:
                    op["cold_chain_status"] = "BREACH"
                    violations += 1
                elif margin <= 8.0:
                    op["cold_chain_status"] = "MARGIN_LOW"
                else:
                    op["cold_chain_status"] = "COMPLIANT"
            validated.append(op)

        return AgentResult(
            output={"operations": validated, "violations": violations},
            summary=f"Cold-chain checked {len(validated)} op(s); violations={violations}",
        )
