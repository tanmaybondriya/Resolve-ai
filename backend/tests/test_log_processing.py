import json
import unittest
from datetime import UTC, datetime

from app.modules.logs.models import LogFormat
from app.modules.logs.processing import parse_entries, redact


class LogProcessingTests(unittest.TestCase):
    def test_text_preserves_unknown_lines_and_normalizes_levels(self):
        content = b"\xef\xbb\xbf[2026-12-24 10:00:00,123] [WARN] Timeout\r\n\r\nstack trace"
        first, second = parse_entries(content, LogFormat.TEXT)
        self.assertEqual(first["timestamp"], datetime(2026, 12, 24, 10, 0, 0, 123000, UTC))
        self.assertEqual(first["severity"], "WARNING")
        self.assertEqual(first["message"], "Timeout")
        self.assertEqual(second["sequence"], 2)
        self.assertEqual(second["severity"], "UNKNOWN")
        self.assertIsNone(second["timestamp"])
        self.assertEqual(second["message"], "stack trace")

    def test_timestamp_variants_and_structured_field_selection(self):
        records = [
            {"@timestamp": "2024-01-01T05:30:00+05:30", "severity": "err", "msg": "timeout"},
            {"time": 1704067200, "level": "fatal", "message": "failure"},
            {"timestamp": 1704067200000, "event": "retry", "password": "synthetic-secret"},
        ]
        for kind, content in (
            (LogFormat.JSON, json.dumps(records)),
            (LogFormat.JSONL, "\n".join(json.dumps(item) for item in records)),
        ):
            with self.subTest(kind=kind):
                entries = list(parse_entries(content.encode(), kind))
                self.assertEqual([item["severity"] for item in entries], ["ERROR", "CRITICAL", "UNKNOWN"])
                self.assertTrue(all(item["timestamp"] == datetime(2024, 1, 1, tzinfo=UTC) for item in entries))
                self.assertNotIn("synthetic-secret", str(entries))

    def test_sensitive_values_are_removed_before_storage(self):
        for message in (
            'db_password="synthetic-secret with spaces"',
            "Authorization: Bearer synthetic-secret",
            "postgres://user:synthetic-secret@localhost/db",
            "api-key=synthetic-secret",
            "-----BEGIN PRIVATE KEY-----\nsynthetic-secret\n-----END PRIVATE KEY-----",
        ):
            with self.subTest(message=message):
                self.assertNotIn("synthetic-secret", redact(message))
        self.assertEqual(redact("user@example.com from 10.0.0.1"), "[EMAIL] from [IP]")

    def test_invalid_timestamp_and_decoded_control_characters(self):
        content = b'{"timestamp":"invalid","message":"text\\u0000example"}'
        entry, = parse_entries(content, LogFormat.JSON)
        self.assertIsNone(entry["timestamp"])
        self.assertNotIn("\x00", entry["message"])
