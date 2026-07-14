from pathlib import Path
import logging

import asyncpg

from app.config import get_settings

_MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
logger = logging.getLogger(__name__)


def _migration_sql(name: str) -> str:
    path = _MIGRATIONS_DIR / name
    return path.read_text()


def _sessions_sql() -> str:
    return """
CREATE TABLE IF NOT EXISTS sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL DEFAULT 'New Chat',
    starred BOOLEAN NOT NULL DEFAULT false,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);
"""


async def create_tables() -> None:
    settings = get_settings()
    conn = await asyncpg.connect(settings.database_url)
    try:
        await conn.execute(_sessions_sql())
        # Existing DBs created before tenant_id: ensure column exists even
        # when tenant_mode is off (avoids startup falling back to MemorySaver).
        await conn.execute(
            "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS tenant_id "
            "TEXT NOT NULL DEFAULT 'default'"
        )
        if settings.tenant_mode:
            try:
                await conn.execute(_migration_sql("002_tenant.sql"))
            except Exception as exc:
                logger.warning(
                    "tenant migration 002 partial/skipped (%s); "
                    "sessions.tenant_id already ensured",
                    exc,
                )
        await conn.execute(_migration_sql("003_audit.sql"))
        await conn.execute(_migration_sql("004_ragflow_bindings.sql"))
        await conn.execute(_migration_sql("005_users.sql"))
    finally:
        await conn.close()
