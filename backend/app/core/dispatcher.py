"""Lightweight in-process EventDispatcher with structured logging and WS/hook extensibility."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from app.core.contracts import AgentExecutionRecord, AgentMessage
from app.db.database import DatabaseManager

logger = logging.getLogger("flood_swarm.dispatcher")

EventHook = Callable[[AgentMessage], Awaitable[None]]


class EventDispatcher:
    """In-process pub/sub event dispatcher with persistent execution logs."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self._subscribers: dict[str, list[Callable[[AgentMessage], Awaitable[Any]]]] = {}
        self._hooks: list[EventHook] = []
        self._recent_messages: list[AgentMessage] = []

    def subscribe(
        self, topic_or_agent: str, handler: Callable[[AgentMessage], Awaitable[Any]]
    ) -> None:
        """Register an async handler for a recipient agent ID or topic."""
        self._subscribers.setdefault(topic_or_agent, []).append(handler)

    def add_hook(self, hook: EventHook) -> None:
        """Register an external observer (extensible for future WebSocket push)."""
        self._hooks.append(hook)

    async def publish(self, message: AgentMessage) -> list[Any]:
        """Dispatch a structured AgentMessage to matching subscribers and hooks."""
        self._recent_messages.append(message)
        if len(self._recent_messages) > 200:
            self._recent_messages = self._recent_messages[-200:]

        logger.info(
            "msg trace=%s sender=%s recipient=%s type=%s prio=%d",
            message.trace_id,
            message.sender,
            message.recipient,
            message.message_type.value,
            message.priority,
        )

        for hook in self._hooks:
            await hook(message)

        results: list[Any] = []
        for handler in self._subscribers.get(message.recipient, []):
            results.append(await handler(message))
        return results

    async def record_execution(self, record: AgentExecutionRecord) -> None:
        """Persist genuine agent execution metrics to SQLite."""
        async with self.db.transaction() as conn:
            await conn.execute(
                """
                INSERT INTO agent_executions (
                    id, scenario_id, trace_id, agent_id, message_type,
                    execution_mode, status, duration_ms, tokens_used,
                    input_summary, output_summary, error_msg, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.scenario_id,
                    record.trace_id,
                    record.agent_id,
                    record.message_type,
                    record.execution_mode.value,
                    record.status,
                    round(record.duration_ms, 3),
                    record.tokens_used,
                    record.input_summary[:240],
                    record.output_summary[:240],
                    record.error_msg[:240] if record.error_msg else None,
                    record.created_at,
                ),
            )

    def recent_messages(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent structured messages held in memory."""
        return [m.model_dump(mode="json") for m in self._recent_messages[-limit:]]
