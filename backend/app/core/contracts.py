"""Canonical Pydantic v2 contracts for inter-agent communication."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    """Return timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class MessageType(str, Enum):
    """Structured message types exchanged via EventDispatcher."""

    COMMAND = "COMMAND"
    EVENT = "EVENT"
    QUERY = "QUERY"
    RESPONSE = "RESPONSE"
    APPROVAL_REQUEST = "APPROVAL_REQUEST"
    APPROVAL_DECISION = "APPROVAL_DECISION"
    ERROR = "ERROR"


class ExecutionMode(str, Enum):
    """How an agent execution actually ran."""

    DETERMINISTIC = "DETERMINISTIC"
    GEMINI = "GEMINI"
    GEMINI_FALLBACK = "GEMINI_FALLBACK"


class AgentMessage(BaseModel):
    """Canonical structured message envelope passed between components."""

    message_id: str = Field(default_factory=lambda: str(uuid4()))
    trace_id: str = Field(default_factory=lambda: str(uuid4()))
    correlation_id: str | None = None
    scenario_id: str
    sender: str
    recipient: str
    message_type: MessageType = MessageType.EVENT
    priority: int = Field(default=2, ge=0, le=3)
    timestamp: datetime = Field(default_factory=utc_now)
    idempotency_key: str = Field(default_factory=lambda: str(uuid4()))
    payload: dict[str, Any] = Field(default_factory=dict)


class AgentExecutionRecord(BaseModel):
    """Persistent execution telemetry produced by BaseAgent."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    scenario_id: str
    trace_id: str
    agent_id: str
    message_type: str
    execution_mode: ExecutionMode
    status: str
    duration_ms: float
    tokens_used: int = 0
    input_summary: str
    output_summary: str
    error_msg: str | None = None
    created_at: str
