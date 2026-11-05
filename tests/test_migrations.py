"""The migration lands in `intel` only, and models and migrations agree."""

from __future__ import annotations

import asyncio
from typing import Any

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.models import Base

TABLES = {"profiles", "opportunities", "matches", "feedback", "feed_cursors", "ratings"}


async def _query(url: str, sql: str) -> list[Any]:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as connection:
            return list((await connection.execute(text(sql))).all())
    finally:
        await engine.dispose()


async def _diff(url: str) -> list[Any]:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as connection:

            def diff(sync_connection: Any) -> list[Any]:
                context = MigrationContext.configure(
                    sync_connection,
                    opts={
                        "include_schemas": True,
                        "include_name": lambda name, type_, parents: (
                            name == "intel" if type_ == "schema" else True
                        ),
                        "version_table_schema": "intel",
                    },
                )
                return list(compare_metadata(context, Base.metadata))

            return await connection.run_sync(diff)
    finally:
        await engine.dispose()


async def test_every_table_lives_in_intel_only(test_database_url):
    rows = await _query(
        test_database_url,
        "SELECT schemaname, tablename FROM pg_tables WHERE tablename IN "
        "('profiles', 'opportunities', 'matches', 'feedback', 'feed_cursors', 'ratings', "
        "'alembic_version')",
    )
    assert {schema for schema, _ in rows} == {"intel"}
    assert {table for _, table in rows} == TABLES | {"alembic_version"}


def test_models_and_migrations_agree(test_database_url):
    assert asyncio.run(_diff(test_database_url)) == []
