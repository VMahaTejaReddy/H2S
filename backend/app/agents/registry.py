"""Shared agent registry builder for currently implemented swarm components."""

from __future__ import annotations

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
from app.core.dispatcher import EventDispatcher
from app.core.gemini_gateway import GeminiGateway
from app.db.database import DatabaseManager


def build_swarm_orchestrator(
    db: DatabaseManager,
    settings: Settings,
) -> SwarmOrchestratorAgent:
    """Instantiate SwarmOrchestratorAgent and register implemented specialist agents."""
    dispatcher = EventDispatcher(db)
    gemini = GeminiGateway(settings)
    orchestrator = SwarmOrchestratorAgent(db, dispatcher)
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
        orchestrator.register(agent)
    return orchestrator
