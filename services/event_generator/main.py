"""Entry point for the StreamSight event generator service."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
from typing import Any

from services.event_generator.config import ConfigurationError, load_settings
from services.event_generator.orchestrator import EventGeneratorOrchestrator

logger = logging.getLogger(__name__)


def _configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="StreamSight real-time telemetry event generator."
    )
    parser.add_argument(
        "--check-config",
        action="store_true",
        help="Validate and display non-sensitive configuration without starting Kafka publishing.",
    )
    parser.add_argument(
        "--max-events",
        type=int,
        default=None,
        help="Stop gracefully after generating this many total events.",
    )
    parser.add_argument(
        "--duration-seconds",
        type=float,
        default=None,
        help="Stop gracefully after running for this many seconds.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional random seed for reproducible event generation.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        help="Logging verbosity level.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Load settings and run either config check or the event generator."""
    args = _build_parser().parse_args(argv)
    _configure_logging(args.log_level)

    try:
        settings = load_settings()
    except ConfigurationError as exc:
        logger.error("Configuration validation failed: %s", exc)
        return 1

    if args.check_config:
        print("StreamSight Configuration Loaded Successfully")
        print()
        print(f"Kafka: {settings.kafka_bootstrap_servers}")
        print(f"Logs Topic: {settings.kafka_topic_logs}")
        print(f"Metrics Topic: {settings.kafka_topic_metrics}")
        print(f"Traces Topic: {settings.kafka_topic_traces}")
        print(f"Service Count: {settings.service_count}")
        print(f"Events Per Second: {settings.events_per_second}")
        return 0

    try:
        orchestrator = EventGeneratorOrchestrator(settings, seed=args.seed)

        def _handle_signal(signum: int, _frame: Any) -> None:
            logger.info("Signal %s received; requesting graceful shutdown", signum)
            orchestrator.request_stop()

        signal.signal(signal.SIGINT, _handle_signal)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, _handle_signal)

        stats = orchestrator.run(
            max_events=args.max_events,
            duration_seconds=args.duration_seconds,
        )
        if stats.failed_total > 0 or stats.undelivered_total > 0:
            logger.error(
                "Event generator finished with incomplete delivery: failed=%d undelivered=%d",
                stats.failed_total,
                stats.undelivered_total,
            )
            return 1
        return 0
    except Exception:
        logger.exception("Event generator terminated with an unexpected error")
        return 1


if __name__ == "__main__":
    sys.exit(main())
