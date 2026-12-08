"""Tier 4 Specialist Agents (15-18): HITL Approval Gate, Watchdog, Comms, Audit Analytics."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from app.core.base_agent import AgentResult, BaseAgent
from app.core.contracts import AgentMessage, ExecutionMode
from app.core.dispatcher import EventDispatcher
from app.core.gemini_gateway import GeminiGateway
from app.db.database import DatabaseManager, utc_now_iso


class ConflictStateError(Exception):
    """Raised when an approval or dispatch state transition is invalid."""


class HumanApprovalGateAgent(BaseAgent):
    """15. Mandatory policy gate requiring human decision prior to dispatch execution."""

    agent_id = "15.HumanApprovalGateAgent"
    role = "Deterministic safety policy & HITL approval gate"

    async def decide_approval(
        self,
        *,
        approval_id: str,
        decision: str,
        operator_name: str,
        note: str,
        idempotency_key: str,
        trace_id: str,
    ) -> dict[str, Any]:
        """Atomically approve or reject a pending dispatch once per idempotency_key."""
        normalized = decision.strip().upper()
        if normalized not in {"APPROVED", "REJECTED"}:
            raise ValueError("decision must be APPROVED or REJECTED")

        async def _tx(conn):  # type: ignore[no-untyped-def]
            app_row = await (
                await conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,))
            ).fetchone()
            if app_row is None:
                raise KeyError(f"Approval {approval_id} not found")

            if app_row["status"] != "PENDING":
                disp_row = await (
                    await conn.execute(
                        "SELECT status FROM dispatches WHERE id = ?",
                        (app_row["dispatch_id"],),
                    )
                ).fetchone()
                disp_status = disp_row["status"] if disp_row else "UNKNOWN"
                if app_row["status"] != normalized:
                    raise ConflictStateError(
                        f"Approval {approval_id} is already {app_row['status']}; cannot transition to {normalized}"
                    )
                return {
                    "approval_id": approval_id,
                    "status": app_row["status"],
                    "dispatch_id": app_row["dispatch_id"],
                    "dispatch_status": disp_status,
                    "already_decided": True,
                }

            disp = await (
                await conn.execute(
                    "SELECT * FROM dispatches WHERE id = ?", (app_row["dispatch_id"],)
                )
            ).fetchone()
            if disp is None:
                raise KeyError(f"Linked dispatch {app_row['dispatch_id']} missing")
            if disp["status"] != "AWAITING_APPROVAL":
                raise ConflictStateError(
                    f"Dispatch {disp['id']} is in status {disp['status']} and cannot be decided"
                )

            now = utc_now_iso()
            await conn.execute(
                """
                UPDATE approvals
                SET status = ?, decided_by = ?, decision_note = ?, decided_at = ?
                WHERE id = ?
                """,
                (normalized, operator_name[:80], note[:300], now, approval_id),
            )

            if normalized == "APPROVED":
                new_disp_status = "EN_ROUTE"
                await conn.execute(
                    "UPDATE dispatches SET status = 'EN_ROUTE' WHERE id = ?",
                    (disp["id"],),
                )
                await conn.execute(
                    "UPDATE vehicles SET status = 'EN_ROUTE' WHERE id = ?",
                    (disp["vehicle_id"],),
                )
                await conn.execute(
                    "UPDATE allocations SET status = 'IN_TRANSIT' WHERE id = ?",
                    (disp["allocation_id"],),
                )
            else:
                new_disp_status = "REJECTED"
                await conn.execute(
                    "UPDATE dispatches SET status = 'REJECTED' WHERE id = ?",
                    (disp["id"],),
                )
                await conn.execute(
                    "UPDATE vehicles SET status = 'IDLE' WHERE id = ?",
                    (disp["vehicle_id"],),
                )
                await conn.execute(
                    "UPDATE incidents SET status = 'ON_HOLD' WHERE id = ?",
                    (disp["incident_id"],),
                )
                alloc = await (
                    await conn.execute(
                        "SELECT * FROM allocations WHERE id = ?",
                        (disp["allocation_id"],),
                    )
                ).fetchone()
                if alloc is not None and alloc["status"] != "RELEASED":
                    qty = int(alloc["quantity"])
                    await conn.execute(
                        """
                        UPDATE inventory_items
                        SET qty_available = qty_available + ?,
                            qty_reserved = MAX(0, qty_reserved - ?)
                        WHERE scenario_id = ? AND depot_node_id = ? AND sku = ?
                        """,
                        (
                            qty,
                            qty,
                            app_row["scenario_id"],
                            alloc["depot_node_id"],
                            alloc["sku"],
                        ),
                    )
                    await conn.execute(
                        "UPDATE allocations SET status = 'RELEASED' WHERE id = ?",
                        (alloc["id"],),
                    )

            await conn.execute(
                """
                INSERT INTO audit_logs (
                    id, scenario_id, trace_id, actor, action,
                    entity_type, entity_id, details_json, created_at
                ) VALUES (?, ?, ?, ?, ?, 'approval', ?, ?, ?)
                """,
                (
                    f"AUD-{uuid4().hex[:10]}",
                    app_row["scenario_id"],
                    trace_id,
                    operator_name[:80],
                    f"APPROVAL_{normalized}",
                    approval_id,
                    json.dumps(
                        {
                            "dispatch_id": disp["id"],
                            "dispatch_status": new_disp_status,
                            "note": note[:200],
                        }
                    ),
                    now,
                ),
            )
            return {
                "approval_id": approval_id,
                "status": normalized,
                "dispatch_id": disp["id"],
                "dispatch_status": new_disp_status,
                "already_decided": False,
            }

        return await self.db.execute_idempotent(
            idempotency_key, f"APPROVAL_{normalized}", _tx
        )

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        dispatches = list(message.payload.get("dispatches", []))
        created_approvals: list[dict[str, Any]] = []

        for disp in dispatches:
            rules: list[str] = ["MANDATORY_DISPATCH_GATE"]
            risk_score = float(disp.get("risk_score", 0.0))
            if risk_score >= 0.45:
                rules.append("FLOOD_HAZARD_CORRIDOR")
            cc_status = disp.get("cold_chain_status", "NOT_APPLICABLE")
            if cc_status in {"MARGIN_LOW", "BREACH"}:
                rules.append(f"COLD_CHAIN_{cc_status}")
            if disp.get("priority") == "P0":
                rules.append("P0_LIFE_SAFETY_DISPATCH")

            risk_summary = (
                f"{disp.get('vehicle_callsign', 'UNIT')} carrying {disp.get('quantity')}x {disp.get('sku')} "
                f"to {disp.get('target_node_id')} via {' -> '.join(disp.get('primary_route', []))} "
                f"(ETA {disp.get('eta_min')}m, FloodRisk {risk_score:.2f})"
            )
            idem_key = f"approval:{message.scenario_id}:{disp['dispatch_id']}"

            async def _tx(conn):  # type: ignore[no-untyped-def]
                app_id = f"APR-{uuid4().hex[:8].upper()}"
                await conn.execute(
                    """
                    INSERT INTO approvals (
                        id, scenario_id, dispatch_id, rules_triggered_json,
                        risk_summary, brief_text, status, idempotency_key, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?, ?)
                    """,
                    (
                        app_id,
                        message.scenario_id,
                        disp["dispatch_id"],
                        json.dumps(rules),
                        risk_summary,
                        risk_summary,
                        idem_key,
                        utc_now_iso(),
                    ),
                )
                return {
                    "approval_id": app_id,
                    "dispatch_id": disp["dispatch_id"],
                    "rules": rules,
                    "risk_summary": risk_summary,
                    "primary_route": disp.get("primary_route", []),
                    "backup_route": disp.get("backup_route", []),
                    "target_node_id": disp.get("target_node_id"),
                    "eta_min": disp.get("eta_min"),
                    "risk_score": risk_score,
                    "sku": disp.get("sku"),
                    "quantity": disp.get("quantity"),
                    "cold_chain_status": cc_status,
                }

            app_rec = await self.db.execute_idempotent(
                idem_key, "CREATE_APPROVAL", _tx
            )
            created_approvals.append(app_rec)

        return AgentResult(
            output={"approvals": created_approvals},
            summary=f"Created {len(created_approvals)} HITL approval gate(s)",
        )


class TelemetryWatchdogAgent(BaseAgent):
    """16. Monitors active dispatches for low fuel, high risk, or stalled corridors."""

    agent_id = "16.TelemetryWatchdogAgent"
    role = "Active fleet telemetry & anomaly watchdog"

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        anomalies: list[dict[str, Any]] = []
        async with self.db.connect() as conn:
            rows = await (
                await conn.execute(
                    """
                    SELECT d.id AS dispatch_id, d.risk_score, d.status,
                           v.id AS vehicle_id, v.callsign, v.fuel_pct
                    FROM dispatches d
                    JOIN vehicles v ON v.id = d.vehicle_id
                    WHERE d.scenario_id = ? AND d.status IN ('EN_ROUTE', 'REROUTED')
                    """,
                    (message.scenario_id,),
                )
            ).fetchall()

        for row in rows:
            if float(row["fuel_pct"]) <= 25.0:
                anomalies.append(
                    {
                        "dispatch_id": row["dispatch_id"],
                        "callsign": row["callsign"],
                        "type": "LOW_FUEL",
                        "value": row["fuel_pct"],
                    }
                )
            if float(row["risk_score"]) >= 0.75:
                anomalies.append(
                    {
                        "dispatch_id": row["dispatch_id"],
                        "callsign": row["callsign"],
                        "type": "HIGH_FLOOD_RISK",
                        "value": row["risk_score"],
                    }
                )

        if anomalies:
            await self.write_audit(
                scenario_id=message.scenario_id,
                trace_id=message.trace_id,
                action="WATCHDOG_ANOMALY",
                entity_type="dispatch",
                entity_id=anomalies[0]["dispatch_id"],
                details={"anomalies": anomalies},
            )

        return AgentResult(
            output={"monitored": len(rows), "anomalies": anomalies},
            summary=f"Monitored {len(rows)} active dispatch(es); anomalies={len(anomalies)}",
        )


class ResponderCommsAgent(BaseAgent):
    """17. Generates operator approval briefs (Gemini optional #2 + deterministic template)."""

    agent_id = "17.ResponderCommsAgent"
    role = "Operator decision brief & responder comms generator"
    uses_gemini = True

    def __init__(
        self,
        db: DatabaseManager,
        dispatcher: EventDispatcher,
        gemini: GeminiGateway,
    ) -> None:
        super().__init__(db, dispatcher)
        self.gemini = gemini

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        approvals = list(message.payload.get("approvals", []))
        if not approvals:
            return AgentResult(output={"briefs_generated": 0}, summary="No pending approvals to brief")

        async with self.db.connect() as conn:
            sc = await (
                await conn.execute(
                    "SELECT llm_mode FROM scenarios WHERE id = ?",
                    (message.scenario_id,),
                )
            ).fetchone()
            llm_mode = sc["llm_mode"] if sc else "off"
            nodes = {
                n["id"]: dict(n)
                for n in await (
                    await conn.execute(
                        "SELECT id, name, plus_code FROM map_nodes WHERE scenario_id = ?",
                        (message.scenario_id,),
                    )
                ).fetchall()
            }

        total_tokens = 0
        final_mode = ExecutionMode.DETERMINISTIC
        fallback_reason: str | None = None
        updated = 0

        for app in approvals:
            target = nodes.get(str(app.get("target_node_id")), {})
            plus_code = target.get("plus_code", "N/A")
            target_name = target.get("name", app.get("target_node_id", "Target"))
            backup_txt = (
                " -> ".join(app.get("backup_route", []))
                if app.get("backup_route")
                else "No backup corridor needed"
            )
            deterministic_brief = (
                f"APPROVAL BRIEF [{app['approval_id']}]: Dispatch {app.get('quantity')}x {app.get('sku')} "
                f"to {target_name} (Plus Code {plus_code}). "
                f"Route: {' -> '.join(app.get('primary_route', []))} | ETA {app.get('eta_min')}m | "
                f"FloodRisk {float(app.get('risk_score', 0.0)):.2f} | ColdChain={app.get('cold_chain_status')}. "
                f"Backup: {backup_txt}. Rules: {', '.join(app.get('rules', []))}."
            )

            brief = deterministic_brief
            if llm_mode == "gemini":
                sys_prompt = (
                    "Write a crisp 2-sentence emergency dispatch approval brief for a flood "
                    "operations commander stating cargo, Plus Code, flood risk, and recommendation."
                )
                gem_text, tok = await self.gemini.generate_text(
                    system_instruction=sys_prompt,
                    user_content=deterministic_brief,
                    scenario_llm_mode=llm_mode,
                )
                if gem_text:
                    brief = gem_text[:600]
                    total_tokens += tok
                    final_mode = ExecutionMode.GEMINI
                else:
                    final_mode = ExecutionMode.GEMINI_FALLBACK
                    fallback_reason = self.gemini.last_error or "GEMINI_UNAVAILABLE"

            async with self.db.transaction() as conn:
                await conn.execute(
                    "UPDATE approvals SET brief_text = ? WHERE id = ?",
                    (brief, app["approval_id"]),
                )
                if total_tokens > 0:
                    await conn.execute(
                        "UPDATE scenarios SET llm_tokens_used = llm_tokens_used + ? WHERE id = ?",
                        (total_tokens, message.scenario_id),
                    )
            updated += 1

        fb_note = f" [fallback={fallback_reason}]" if fallback_reason else ""
        return AgentResult(
            output={"briefs_generated": updated, "fallback_reason": fallback_reason},
            summary=f"Generated {updated} operator approval brief(s){fb_note}",
            execution_mode=final_mode,
            tokens_used=total_tokens,
        )


class AuditAnalyticsAgent(BaseAgent):
    """18. Computes live flood response KPIs and records cycle analytics audit trail."""

    agent_id = "18.AuditAnalyticsAgent"
    role = "Real-time KPI aggregator & audit logger"

    async def compute_kpis(self, scenario_id: str) -> dict[str, Any]:
        """Compute live operational metrics directly from SQLite tables."""
        async with self.db.connect() as conn:
            open_inc = (
                await (
                    await conn.execute(
                        "SELECT COUNT(*) FROM incidents WHERE scenario_id = ? AND status != 'RESOLVED'",
                        (scenario_id,),
                    )
                ).fetchone()
            )[0]
            resolved_inc = (
                await (
                    await conn.execute(
                        "SELECT COUNT(*) FROM incidents WHERE scenario_id = ? AND status = 'RESOLVED'",
                        (scenario_id,),
                    )
                ).fetchone()
            )[0]
            pending_app = (
                await (
                    await conn.execute(
                        "SELECT COUNT(*) FROM approvals WHERE scenario_id = ? AND status = 'PENDING'",
                        (scenario_id,),
                    )
                ).fetchone()
            )[0]
            delivered_disp = (
                await (
                    await conn.execute(
                        "SELECT COUNT(*) FROM dispatches WHERE scenario_id = ? AND status = 'DELIVERED'",
                        (scenario_id,),
                    )
                ).fetchone()
            )[0]
            rerouted_disp = (
                await (
                    await conn.execute(
                        "SELECT COUNT(*) FROM dispatches WHERE scenario_id = ? AND (reroute_count > 0 OR status = 'REROUTED')",
                        (scenario_id,),
                    )
                ).fetchone()
            )[0]
            closed_edges = (
                await (
                    await conn.execute(
                        "SELECT COUNT(*) FROM map_edges WHERE scenario_id = ? AND status = 'CLOSED'",
                        (scenario_id,),
                    )
                ).fetchone()
            )[0]
            exec_stats = await (
                await conn.execute(
                    """
                    SELECT COUNT(*) AS runs, COALESCE(AVG(duration_ms), 0.0) AS avg_ms,
                           COALESCE(SUM(tokens_used), 0) AS tokens
                    FROM agent_executions WHERE scenario_id = ?
                    """,
                    (scenario_id,),
                )
            ).fetchone()

        return {
            "open_incidents": int(open_inc),
            "resolved_incidents": int(resolved_inc),
            "pending_approvals": int(pending_app),
            "delivered_dispatches": int(delivered_disp),
            "rerouted_dispatches": int(rerouted_disp),
            "closed_roads": int(closed_edges),
            "total_agent_runs": int(exec_stats["runs"]),
            "avg_agent_duration_ms": round(float(exec_stats["avg_ms"]), 3),
            "tokens_used": int(exec_stats["tokens"]),
        }

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        kpis = await self.compute_kpis(message.scenario_id)
        await self.write_audit(
            scenario_id=message.scenario_id,
            trace_id=message.trace_id,
            action="CYCLE_METRICS_COMPUTED",
            entity_type="scenario",
            entity_id=message.scenario_id,
            details=kpis,
        )
        return AgentResult(
            output={"kpis": kpis},
            summary=(
                f"KPIs: open={kpis['open_incidents']}, delivered={kpis['delivered_dispatches']}, "
                f"pending_approvals={kpis['pending_approvals']}, closed_roads={kpis['closed_roads']}"
            ),
        )
