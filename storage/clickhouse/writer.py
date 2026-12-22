"""Batch ClickHouse writer with explicit retry tracking."""

from __future__ import annotations

import logging
import time
from typing import Any

from storage.clickhouse.schema import CLICKHOUSE_COLUMNS

logger = logging.getLogger(__name__)


class ClickHouseWriter:
    """Writes normalized batch rows into ClickHouse MergeTree tables."""

    def __init__(
        self,
        client: Any,
        database: str,
        *,
        max_retries: int = 3,
        retry_backoff_seconds: float = 1.0,
    ) -> None:
        self._client = client
        self._database = database
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self.written_count = 0
        self.retry_count = 0
        self.failed_write_count = 0

    def write_batch(self, stream_name: str, rows: list[dict[str, Any]]) -> int:
        """Insert ``rows`` into ``<database>.<stream_name>`` with bounded retries."""
        if not rows:
            return 0
        columns = CLICKHOUSE_COLUMNS.get(stream_name)
        if columns is None:
            raise ValueError(f"Unsupported ClickHouse stream: {stream_name!r}")

        table_name = f"{self._database}.{stream_name}"
        matrix = [[row[col] for col in columns] for row in rows]

        last_exc: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                self._client.insert(table_name, matrix, column_names=list(columns))
                self.written_count += len(rows)
                return len(rows)
            except Exception as exc:
                last_exc = exc
                self.failed_write_count += 1
                if attempt < self._max_retries:
                    self.retry_count += 1
                    delay = self._retry_backoff_seconds * (2 ** (attempt - 1))
                    logger.warning(
                        "ClickHouse insert failed for table=%s (attempt %d/%d): %s; retrying in %.2fs",
                        table_name,
                        attempt,
                        self._max_retries,
                        exc,
                        delay,
                    )
                    time.sleep(delay)
                else:
                    logger.error(
                        "ClickHouse insert exhausted retries for table=%s: %s",
                        table_name,
                        exc,
                    )
        assert last_exc is not None
        raise last_exc
