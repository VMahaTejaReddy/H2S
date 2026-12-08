"""Async SQLite WAL database manager with transaction & idempotency safety."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from app.db.schema import SCHEMA_SQL


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted as ISO-8601."""
    return datetime.now(timezone.utc).isoformat()


class DatabaseManager:
    """Manages SQLite connections with WAL mode and transactional safety."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    async def initialize(self) -> None:
        """Ensure parent directory exists, enable WAL mode, and apply idempotent DDL."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        async with self.connect() as conn:
            await conn.execute("PRAGMA journal_mode = WAL;")
            await conn.executescript(SCHEMA_SQL)
            # Idempotent lightweight column migration for pre-existing local DBs
            cols = {
                row["name"]
                for row in await (await conn.execute("PRAGMA table_info(dispatches);")).fetchall()
            }
            if "reroute_count" not in cols:
                await conn.execute(
                    "ALTER TABLE dispatches ADD COLUMN reroute_count INTEGER NOT NULL DEFAULT 0;"
                )
            await conn.commit()

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[aiosqlite.Connection]:
        """Open a configured SQLite connection with foreign keys and Row factory."""
        conn = await aiosqlite.connect(str(self.db_path), isolation_level=None)
        conn.row_factory = aiosqlite.Row
        try:
            await conn.execute("PRAGMA foreign_keys = ON;")
            await conn.execute("PRAGMA busy_timeout = 5000;")
            yield conn
        finally:
            await conn.close()

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        """Execute a write block inside an immediate ACID transaction."""
        async with self.connect() as conn:
            await conn.execute("BEGIN IMMEDIATE;")
            try:
                yield conn
                await conn.execute("COMMIT;")
            except Exception:
                await conn.execute("ROLLBACK;")
                raise

    async def execute_idempotent(
        self,
        idempotency_key: str,
        operation_type: str,
        fn: Callable[[aiosqlite.Connection], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        """Run a transactional operation once per idempotency_key and return stored result."""
        async with self.transaction() as conn:
            cursor = await conn.execute(
                "SELECT operation_type, response_json FROM idempotency_records WHERE idempotency_key = ?",
                (idempotency_key,),
            )
            existing = await cursor.fetchone()
            if existing is not None:
                if existing["operation_type"] != operation_type:
                    raise ValueError(
                        f"Idempotency key already used for {existing['operation_type']}, not {operation_type}"
                    )
                return json.loads(existing["response_json"])

            result = await fn(conn)
            await conn.execute(
                """
                INSERT INTO idempotency_records (idempotency_key, operation_type, response_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (idempotency_key, operation_type, json.dumps(result), utc_now_iso()),
            )
            return result
