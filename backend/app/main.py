"""FastAPI REST API for the Flood Emergency & Supply Chain Logistics Swarm."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from app.agents.governance import (
    AuditAnalyticsAgent,
    ConflictStateError,
    HumanApprovalGateAgent,
)
from app.agents.orchestrator import SwarmOrchestratorAgent
from app.agents.registry import build_swarm_orchestrator
from app.config import ROOT_DIR, Settings, get_settings
from app.core.contracts import AgentMessage, MessageType
from app.db.database import DatabaseManager
from app.db.seed import DEFAULT_SCENARIO_ID, seed_default_scenario

logger = logging.getLogger("flood_swarm.api")
_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


class ResetScenarioRequest(BaseModel):
    """Request payload for resetting the flood scenario."""

    llm_mode: Literal["off", "gemini"] = "off"


class TickRequest(BaseModel):
    """Advance simulation by 1-10 discrete flood ticks."""

    steps: int = Field(default=1, ge=1, le=10)


class ChaosInjectRequest(BaseModel):
    """Inject deterministic disaster disruption for live testing."""

    event_type: Literal["FLASH_FLOOD_SURGE", "CLOSE_ROAD", "DEPOT_STOCKOUT"]
    target_id: str | None = Field(default=None, max_length=64)
    surge_delta_m: float = Field(default=0.65, ge=0.1, le=2.5)


class SosIngestRequest(BaseModel):
    """Ingest raw citizen SOS text or structured node emergency."""

    scenario_id: str = Field(default=DEFAULT_SCENARIO_ID, min_length=1, max_length=64)
    raw_text: str = Field(min_length=3, max_length=1000)
    node_id: str | None = Field(default=None, max_length=64)
    source_type: Literal["SOS_TEXT", "OPERATOR", "SENSOR", "CAP_XML"] = "SOS_TEXT"

    @field_validator("raw_text")
    @classmethod
    def _strip_raw_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("raw_text must contain at least 3 non-whitespace characters")
        return cleaned


class ApprovalDecisionRequest(BaseModel):
    """Operator HITL approval/rejection decision."""

    decision: Literal["APPROVED", "REJECTED"]
    operator_name: str = Field(default="Commander", min_length=1, max_length=80)
    note: str = Field(default="", max_length=300)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("operator_name")
    @classmethod
    def _strip_operator(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("operator_name cannot be blank")
        return cleaned


def _validate_identifier(value: str, label: str) -> str:
    if not _ID_PATTERN.match(value):
        raise HTTPException(status_code=400, detail=f"Invalid {label} format")
    return value


async def _ensure_scenario_exists(db: DatabaseManager, scenario_id: str) -> None:
    _validate_identifier(scenario_id, "scenario_id")
    async with db.connect() as conn:
        row = await (
            await conn.execute("SELECT id FROM scenarios WHERE id = ?", (scenario_id,))
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Scenario not found")


async def _build_agent_stats(
    db: DatabaseManager,
    orchestrator: SwarmOrchestratorAgent,
    scenario_id: str,
) -> list[dict[str, Any]]:
    async with db.connect() as conn:
        rows = await (
            await conn.execute(
                """
                SELECT agent_id,
                       COUNT(*) AS run_count,
                       SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) AS success_count,
                       SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) AS error_count,
                       COALESCE(AVG(duration_ms), 0.0) AS avg_duration_ms,
                       COALESCE(MAX(created_at), '') AS last_run_at
                FROM agent_executions
                WHERE scenario_id = ?
                GROUP BY agent_id
                """,
                (scenario_id,),
            )
        ).fetchall()
    stats_map = {r["agent_id"]: dict(r) for r in rows}

    all_components = [orchestrator, *orchestrator.agents.values()]
    all_components.sort(key=lambda a: a.agent_id)
    out: list[dict[str, Any]] = []
    for comp in all_components:
        s = stats_map.get(comp.agent_id, {})
        out.append(
            {
                "agent_id": comp.agent_id,
                "role": comp.role,
                "uses_gemini": comp.uses_gemini,
                "run_count": int(s.get("run_count", 0)),
                "success_count": int(s.get("success_count", 0)),
                "error_count": int(s.get("error_count", 0)),
                "avg_duration_ms": round(float(s.get("avg_duration_ms", 0.0)), 3),
                "last_run_at": s.get("last_run_at") or None,
            }
        )
    return out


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
        version="0.3.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Idempotency-Key"],
    )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.url.path.startswith(cfg.api_prefix):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    @app.get(f"{cfg.api_prefix}/health")
    async def health(request: Request) -> dict[str, Any]:
        """Verify SQLite WAL readiness, Gemini state, and all 19 registered components."""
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

    @app.get(f"{cfg.api_prefix}/agents")
    async def list_agents(
        request: Request,
        scenario_id: str = DEFAULT_SCENARIO_ID,
    ) -> list[dict[str, Any]]:
        """List all 19 registered components with genuine execution statistics."""
        database: DatabaseManager = request.app.state.db
        orchestrator: SwarmOrchestratorAgent = request.app.state.orchestrator
        await _ensure_scenario_exists(database, scenario_id)
        return await _build_agent_stats(database, orchestrator, scenario_id)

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

    @app.post(f"{cfg.api_prefix}/scenarios/{{scenario_id}}/tick")
    async def advance_tick(
        scenario_id: str,
        payload: TickRequest,
        request: Request,
    ) -> dict[str, Any]:
        """Advance discrete flood simulation by N ticks through Orchestrator 00."""
        database: DatabaseManager = request.app.state.db
        orchestrator: SwarmOrchestratorAgent = request.app.state.orchestrator
        await _ensure_scenario_exists(database, scenario_id)

        trace_ids: list[str] = []
        last_output: dict[str, Any] = {}
        for _ in range(payload.steps):
            trace_id = f"trace-tick-{uuid4().hex[:8]}"
            res = await orchestrator.execute(
                AgentMessage(
                    scenario_id=scenario_id,
                    trace_id=trace_id,
                    sender="API",
                    recipient=orchestrator.agent_id,
                    message_type=MessageType.COMMAND,
                    payload={"trigger": "TICK", "advance_tick": True},
                )
            )
            trace_ids.append(trace_id)
            last_output = res.output

        return {
            "scenario_id": scenario_id,
            "steps_executed": payload.steps,
            "trace_ids": trace_ids,
            "last_cycle": last_output,
        }

    @app.post(f"{cfg.api_prefix}/scenarios/{{scenario_id}}/inject-chaos")
    async def inject_chaos(
        scenario_id: str,
        payload: ChaosInjectRequest,
        request: Request,
    ) -> dict[str, Any]:
        """Inject flood surge, road closure, or depot stockout and trigger swarm response."""
        database: DatabaseManager = request.app.state.db
        orchestrator: SwarmOrchestratorAgent = request.app.state.orchestrator
        await _ensure_scenario_exists(database, scenario_id)
        trace_id = f"trace-chaos-{uuid4().hex[:8]}"

        orch_payload: dict[str, Any] = {"trigger": "CHAOS_SURGE", "advance_tick": False}
        if payload.event_type == "FLASH_FLOOD_SURGE":
            target_node = payload.target_id or "SHELTER-SAIDAPET"
            async with database.connect() as conn:
                node_row = await (
                    await conn.execute(
                        "SELECT id FROM map_nodes WHERE id = ? AND scenario_id = ?",
                        (target_node, scenario_id),
                    )
                ).fetchone()
            if node_row is None:
                raise HTTPException(status_code=404, detail=f"Target node '{target_node}' not found")
            orch_payload["surge_node_id"] = target_node
            orch_payload["surge_delta_m"] = payload.surge_delta_m
        elif payload.event_type == "CLOSE_ROAD":
            edge_prefix = payload.target_id or "E10"
            async with database.connect() as conn:
                edge_row = await (
                    await conn.execute(
                        "SELECT id FROM map_edges WHERE id LIKE ? AND scenario_id = ? LIMIT 1",
                        (f"{edge_prefix}%", scenario_id),
                    )
                ).fetchone()
            if edge_row is None:
                raise HTTPException(status_code=404, detail=f"Target road corridor '{edge_prefix}' not found")
            orch_payload["close_edge_prefix"] = edge_prefix
        elif payload.event_type == "DEPOT_STOCKOUT":
            target_inv = payload.target_id or "INV-G-TRAUMA"
            async with database.transaction() as conn:
                cur = await conn.execute(
                    "UPDATE inventory_items SET qty_available = 2 WHERE id = ? AND scenario_id = ?",
                    (target_inv, scenario_id),
                )
                if cur.rowcount == 0:
                    raise HTTPException(status_code=404, detail=f"Inventory item '{target_inv}' not found")

        res = await orchestrator.execute(
            AgentMessage(
                scenario_id=scenario_id,
                trace_id=trace_id,
                sender="API",
                recipient=orchestrator.agent_id,
                message_type=MessageType.COMMAND,
                priority=0,
                payload=orch_payload,
            )
        )
        return {
            "scenario_id": scenario_id,
            "event_type": payload.event_type,
            "trace_id": trace_id,
            "result": res.output,
        }

    @app.post(f"{cfg.api_prefix}/incidents/ingest")
    async def ingest_sos(
        payload: SosIngestRequest,
        request: Request,
    ) -> dict[str, Any]:
        """Ingest raw SOS text and execute full swarm pipeline up to HITL approval."""
        database: DatabaseManager = request.app.state.db
        orchestrator: SwarmOrchestratorAgent = request.app.state.orchestrator
        await _ensure_scenario_exists(database, payload.scenario_id)
        if payload.node_id:
            async with database.connect() as conn:
                node_row = await (
                    await conn.execute(
                        "SELECT id FROM map_nodes WHERE id = ? AND scenario_id = ?",
                        (payload.node_id, payload.scenario_id),
                    )
                ).fetchone()
            if node_row is None:
                raise HTTPException(status_code=404, detail=f"Node '{payload.node_id}' not found in scenario")

        trace_id = f"trace-sos-{uuid4().hex[:8]}"
        res = await orchestrator.execute(
            AgentMessage(
                scenario_id=payload.scenario_id,
                trace_id=trace_id,
                sender="API",
                recipient=orchestrator.agent_id,
                message_type=MessageType.COMMAND,
                priority=0,
                payload={
                    "trigger": "SOS_INTAKE",
                    "raw_text": payload.raw_text,
                    "node_id": payload.node_id,
                    "source_type": payload.source_type,
                },
            )
        )
        return {
            "scenario_id": payload.scenario_id,
            "trace_id": trace_id,
            "stages_executed": res.output.get("stages_executed", []),
        }

    @app.post(f"{cfg.api_prefix}/approvals/{{approval_id}}/decide")
    async def decide_approval(
        approval_id: str,
        payload: ApprovalDecisionRequest,
        request: Request,
    ) -> dict[str, Any]:
        """Approve or reject a pending relief dispatch idempotently."""
        _validate_identifier(approval_id, "approval_id")
        orchestrator: SwarmOrchestratorAgent = request.app.state.orchestrator
        gate: HumanApprovalGateAgent = orchestrator.agents["15.HumanApprovalGateAgent"]  # type: ignore[assignment]
        trace_id = f"trace-hitl-{uuid4().hex[:8]}"
        idem_key = payload.idempotency_key or f"hitl:{approval_id}:{payload.decision}"
        try:
            result = await gate.decide_approval(
                approval_id=approval_id,
                decision=payload.decision,
                operator_name=payload.operator_name,
                note=payload.note,
                idempotency_key=idem_key,
                trace_id=trace_id,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ConflictStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return result

    @app.get(f"{cfg.api_prefix}/scenarios/{{scenario_id}}/executions")
    async def list_executions(
        scenario_id: str,
        request: Request,
        agent_id: str | None = Query(default=None, max_length=80),
        trace_id: str | None = Query(default=None, max_length=80),
        limit: int = Query(default=100, ge=1, le=500),
    ) -> list[dict[str, Any]]:
        """Query persisted agent execution logs with optional filters."""
        database: DatabaseManager = request.app.state.db
        await _ensure_scenario_exists(database, scenario_id)

        clauses = ["scenario_id = ?"]
        params: list[Any] = [scenario_id]
        if agent_id:
            clauses.append("agent_id = ?")
            params.append(agent_id)
        if trace_id:
            clauses.append("trace_id = ?")
            params.append(trace_id)
        params.append(limit)

        query = f"""
            SELECT * FROM agent_executions
            WHERE {' AND '.join(clauses)}
            ORDER BY created_at DESC, rowid DESC
            LIMIT ?
        """
        async with database.connect() as conn:
            rows = await (await conn.execute(query, tuple(params))).fetchall()
        return [dict(r) for r in rows]

    @app.get(f"{cfg.api_prefix}/scenarios/{{scenario_id}}/audit")
    async def list_audit_logs(
        scenario_id: str,
        request: Request,
        limit: int = Query(default=100, ge=1, le=500),
    ) -> list[dict[str, Any]]:
        """Query immutable audit logs."""
        database: DatabaseManager = request.app.state.db
        await _ensure_scenario_exists(database, scenario_id)
        async with database.connect() as conn:
            rows = await (
                await conn.execute(
                    """
                    SELECT * FROM audit_logs
                    WHERE scenario_id = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                    """,
                    (scenario_id, limit),
                )
            ).fetchall()
        return [dict(r) for r in rows]

    @app.get(f"{cfg.api_prefix}/scenarios/{{scenario_id}}/snapshot")
    async def get_snapshot(scenario_id: str, request: Request) -> dict[str, Any]:
        """Return consolidated REST polling snapshot for the flood command dashboard."""
        _validate_identifier(scenario_id, "scenario_id")
        database: DatabaseManager = request.app.state.db
        orchestrator: SwarmOrchestratorAgent = request.app.state.orchestrator
        audit_agent: AuditAnalyticsAgent = orchestrator.agents["18.AuditAnalyticsAgent"]  # type: ignore[assignment]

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

            snapshot = {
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
                    "SELECT * FROM dispatches WHERE scenario_id = ? ORDER BY created_at DESC"
                ),
                "approvals": await fetch_all(
                    "SELECT * FROM approvals WHERE scenario_id = ? ORDER BY CASE WHEN status='PENDING' THEN 0 ELSE 1 END, created_at DESC"
                ),
                "agent_executions": await fetch_all(
                    "SELECT * FROM agent_executions WHERE scenario_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 100"
                ),
                "audit_logs": await fetch_all(
                    "SELECT * FROM audit_logs WHERE scenario_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 50"
                ),
            }

        snapshot["kpis"] = await audit_agent.compute_kpis(scenario_id)
        snapshot["agents"] = await _build_agent_stats(database, orchestrator, scenario_id)
        return snapshot

    dist_dir = ROOT_DIR / "frontend" / "dist"
    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount(
                "/assets",
                StaticFiles(directory=str(assets_dir)),
                name="frontend_assets",
            )

        index_html = dist_dir / "index.html"
        resolved_dist = dist_dir.resolve()

        @app.get("/", include_in_schema=False)
        async def serve_spa_root() -> FileResponse:
            """Serve built frontend SPA index page."""
            return FileResponse(index_html)

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa_fallback(full_path: str) -> FileResponse:
            """Serve static files from frontend/dist or SPA fallback for non-API routes."""
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (dist_dir / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and resolved_dist in candidate.parents
            ):
                return FileResponse(candidate)
            return FileResponse(index_html)

    return app


app = create_app()
