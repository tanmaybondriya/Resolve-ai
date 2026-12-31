import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException, Response
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.modules.logs.models import LogEntry
from app.modules.logs.router import get_event_evidence
from app.modules.logs.schemas import AnomalyEvent


class EventEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.incident_id = uuid4()
        self.upload_id = uuid4()
        start = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
        self.event = AnomalyEvent(
            start=start, end_exclusive=start + timedelta(minutes=2),
            duration_minutes=2, total_count=3, peak_minute=start,
            peak_score_ratio=2, triggers=["low_volume"],
        )
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        LogEntry.__table__.create(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        for sequence, second in enumerate([60, 0, 0, 120, -1, None], 1):
            self.db.add(LogEntry(
                upload_id=self.upload_id, sequence=sequence,
                timestamp=start + timedelta(seconds=second) if second is not None else None,
                severity="ERROR" if sequence == 2 else "INFO", message="synthetic",
            ))
        self.db.add(LogEntry(
            upload_id=uuid4(), sequence=1, timestamp=start,
            severity="WARNING", message="different upload",
        ))
        self.db.flush()

    def page(self, start, offset=0):
        with (
            patch("app.modules.logs.router.count_missing_for_events", return_value=1),
            patch("app.modules.logs.router.iter_anomaly_events", return_value=(e for e in [self.event])),
        ):
            return get_event_evidence(
                self.incident_id, self.upload_id, start, Response(), None, self.db, 2, offset
            )

    def test_event_bounds_order_and_page_independent_counts(self):
        first = self.page(self.event.start)
        last = self.page(self.event.start, offset=2)
        self.assertEqual([entry.sequence for entry in first.entries + last.entries], [2, 3, 1])
        self.assertEqual(first.severity_counts, {"ERROR": 1, "INFO": 2})
        self.assertEqual(last.severity_counts, first.severity_counts)
        self.assertTrue(first.has_more)
        self.assertFalse(last.has_more)

    def test_only_an_exact_event_start_is_accepted(self):
        for minutes in (-1, 1, 2):
            with self.assertRaises(HTTPException) as error:
                self.page(self.event.start + timedelta(minutes=minutes))
            self.assertEqual(error.exception.status_code, 404)
