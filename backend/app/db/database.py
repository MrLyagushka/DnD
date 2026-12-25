"""Async SQLite engine and schema bootstrap."""

from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base for all models."""


def make_engine(data_dir: str) -> AsyncEngine:
    """Create the SQLite engine, ensuring the data directory exists."""
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    return create_async_engine(f"sqlite+aiosqlite:///{data_dir}/app.db")


async def init_db(engine: AsyncEngine) -> None:
    """Create all tables that do not exist yet."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
