import unittest
from datetime import UTC, datetime, timedelta, timezone

from app.modules.logs.features import build_windows
from app.modules.logs.models import LogFormat
from app.modules.logs.processing import parse_entries


class LogFeatureTests(unittest.TestCase):
    def test_minute_boundary_and_severity_counts(self):
        start = datetime(2026, 12, 25, 12, 59, tzinfo=UTC)
        events = [
            (start, "INFO"),
            (start, "ERROR"),
            (start + timedelta(seconds=20), "WARNING"),
            (start + timedelta(seconds=59, microseconds=999999), "CRITICAL"),
            (start + timedelta(minutes=1), "UNKNOWN"),
        ]
        first, second = build_windows(events)
        self.assertEqual(first.window_start, start)
        self.assertEqual(first.total_count, 4)
        self.assertEqual(first.warning_count, 1)
        self.assertEqual(first.error_count, 1)
        self.assertEqual(first.critical_count, 1)
        self.assertEqual(first.error_rate, 0.5)
        self.assertEqual(second.window_start, start + timedelta(minutes=1))
        self.assertEqual(second.unknown_count, 1)
        self.assertEqual(second.error_rate, 0)

    def test_offsets_and_gaps(self):
        start = datetime(2026, 12, 25, 0, 0, tzinfo=UTC)
        local = start.astimezone(timezone(timedelta(hours=5, minutes=30)))
        events = [(local, "INFO"), (start, "ERROR"), (start + timedelta(days=2), "DEBUG")]
        first, last = build_windows(events)
        self.assertEqual(first.window_start, start)
        self.assertEqual(first.total_count, 2)
        self.assertEqual(last.window_start, start + timedelta(days=2))
        self.assertEqual(list(build_windows([])), [])

    def test_normalized_parser_output(self):
        raw = b'2026-12-25T12:00:00Z ERR Timeout\n2026-12-25T12:00:01Z FATAL Outage'
        entries = parse_entries(raw, LogFormat.TEXT)
        window, = build_windows((entry["timestamp"], entry["severity"]) for entry in entries)
        self.assertEqual(window.total_count, 2)
        self.assertEqual(window.error_rate, 1)

    def test_invalid_training_input(self):
        start = datetime(2026, 12, 25, tzinfo=UTC)
        with self.assertRaises(ValueError):
            list(build_windows([(start, "INFO"), (start - timedelta(minutes=1), "ERROR")]))
        with self.assertRaises(ValueError):
            list(build_windows([(start.replace(tzinfo=None), "INFO")]))
