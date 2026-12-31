import unittest
from datetime import UTC, datetime, timedelta

from app.modules.logs.events import group_events
from app.modules.logs.schemas import AnomalyWindow


def minute(index: int, ratio: float, *triggers: str) -> AnomalyWindow:
    return AnomalyWindow(
        window_start=datetime(2026, 1, 1, 23, 59, tzinfo=UTC) + timedelta(minutes=index),
        total_count=12,
        forest_score=0.5,
        volume_deviation=0.5,
        score_ratio=ratio,
        flagged=bool(triggers),
        triggers=list(triggers),
    )


class EventTests(unittest.TestCase):
    def test_empty_and_unflagged(self):
        self.assertEqual(list(group_events([])), [])
        self.assertEqual(list(group_events([minute(0, 1.0)])), [])

    def test_midnight_and_multiple_triggers_with_tied_peaks(self):
        windows = [
            minute(0, 1.2, "isolation_forest"),
            minute(1, 3.0, "high_volume", "isolation_forest"),
            minute(2, 3.0, "high_volume"),
        ]
        event, = group_events(windows)
        self.assertEqual(event.start, windows[0].window_start)
        self.assertEqual(event.end_exclusive, minute(3, 0).window_start)
        self.assertEqual(event.duration_minutes, 3)
        self.assertEqual(event.total_count, 36)
        self.assertEqual(event.triggers, ["high_volume", "isolation_forest"])
        self.assertEqual(event.peak_score_ratio, 3.0)
        self.assertEqual(event.peak_minute, windows[1].window_start)

    def test_normal_and_missing_minutes_split_events(self):
        windows = [
            minute(0, 2.0, "low_volume"), minute(1, 0.6),
            minute(2, 2.1, "low_volume"), minute(4, 3.1, "high_volume"),
        ]
        events = list(group_events(windows))
        self.assertEqual([event.duration_minutes for event in events], [1, 1, 1])
        self.assertEqual(
            [event.start for event in events],
            [minute(i, 0).window_start for i in (0, 2, 4)],
        )

    def test_long_run_crosses_batch_boundaries(self):
        events = group_events(minute(i, 1.1, "isolation_forest") for i in range(1001))
        event, = events
        self.assertEqual(event.duration_minutes, 1001)
        self.assertEqual(event.total_count, 1001 * 12)
