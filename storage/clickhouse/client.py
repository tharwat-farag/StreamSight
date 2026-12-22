"""ClickHouse HTTP client factory using environment-based settings."""

from __future__ import annotations

from typing import Any

import clickhouse_connect

from storage.config import StorageSettings


def create_clickhouse_client(
    settings: StorageSettings,
    *,
    database: str | None = None,
) -> Any:
    """Create a ClickHouse HTTP client for the configured StreamSight server."""
    return clickhouse_connect.get_client(
        host=settings.clickhouse_host,
        port=settings.clickhouse_port,
        username=settings.clickhouse_user,
        password=settings.clickhouse_password,
        database=database if database is not None else settings.clickhouse_database,
    )
