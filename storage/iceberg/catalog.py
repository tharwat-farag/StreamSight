"""PyIceberg SQLite SqlCatalog configuration backed by MinIO S3 storage.

NOTE: SQLite is intended strictly as a single-writer local development catalog.
Use a dedicated REST/PostgreSQL/Glue/Nessie catalog for multi-writer production.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from pyiceberg.catalog.sql import SqlCatalog

from storage.config import StorageSettings


def _ensure_sqlite_parent_dir(catalog_uri: str) -> None:
    prefix = "sqlite:///"
    if not catalog_uri.startswith(prefix):
        return
    db_path = catalog_uri[len(prefix) :]
    if db_path and db_path != ":memory:":
        Path(db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)


def load_iceberg_catalog(settings: StorageSettings) -> SqlCatalog:
    """Create and return a PyIceberg SqlCatalog configured for MinIO S3."""
    _ensure_sqlite_parent_dir(settings.iceberg_catalog_uri)

    # Ensure PyArrow/s3fs recognize MinIO path-style S3 access cleanly.
    properties: dict[str, Any] = {
        "uri": settings.iceberg_catalog_uri,
        "warehouse": settings.iceberg_warehouse,
        "s3.endpoint": settings.minio_endpoint,
        "s3.access-key-id": settings.minio_root_user,
        "s3.secret-access-key": settings.minio_root_password,
        "s3.region": settings.minio_region,
        "s3.path-style-access": "true",
        "py-io-impl": "pyiceberg.io.pyarrow.PyArrowFileIO",
    }
    os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")
    return SqlCatalog(settings.iceberg_catalog_name, **properties)
