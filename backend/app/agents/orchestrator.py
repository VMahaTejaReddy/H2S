"""00. SwarmOrchestratorAgent — central coordinator for all 18 specialist agents."""

from __future__ import annotations

from typing import Any

from app.core.base_agent import AgentResult, BaseAgent
from app.core.contracts import AgentMessage, ExecutionMode, MessageType
from app.core.dispatcher import EventDispatcher
from app.db.database import DatabaseManager


class SwarmOrchestratorAgent(BaseAgent):
    """Coordinates Tier 1-4 agent execution order, priority preemption, and HITL flow."""

    agent_id = "00.SwarmOrchestratorAgent"
    role = "Central swarm pipeline coordinator"
    uses_gemini = False

    def __init__(self, db: DatabaseManager, dispatcher: EventDispatcher) -> None:
        super().__init__(db, dispatcher)
        self.agents: dict[str, BaseAgent] = {}

    def register(self, agent: BaseAgent) -> None:
        """Register a specialist agent in the orchestrator's dispatch registry."""
        self.agents[agent.agent_id] = agent

    def registered_ids(self) -> list[str]:
        """Return sorted list of all registered component IDs (00 + specialists)."""
        return sorted([self.agent_id, *self.agents.keys()])

    async def _invoke(
        self,
        agent_id: str,
        *,
        scenario_id: str,
        trace_id: str,
        message_type: MessageType = MessageType.COMMAND,
        priority: int = 1,
        payload: dict[str, Any] | None = None,
    ) -> AgentResult | None:
        agent = self.agents.get(agent_id)
        if agent is None:
            return None
        msg = AgentMessage(
            scenario_id=scenario_id,
            trace_id=trace_id,
            sender=self.agent_id,
            recipient=agent_id,
            message_type=message_type,
            priority=priority,
            payload=payload or {},
        )
        await self.dispatcher.publish(msg)
        return await agent.execute(msg)

    async def run_logic(self, message: AgentMessage) -> AgentResult:
        """Execute one coordinated swarm cycle for a tick, SOS intake, or chaos event."""
        scenario_id = message.scenario_id
        trace_id = message.trace_id
        trigger = str(message.payload.get("trigger", "TICK"))
        stages_executed: list[str] = []

        # Tier 1: Sensing, Hydrology, Road Closures, Triage & Evacuation
        if trigger == "SOS_INTAKE":
            sos_res = await self._invoke(
                "01.SosIntakeAgent",
                scenario_id=scenario_id,
                trace_id=trace_id,
                priority=0,
                payload=message.payload,
            )
            if sos_res:
                stages_executed.append("01.SosIntakeAgent")

        if trigger in {"TICK", "CHAOS_SURGE"}:
            hydro_res = await self._invoke(
                "02.FloodHydrologyAgent",
                scenario_id=scenario_id,
                trace_id=trace_id,
                payload=message.payload,
            )
            if hydro_res:
                stages_executed.append("02.FloodHydrologyAgent")

        road_res = await self._invoke(
            "03.RoadClosureDetectionAgent",
            scenario_id=scenario_id,
            trace_id=trace_id,
            payload=message.payload,
        )
        if road_res:
            stages_executed.append("03.RoadClosureDetectionAgent")

        evac_res = await self._invoke(
            "05.EvacuationZoneAgent",
            scenario_id=scenario_id,
            trace_id=trace_id,
            payload=message.payload,
        )
        if evac_res:
            stages_executed.append("05.EvacuationZoneAgent")

        triage_res = await self._invoke(
            "04.TriageSeverityAgent",
            scenario_id=scenario_id,
            trace_id=trace_id,
            priority=0,
            payload=message.payload,
        )
        if triage_res:
            stages_executed.append("04.TriageSeverityAgent")

        # Tier 2: Demand Forecast, Inventory Audit, Supplier Discovery & Replenishment
        forecast_res = await self._invoke(
            "07.DemandForecastAgent",
            scenario_id=scenario_id,
            trace_id=trace_id,
            payload={"triaged_incidents": (triage_res.output if triage_res else {}).get("incidents", [])},
        )
        if forecast_res:
            stages_executed.append("07.DemandForecastAgent")

        inv_res = await self._invoke(
            "06.InventoryLedgerAgent",
            scenario_id=scenario_id,
            trace_id=trace_id,
            payload={"action": "AUDIT"},
        )
        if inv_res:
            stages_executed.append("06.InventoryLedgerAgent")

        shortages = (inv_res.output if inv_res else {}).get("shortages", [])
        if shortages:
            sup_res = await self._invoke(
                "08.SupplierDiscoveryAgent",
                scenario_id=scenario_id,
                trace_id=trace_id,
                payload={"shortages": shortages},
            )
            if sup_res:
                stages_executed.append("08.SupplierDiscoveryAgent")
                rep_res = await self._invoke(
                    "09.ProcurementReplenishmentAgent",
                    scenario_id=scenario_id,
                    trace_id=trace_id,
                    payload={"ranked_suppliers": sup_res.output.get("ranked_suppliers", [])},
                )
                if rep_res:
                    stages_executed.append("09.ProcurementReplenishmentAgent")

        # Tier 3 & Tier 4 (active as Milestone 3 agents register):
        # ResourceAllocation (11) -> FleetAssignment (12) -> DynamicRoute (13)
        # -> ColdChainCompliance (10) -> DispatchExecution (14) -> HumanApprovalGate (15)
        # -> ResponderComms (17), plus TelemetryWatchdog (16) and AuditAnalytics (18).
        if "11.ResourceAllocationAgent" in self.agents:
            alloc_res = await self._invoke(
                "11.ResourceAllocationAgent",
                scenario_id=scenario_id,
                trace_id=trace_id,
                payload={"forecasts": (forecast_res.output if forecast_res else {}).get("forecasts", [])},
            )
            stages_executed.append("11.ResourceAllocationAgent")
            plans = (alloc_res.output if alloc_res else {}).get("plans", [])
            staged_alloc_ids: set[str] = set()
            if plans and "12.FleetAssignmentAgent" in self.agents:
                fleet_res = await self._invoke(
                    "12.FleetAssignmentAgent",
                    scenario_id=scenario_id,
                    trace_id=trace_id,
                    payload={"plans": plans},
                )
                stages_executed.append("12.FleetAssignmentAgent")
                matched = (fleet_res.output if fleet_res else {}).get("assignments", [])
                if matched and "13.DynamicRouteAgent" in self.agents:
                    route_res = await self._invoke(
                        "13.DynamicRouteAgent",
                        scenario_id=scenario_id,
                        trace_id=trace_id,
                        payload={"assignments": matched},
                    )
                    stages_executed.append("13.DynamicRouteAgent")
                    routed = (route_res.output if route_res else {}).get("routed_operations", [])
                    if routed and "10.ColdChainComplianceAgent" in self.agents:
                        cc_res = await self._invoke(
                            "10.ColdChainComplianceAgent",
                            scenario_id=scenario_id,
                            trace_id=trace_id,
                            payload={"operations": routed},
                        )
                        stages_executed.append("10.ColdChainComplianceAgent")
                        checked_ops = cc_res.output.get("operations", routed) if cc_res else routed
                    else:
                        checked_ops = routed

                    if checked_ops and "14.DispatchExecutionAgent" in self.agents:
                        disp_res = await self._invoke(
                            "14.DispatchExecutionAgent",
                            scenario_id=scenario_id,
                            trace_id=trace_id,
                            payload={"action": "STAGE", "operations": checked_ops},
                        )
                        stages_executed.append("14.DispatchExecutionAgent")
                        staged = (disp_res.output if disp_res else {}).get("staged_dispatches", [])
                        staged_alloc_ids = {str(op["allocation_id"]) for op in staged}
                        if staged and "15.HumanApprovalGateAgent" in self.agents:
                            gate_res = await self._invoke(
                                "15.HumanApprovalGateAgent",
                                scenario_id=scenario_id,
                                trace_id=trace_id,
                                payload={"dispatches": staged},
                            )
                            stages_executed.append("15.HumanApprovalGateAgent")
                            approvals = (gate_res.output if gate_res else {}).get("approvals", [])
                            if approvals and "17.ResponderCommsAgent" in self.agents:
                                await self._invoke(
                                    "17.ResponderCommsAgent",
                                    scenario_id=scenario_id,
                                    trace_id=trace_id,
                                    payload={"approvals": approvals},
                                )
                                stages_executed.append("17.ResponderCommsAgent")

            # Roll back any orphaned reservations when no vehicle or flood-safe route was available
            for plan in plans:
                alloc_id = str(plan["allocation_id"])
                if alloc_id in staged_alloc_ids:
                    continue
                await self._invoke(
                    "06.InventoryLedgerAgent",
                    scenario_id=scenario_id,
                    trace_id=trace_id,
                    payload={"action": "RELEASE", "allocation_id": alloc_id},
                )
                async with self.db.transaction() as conn:
                    await conn.execute(
                        "UPDATE incidents SET status = 'TRIAGED' WHERE id = ? AND status = 'ALLOCATED'",
                        (plan["incident_id"],),
                    )
                await self.write_audit(
                    scenario_id=scenario_id,
                    trace_id=trace_id,
                    action="ALLOCATION_ROLLED_BACK",
                    entity_type="allocation",
                    entity_id=alloc_id,
                    details={
                        "incident_id": plan["incident_id"],
                        "reason": "No feasible vehicle or flood-safe route available",
                    },
                )

        if trigger == "TICK" and "14.DispatchExecutionAgent" in self.agents:
            prog_res = await self._invoke(
                "14.DispatchExecutionAgent",
                scenario_id=scenario_id,
                trace_id=trace_id,
                payload={"action": "STEP_ACTIVE"},
            )
            stages_executed.append("14.DispatchExecutionAgent:STEP")
            if "16.TelemetryWatchdogAgent" in self.agents:
                await self._invoke(
                    "16.TelemetryWatchdogAgent",
                    scenario_id=scenario_id,
                    trace_id=trace_id,
                    payload={"active_dispatches": (prog_res.output if prog_res else {}).get("active", [])},
                )
                stages_executed.append("16.TelemetryWatchdogAgent")

        if "18.AuditAnalyticsAgent" in self.agents:
            await self._invoke(
                "18.AuditAnalyticsAgent",
                scenario_id=scenario_id,
                trace_id=trace_id,
                payload={"stages_executed": stages_executed, "trigger": trigger},
            )
            stages_executed.append("18.AuditAnalyticsAgent")

        return AgentResult(
            output={"trigger": trigger, "stages_executed": stages_executed},
            summary=f"Orchestrated {len(stages_executed)} stage(s) for {trigger}",
            execution_mode=ExecutionMode.DETERMINISTIC,
        )
