"""Shared fixtures. DATABASE_URL has to be set (see .env.example) because
app.core.database builds a SQLAlchemy engine at import time.

Real Postgres: a dedicated test database, migrated by the same Alembic
revisions as the dev database, and each test inside a transaction that is
rolled back afterward. Same shape as inroad-sourcing's conftest."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncGenerator
from pathlib import Path

import asyncpg
import pytest
import pytest_asyncio
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from alembic import command
from app.core.database import get_db
from app.core.security.service_auth import get_service_auth
from app.core.security.service_auth_keys import build_binding
from app.core.settings import settings as pg_settings
from app.main import app
from tests.support.service_tokens import API, bearer, trusted

# Overridable so a phase that adds migrations can test them against a
# dedicated database instead of upgrading the shared test database.
_TEST_DB_NAME = os.environ.get("INTEL_TEST_DB_NAME", "inroad_intel_test")
_ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


@pytest.fixture(autouse=True)
def _no_keys_or_jobs(monkeypatch):
    """Whatever the developer's .env holds: no signing key, matching off,
    and nobody trusted - a test that needs one sets it itself."""
    monkeypatch.setattr(pg_settings, "service_token_key_id", "")
    monkeypatch.setattr(pg_settings, "service_token_private_key", SecretStr(""))
    monkeypatch.setattr(pg_settings, "opportunity_matching_enabled", False)
    monkeypatch.setattr(pg_settings, "service_auth_trusted_issuers", "")


_LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1", None})


def _is_ip_literal(name: str) -> bool:
    # Resolving a literal involves no DNS (the SSRF tests rely on it).
    import ipaddress

    try:
        ipaddress.ip_address(name.strip("[]"))
    except ValueError:
        return False
    return True


@pytest.fixture(autouse=True)
def _no_outbound_network(monkeypatch):
    """No test resolves or connects to a public host: a forgotten mock fails
    here. Loopback stays reachable for the test Postgres and Redis."""
    import socket

    real = socket.getaddrinfo

    def guarded(host, *args, **kwargs):
        name = host.decode() if isinstance(host, bytes) else host
        if name not in _LOOPBACK and not _is_ip_literal(name):
            raise OSError(f"tests may not resolve {name!r}: mock the provider")
        return real(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", guarded)

    # An IP literal skips DNS, so connections are checked too.
    import ipaddress

    def _check_address(address):
        if isinstance(address, tuple) and address:
            ip = ipaddress.ip_address(str(address[0]).split("%")[0])
            if not ip.is_loopback:
                raise OSError(f"tests may not connect to {address[0]!r}: mock the provider")

    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def guarded_connect(self, address):
        _check_address(address)
        return real_connect(self, address)

    def guarded_connect_ex(self, address):
        _check_address(address)
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)


def _with_database(url: str, dbname: str) -> str:
    base, _, _ = url.rpartition("/")
    return f"{base}/{dbname}"


def _admin_dsn() -> str:
    # asyncpg wants a plain postgresql:// DSN, not SQLAlchemy's +asyncpg one.
    return _with_database(pg_settings.database_url, "postgres").replace(
        "postgresql+asyncpg://", "postgresql://"
    )


async def _ensure_test_database() -> None:
    conn = await asyncpg.connect(_admin_dsn())
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", _TEST_DB_NAME)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{_TEST_DB_NAME}"')
    finally:
        await conn.close()


def _migrate_test_database(test_db_url: str) -> None:
    config = Config(str(_ALEMBIC_INI))
    config.attributes["configure_url"] = test_db_url
    command.upgrade(config, "head")


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """Session-scoped: the test database is created and migrated once, not
    once per test. Doesn't hand out an engine, just the URL: pytest-asyncio
    gives each test function its own event loop by default, and an asyncpg
    connection pool built on one loop breaks when a later test's loop tries
    to use it, so the engine itself has to be built fresh per test."""
    asyncio.run(_ensure_test_database())
    test_db_url = _with_database(pg_settings.database_url, _TEST_DB_NAME)
    _migrate_test_database(test_db_url)
    return test_db_url


@pytest_asyncio.fixture
async def db_session(test_database_url: str) -> AsyncGenerator[AsyncSession, None]:
    """One real transaction per test, rolled back after, so nothing a test
    writes outlives it."""
    engine = create_async_engine(test_database_url)
    try:
        async with engine.connect() as connection:
            await connection.begin()
            session = AsyncSession(
                bind=connection,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            )
            try:
                yield session
            finally:
                await session.close()
                await connection.rollback()
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def api_client(db_session, monkeypatch) -> AsyncGenerator[AsyncClient, None]:  # type: ignore[no-untyped-def]
    """The app over ASGI on the test's session, trusting a test inroad-api
    key, with every scope's token by default."""
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_service_auth] = lambda: build_binding(trusted(API.entry()))
    monkeypatch.setattr(pg_settings, "intelligence_callers", ["inroad-api"])
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test", headers=bearer()
        ) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
