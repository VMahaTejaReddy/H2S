"""BaseAgent lifecycle wrapper ensuring real execution measurement and persistence."""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from app.core.contracts import AgentExecutionRecord, AgentMessage, ExecutionMode
from app.core.dispatcher import EventDispatcher
from app.db.database import DatabaseManager, utc_now_iso

logger = logging.getLogger("flood_swarm.agent")


@dataclass
class AgentResult:
    """Typed output produced by an agent's executable logic."""

    output: dict[str, Any]
    summary: str
    execution_mode: ExecutionMode = ExecutionMode.DETERMINISTIC
    tokens_used: int = 0


class BaseAgent(ABC):
    """Abstract base class for all 19 registered components (00 + 01..18)."""

    agent_id: str
    role: str
    uses_gemini: bool = False

    def __init__(self, db: DatabaseManager, dispatcher: EventDispatcher) -> None:
        self.db = db
        self.dispatcher = dispatcher

    @abstractmethod
    async def run_logic(self, message: AgentMessage) -> AgentResult:
        """Execute actual domain logic for this agent."""

    async def _safe_record_execution(self, record: AgentExecutionRecord) -> None:
        """Persist execution record without masking domain errors on invalid scenario_id."""
        try:
            await self.dispatcher.record_execution(record)
        except sqlite3.IntegrityError as exc:
            logger.warning(
                "Skipped execution log for agent=%s scenario=%s trace=%s due to integrity error: %s",
                self.agent_id,
                record.scenario_id,
                record.trace_id,
                exc,
            )

    async def execute(self, message: AgentMessage) -> AgentResult:
        """Execute run_logic, time actual duration_ms, and persist execution log."""
        start = time.perf_counter()
        input_summary = json.dumps(message.payload, default=str)[:200]
        try:
            result = await self.run_logic(message)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            record = AgentExecutionRecord(
                scenario_id=message.scenario_id,
                trace_id=message.trace_id,
                agent_id=self.agent_id,
                message_type=message.message_type.value,
                execution_mode=result.execution_mode,
                status="SUCCESS",
                duration_ms=elapsed_ms,
                tokens_used=result.tokens_used,
                input_summary=input_summary,
                output_summary=result.summary,
                created_at=utc_now_iso(),
            )
            await self._safe_record_execution(record)
            return result
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            record = AgentExecutionRecord(
                scenario_id=message.scenario_id,
                trace_id=message.trace_id,
                agent_id=self.agent_id,
                message_type=message.message_type.value,
                execution_mode=ExecutionMode.DETERMINISTIC,
                status="FAILED",
                duration_ms=elapsed_ms,
                tokens_used=0,
                input_summary=input_summary,
                output_summary="Execution failed",
                error_msg=str(exc),
                created_at=utc_now_iso(),
            )
            await self._safe_record_execution(record)
            raise

    async def write_audit(
        self,
        *,
        scenario_id: str,
        trace_id: str,
        action: str,
        entity_type: str,
        entity_id: str,
        details: dict[str, Any],
    ) -> None:
        """Persist an immutable audit log record."""
        async with self.db.transaction() as conn:
            await conn.execute(
                """
                INSERT INTO audit_logs (
                    id, scenario_id, trace_id, actor, action,
                    entity_type, entity_id, details_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"AUD-{uuid4().hex[:10]}",
                    scenario_id,
                    trace_id,
                    self.agent_id,
                    action,
                    entity_type,
                    entity_id,
                    json.dumps(details, default=str),
                    utc_now_iso(),
                ),
            )
