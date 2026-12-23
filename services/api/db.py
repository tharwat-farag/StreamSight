"""ClickHouse client lifecycle management for read-only analytical queries."""

from __future__ import annotations

import logging
from typing import Any

import clickhouse_connect

from services.api.config import ApiSettings

logger = logging.getLogger(__name__)


class ClickHouseClientManager:
    """Manages a ClickHouse HTTP client with explicit timeouts and clean shutdown."""

    def __init__(self, settings: ApiSettings) -> None:
        self._settings = settings
        self._client: Any | None = None

    @property
    def database(self) -> str:
        return self._settings.clickhouse_database

    def _connect(self) -> Any:
        if self._client is None:
            self._client = clickhouse_connect.get_client(
                host=self._settings.clickhouse_host,
                port=self._settings.clickhouse_port,
                username=self._settings.clickhouse_user,
                password=self._settings.clickhouse_password,
                database=self._settings.clickhouse_database,
                secure=self._settings.clickhouse_secure,
                connect_timeout=5,
                send_receive_timeout=self._settings.api_query_timeout_seconds,
                settings={"readonly": 1, "max_execution_time": self._settings.api_query_timeout_seconds},
            )
        return self._client

    def query(self, sql: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Execute a parameterized read-only query and return list of dicts."""
        client = self._connect()
        result = client.query(sql, parameters=parameters or {})
        columns = list(result.column_names)
        return [dict(zip(columns, row)) for row in result.result_rows]

    def ping(self) -> tuple[bool, str | None]:
        """Check ClickHouse reachability without leaking credentials."""
        try:
            rows = self.query("SELECT 1 AS ok")
            return (bool(rows and rows[0].get("ok") == 1), None)
        except Exception as exc:
            logger.warning("ClickHouse ping failed: %s", type(exc).__name__)
            return (False, type(exc).__name__)

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                logger.debug("Ignoring error while closing ClickHouse client")
            finally:
                self._client = None
