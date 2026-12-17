"""Minimal, add-only schema migration for existing SQLite databases.

`Base.metadata.create_all` creates missing TABLES but never adds COLUMNS to a
table that already exists. This adds the columns introduced after Phase 1
(nullable or with a default) and their indexes. It never drops, renames or
rewrites anything, so existing rows are kept as they are.

Back up backend/var/thodar.db before running a new version against it.
"""
from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

# table -> [(column, SQL definition)]
ADDED_COLUMNS = {
    "patients": [("utc_offset_minutes", "INTEGER NOT NULL DEFAULT 330")],
    "observations": [("device_id", "VARCHAR(36)"), ("ingest_key", "VARCHAR(160)")],
}
ADDED_INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_observations_device_id ON observations (device_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_observations_ingest_key ON observations (ingest_key)",
]


def upgrade(engine: Engine) -> list[str]:
    """Bring an existing database up to the current models. Returns the
    statements that were applied (empty when already current)."""
    if engine.dialect.name != "sqlite":
        return []
    applied: list[str] = []
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, cols in ADDED_COLUMNS.items():
            if not insp.has_table(table):
                continue
            existing = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in cols:
                if name not in existing:
                    stmt = f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"
                    conn.execute(text(stmt))
                    applied.append(stmt)
        for stmt in ADDED_INDEXES:
            conn.execute(text(stmt))
    return applied
