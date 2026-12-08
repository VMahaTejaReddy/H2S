"""Minimal FastAPI application for Milestone 1 foundation verification."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.agents.orchestrator import SwarmOrchestratorAgent
from app.agents.registry import build_swarm_orchestrator
from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.db.seed import DEFAULT_SCENARIO_ID, seed_default_scenario


class ResetScenarioRequest(BaseModel):
    """Request payload for resetting the flood scenario."""

    llm_mode: str = "off"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = settings or get_settings()
    db = DatabaseManager(cfg.database_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await db.initialize()
        await seed_default_scenario(db, llm_mode=cfg.llm_mode, force_reset=False)
        app.state.settings = cfg
        app.state.db = db
        app.state.orchestrator = build_swarm_orchestrator(db, cfg)
        yield

    app = FastAPI(
        title=cfg.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get(f"{cfg.api_prefix}/health")
    async def health(request: Request) -> dict[str, Any]:
        """Verify SQLite WAL readiness and runtime configuration."""
        database: DatabaseManager = request.app.state.db
        runtime_cfg: Settings = request.app.state.settings
        orchestrator: SwarmOrchestratorAgent = request.app.state.orchestrator
        registered = orchestrator.registered_ids()
        async with database.connect() as conn:
            cursor = await conn.execute("PRAGMA journal_mode;")
            mode_row = await cursor.fetchone()
            journal_mode = mode_row[0] if mode_row else "unknown"
            cnt_cursor = await conn.execute("SELECT COUNT(*) FROM scenarios;")
            scenario_count = (await cnt_cursor.fetchone())[0]
        return {
            "status": "ok",
            "database_journal_mode": journal_mode,
            "scenario_count": scenario_count,
            "llm_mode": runtime_cfg.llm_mode,
            "gemini_configured": runtime_cfg.gemini_available,
            "registered_components_count": len(registered),
            "registered_components": registered,
            "registered_components_target": 19,
        }

    @app.post(f"{cfg.api_prefix}/scenarios/reset")
    async def reset_scenario(
        payload: ResetScenarioRequest,
        request: Request,
    ) -> dict[str, Any]:
        """Reset the seeded flood scenario cleanly."""
        database: DatabaseManager = request.app.state.db
        runtime_cfg: Settings = request.app.state.settings
        effective_llm = (
            "gemini"
            if (payload.llm_mode == "gemini" and runtime_cfg.gemini_available)
            else "off"
        )
        scenario_id = await seed_default_scenario(
            database, llm_mode=effective_llm, force_reset=True
        )
        return {"scenario_id": scenario_id, "status": "RESET", "llm_mode": effective_llm}

    @app.get(f"{cfg.api_prefix}/scenarios/{{scenario_id}}/snapshot")
    async def get_snapshot(scenario_id: str, request: Request) -> dict[str, Any]:
        """Return consolidated REST polling snapshot for the flood scenario."""
        database: DatabaseManager = request.app.state.db
        async with database.connect() as conn:
            sc_cur = await conn.execute(
                "SELECT * FROM scenarios WHERE id = ?", (scenario_id,)
            )
            scenario = await sc_cur.fetchone()
            if scenario is None:
                raise HTTPException(status_code=404, detail="Scenario not found")

            async def fetch_all(query: str) -> list[dict[str, Any]]:
                cur = await conn.execute(query, (scenario_id,))
                return [dict(row) for row in await cur.fetchall()]

            return {
                "scenario": dict(scenario),
                "nodes": await fetch_all(
                    "SELECT * FROM map_nodes WHERE scenario_id = ? ORDER BY id"
                ),
                "edges": await fetch_all(
                    "SELECT * FROM map_edges WHERE scenario_id = ? ORDER BY id"
                ),
                "incidents": await fetch_all(
                    "SELECT * FROM incidents WHERE scenario_id = ? ORDER BY priority, severity_score DESC"
                ),
                "inventory": await fetch_all(
                    "SELECT * FROM inventory_items WHERE scenario_id = ? ORDER BY depot_node_id, sku"
                ),
                "suppliers": await fetch_all(
                    "SELECT * FROM suppliers WHERE scenario_id = ? ORDER BY id"
                ),
                "vehicles": await fetch_all(
                    "SELECT * FROM vehicles WHERE scenario_id = ? ORDER BY id"
                ),
                "allocations": await fetch_all(
                    "SELECT * FROM allocations WHERE scenario_id = ?"
                ),
                "dispatches": await fetch_all(
                    "SELECT * FROM dispatches WHERE scenario_id = ?"
                ),
                "approvals": await fetch_all(
                    "SELECT * FROM approvals WHERE scenario_id = ?"
                ),
                "agent_executions": await fetch_all(
                    "SELECT * FROM agent_executions WHERE scenario_id = ? ORDER BY created_at DESC LIMIT 100"
                ),
                "audit_logs": await fetch_all(
                    "SELECT * FROM audit_logs WHERE scenario_id = ? ORDER BY created_at DESC LIMIT 50"
                ),
            }

    return app


app = create_app()
