"""Unit tests for services.event_generator.config."""

from __future__ import annotations

import os
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest import mock

from services.event_generator.config import ConfigurationError, load_settings

_VALID_ENV: dict[str, str] = {
    "KAFKA_BOOTSTRAP_SERVERS": "localhost:29092",
    "KAFKA_TOPIC_LOGS": "telemetry.logs",
    "KAFKA_TOPIC_METRICS": "telemetry.metrics",
    "KAFKA_TOPIC_TRACES": "telemetry.traces",
    "SERVICE_COUNT": "50",
    "EVENTS_PER_SECOND": "10",
}


class TestConfigManager(unittest.TestCase):
    def test_load_settings_valid_from_environ(self) -> None:
        with mock.patch.dict(os.environ, _VALID_ENV, clear=True):
            settings = load_settings(use_dotenv=False)

        self.assertEqual(settings.kafka_bootstrap_servers, "localhost:29092")
        self.assertEqual(settings.kafka_topic_logs, "telemetry.logs")
        self.assertEqual(settings.kafka_topic_metrics, "telemetry.metrics")
        self.assertEqual(settings.kafka_topic_traces, "telemetry.traces")
        self.assertEqual(settings.service_count, 50)
        self.assertEqual(settings.events_per_second, 10)

    def test_settings_is_immutable(self) -> None:
        with mock.patch.dict(os.environ, _VALID_ENV, clear=True):
            settings = load_settings(use_dotenv=False)

        with self.assertRaises(FrozenInstanceError):
            settings.service_count = 10  # type: ignore[misc]

    def test_load_settings_from_explicit_dotenv_file(self) -> None:
        content = "\n".join(f"{k}={v}" for k, v in _VALID_ENV.items())
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            env_file.write_text(content, encoding="utf-8")
            with mock.patch.dict(os.environ, {}, clear=True):
                settings = load_settings(env_path=env_file, override=True)

        self.assertEqual(settings.service_count, 50)
        self.assertEqual(settings.kafka_topic_traces, "telemetry.traces")

    def test_missing_explicit_dotenv_file_raises(self) -> None:
        with self.assertRaises(ConfigurationError) as ctx:
            load_settings(env_path=Path("nonexistent_test_file.env"))
        self.assertIn("not found", str(ctx.exception))

    def test_missing_required_variable_raises_with_name(self) -> None:
        for missing_key in _VALID_ENV:
            env_copy = {k: v for k, v in _VALID_ENV.items() if k != missing_key}
            with self.subTest(missing_key=missing_key):
                with mock.patch.dict(os.environ, env_copy, clear=True):
                    with self.assertRaises(ConfigurationError) as ctx:
                        load_settings(use_dotenv=False)
                self.assertIn(missing_key, str(ctx.exception))

    def test_whitespace_only_bootstrap_servers_raises(self) -> None:
        env_copy = {**_VALID_ENV, "KAFKA_BOOTSTRAP_SERVERS": "   "}
        with mock.patch.dict(os.environ, env_copy, clear=True):
            with self.assertRaises(ConfigurationError) as ctx:
                load_settings(use_dotenv=False)
        self.assertIn("KAFKA_BOOTSTRAP_SERVERS", str(ctx.exception))

    def test_invalid_non_integer_values_raise(self) -> None:
        for key in ("SERVICE_COUNT", "EVENTS_PER_SECOND"):
            for bad_value in ("abc", "10.5", "true"):
                env_copy = {**_VALID_ENV, key: bad_value}
                with self.subTest(key=key, bad_value=bad_value):
                    with mock.patch.dict(os.environ, env_copy, clear=True):
                        with self.assertRaises(ConfigurationError) as ctx:
                            load_settings(use_dotenv=False)
                    self.assertIn(key, str(ctx.exception))

    def test_zero_and_negative_numeric_values_raise(self) -> None:
        for key in ("SERVICE_COUNT", "EVENTS_PER_SECOND"):
            for bad_value in ("0", "-1", "-100"):
                env_copy = {**_VALID_ENV, key: bad_value}
                with self.subTest(key=key, bad_value=bad_value):
                    with mock.patch.dict(os.environ, env_copy, clear=True):
                        with self.assertRaises(ConfigurationError) as ctx:
                            load_settings(use_dotenv=False)
                    self.assertIn(key, str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
