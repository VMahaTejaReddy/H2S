"""Shared agent registry builder registering all 19 components (00 + 01..18)."""

from __future__ import annotations

from app.agents.governance import (
    AuditAnalyticsAgent,
    HumanApprovalGateAgent,
    ResponderCommsAgent,
    TelemetryWatchdogAgent,
)
from app.agents.intake import (
    EvacuationZoneAgent,
    FloodHydrologyAgent,
    RoadClosureDetectionAgent,
    SosIntakeAgent,
    TriageSeverityAgent,
)
from app.agents.logistics import (
    DispatchExecutionAgent,
    DynamicRouteAgent,
    FleetAssignmentAgent,
    ResourceAllocationAgent,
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
from app.core.dispatcher import EventDispatcher
from app.core.gemini_gateway import GeminiGateway
from app.db.database import DatabaseManager


def build_swarm_orchestrator(
    db: DatabaseManager,
    settings: Settings,
) -> SwarmOrchestratorAgent:
    """Instantiate SwarmOrchestratorAgent (00) and all 18 specialist agents (01-18)."""
    dispatcher = EventDispatcher(db)
    gemini = GeminiGateway(settings)
    orchestrator = SwarmOrchestratorAgent(db, dispatcher)

    inventory_agent = InventoryLedgerAgent(db, dispatcher)
    route_agent = DynamicRouteAgent(db, dispatcher)

    for agent in (
        SosIntakeAgent(db, dispatcher, gemini),
        FloodHydrologyAgent(db, dispatcher),
        RoadClosureDetectionAgent(db, dispatcher),
        TriageSeverityAgent(db, dispatcher),
        EvacuationZoneAgent(db, dispatcher),
        inventory_agent,
        DemandForecastAgent(db, dispatcher),
        SupplierDiscoveryAgent(db, dispatcher),
        ProcurementReplenishmentAgent(db, dispatcher),
        ColdChainComplianceAgent(db, dispatcher),
        ResourceAllocationAgent(db, dispatcher, inventory_agent),
        FleetAssignmentAgent(db, dispatcher),
        route_agent,
        DispatchExecutionAgent(db, dispatcher, route_agent),
        HumanApprovalGateAgent(db, dispatcher),
        TelemetryWatchdogAgent(db, dispatcher),
        ResponderCommsAgent(db, dispatcher, gemini),
        AuditAnalyticsAgent(db, dispatcher),
    ):
        orchestrator.register(agent)
    return orchestrator
