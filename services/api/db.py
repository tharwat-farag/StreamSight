"""ClickHouse client lifecycle management for read-only analytical queries."""

from __future__ import annotations

import logging
import threading
from typing import Any

import clickhouse_connect

from services.api.config import ApiSettings

logger = logging.getLogger(__name__)


class ClickHouseClientManager:
    """Manages thread-local ClickHouse HTTP clients with explicit timeouts and clean shutdown.

    ``clickhouse_connect`` sync clients are not safe for concurrent queries on a single
    instance across FastAPI's worker threads. Storing one client per thread prevents
    ``ProgrammingError: Attempt to execute concurrent queries within the same session``.
    """

    def __init__(self, settings: ApiSettings) -> None:
        self._settings = settings
        self._local = threading.local()
        self._clients: list[Any] = []
        self._lock = threading.Lock()

    @property
    def database(self) -> str:
        return self._settings.clickhouse_database

    def _connect(self) -> Any:
        client = getattr(self._local, "client", None)
        if client is None:
            client = clickhouse_connect.get_client(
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
            self._local.client = client
            with self._lock:
                self._clients.append(client)
        return client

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
        with self._lock:
            clients = list(self._clients)
            self._clients.clear()
        for client in clients:
            try:
                client.close()
            except Exception:
                logger.debug("Ignoring error while closing ClickHouse client")
        if hasattr(self._local, "client"):
            self._local.client = None
