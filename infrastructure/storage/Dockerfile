FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY requirements-storage.txt /app/requirements-storage.txt
RUN pip install --no-cache-dir -r /app/requirements-storage.txt

# Persist SQLite Iceberg catalog on a dedicated named volume.
RUN mkdir -p /var/lib/iceberg

CMD ["python", "-m", "storage.ingestion.orchestrator"]
