"""Single-writer Apache Iceberg Parquet appender with explicit retry tracking."""

from __future__ import annotations

import logging
import time
from typing import Any

from storage.iceberg.tables import rows_to_arrow_table

logger = logging.getLogger(__name__)


class IcebergWriter:
    """Appends normalized batch rows to Iceberg tables stored on MinIO S3."""

    def __init__(
        self,
        catalog: Any,
        namespace: str,
        *,
        max_retries: int = 3,
        retry_backoff_seconds: float = 1.0,
    ) -> None:
        self._catalog = catalog
        self._namespace = namespace
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self.written_count = 0
        self.retry_count = 0
        self.failed_write_count = 0

    def write_batch(self, stream_name: str, rows: list[dict[str, Any]]) -> int:
        """Append ``rows`` as Parquet files and commit a new Iceberg snapshot."""
        if not rows:
            return 0
        identifier = f"{self._namespace}.{stream_name}"
        arrow_table = rows_to_arrow_table(stream_name, rows)

        last_exc: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                table = self._catalog.load_table(identifier)
                table.append(arrow_table)
                self.written_count += len(rows)
                return len(rows)
            except Exception as exc:
                last_exc = exc
                self.failed_write_count += 1
                if attempt < self._max_retries:
                    self.retry_count += 1
                    delay = self._retry_backoff_seconds * (2 ** (attempt - 1))
                    logger.warning(
                        "Iceberg append failed for table=%s (attempt %d/%d): %s; retrying in %.2fs",
                        identifier,
                        attempt,
                        self._max_retries,
                        exc,
                        delay,
                    )
                    time.sleep(delay)
                else:
                    logger.error(
                        "Iceberg append exhausted retries for table=%s: %s",
                        identifier,
                        exc,
                    )
        assert last_exc is not None
        raise last_exc
