"""Async SQLite engine and schema bootstrap (incl. legacy one-game-per-user migration)."""

from pathlib import Path

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base for all models."""


def make_engine(data_dir: str) -> AsyncEngine:
    """Create the SQLite engine, ensuring the data directory exists."""
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    return create_async_engine(f"sqlite+aiosqlite:///{data_dir}/app.db")


def _rename_legacy(sync_conn) -> None:
    """Old schema: characters.user_id unique, no campaign_id. SQLite cannot drop the
    unique constraint in place, so the tables are renamed and rebuilt by create_all."""
    insp = inspect(sync_conn)
    if "characters" in insp.get_table_names():
        columns = {c["name"] for c in insp.get_columns("characters")}
        if "campaign_id" not in columns:
            sync_conn.execute(text("ALTER TABLE characters RENAME TO characters_legacy"))
            sync_conn.execute(text("ALTER TABLE campaigns RENAME TO campaigns_legacy"))


def _copy_legacy(sync_conn) -> None:
    """Move legacy rows into the slot schema, preserving ids so history stays linked."""
    if "characters_legacy" not in inspect(sync_conn).get_table_names():
        return
    sync_conn.execute(
        text(
            "INSERT INTO campaigns (id, user_id, name, created_at) "
            "SELECT c.id, c.user_id, COALESCE(ch.name, 'Кампания'), c.created_at "
            "FROM campaigns_legacy c LEFT JOIN characters_legacy ch ON ch.user_id = c.user_id"
        )
    )
    sync_conn.execute(
        text(
            "INSERT INTO campaigns (user_id, name, created_at) "
            "SELECT ch.user_id, ch.name, ch.created_at FROM characters_legacy ch "
            "WHERE ch.user_id NOT IN (SELECT user_id FROM campaigns_legacy)"
        )
    )
    sync_conn.execute(
        text(
            "INSERT INTO characters (id, campaign_id, name, archetype, backstory, difficulty, stats, "
            "hp, max_hp, level, xp, abilities, inventory, created_at) "
            "SELECT ch.id, c.id, ch.name, ch.archetype, ch.backstory, ch.difficulty, ch.stats, "
            "ch.hp, ch.max_hp, ch.level, ch.xp, ch.abilities, ch.inventory, ch.created_at "
            "FROM characters_legacy ch JOIN campaigns c ON c.user_id = ch.user_id"
        )
    )
    sync_conn.execute(text("DROP TABLE characters_legacy"))
    sync_conn.execute(text("DROP TABLE campaigns_legacy"))


def _add_campaign_columns(sync_conn) -> None:
    """SQLite не добавляет колонки через create_all — ALTER для существующих campaigns."""
    insp = inspect(sync_conn)
    if "campaigns" in insp.get_table_names():
        columns = {c["name"] for c in insp.get_columns("campaigns")}
        if "system" not in columns:
            sync_conn.execute(text("ALTER TABLE campaigns ADD COLUMN system VARCHAR(10) NOT NULL DEFAULT 'demo'"))
        if "story" not in columns:
            sync_conn.execute(text("ALTER TABLE campaigns ADD COLUMN story TEXT NOT NULL DEFAULT ''"))
        if "dm_secret" not in columns:
            sync_conn.execute(text("ALTER TABLE campaigns ADD COLUMN dm_secret TEXT NOT NULL DEFAULT ''"))


def _add_party_columns(sync_conn) -> None:
    """Multiplayer columns; drops the unique index "one character per campaign"."""
    insp = inspect(sync_conn)
    tables = insp.get_table_names()
    wanted = {"campaigns": "invite_code VARCHAR(16)", "characters": "user_id INTEGER", "messages": "author VARCHAR(40)"}
    for table, column in wanted.items():
        if table in tables and column.split()[0] not in {c["name"] for c in insp.get_columns(table)}:
            sync_conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column}"))
    if "characters" in tables:
        for index in insp.get_indexes("characters"):
            if index["column_names"] == ["campaign_id"] and index["unique"]:
                sync_conn.execute(text(f'DROP INDEX "{index["name"]}"'))
                sync_conn.execute(text("CREATE INDEX ix_characters_campaign_id ON characters (campaign_id)"))


def _add_feature_columns(sync_conn) -> None:
    """Статус целей и реплики NPC для баз, созданных раньше."""
    insp = inspect(sync_conn)
    tables = insp.get_table_names()
    wanted = {"world_facts": "status VARCHAR(10) NOT NULL DEFAULT 'active'", "messages": "speech JSON"}
    for table, column in [*wanted.items(), *(("campaigns", c) for c in _HARDCORE_COLUMNS)]:
        if table in tables and column.split()[0] not in {c["name"] for c in inspect(sync_conn).get_columns(table)}:
            sync_conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column}"))


_HARDCORE_COLUMNS = ("hardcore BOOLEAN NOT NULL DEFAULT 0", "dead BOOLEAN NOT NULL DEFAULT 0")


async def init_db(engine: AsyncEngine) -> None:
    """Create missing tables; migrate the legacy single-game schema once if detected."""
    async with engine.begin() as conn:
        await conn.run_sync(_rename_legacy)
        await conn.run_sync(_add_campaign_columns)
        await conn.run_sync(_add_party_columns)
        await conn.run_sync(_add_feature_columns)
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_copy_legacy)
