import unittest
from datetime import UTC, datetime, timedelta, timezone

import numpy as np
from sklearn.preprocessing import StandardScaler

from backend.app.modules.logs.detector import FEATURES, feature_matrix
from backend.app.modules.logs.features import LogWindow
from ml.preprocessing.sequences import build_sequences


def sample(minute: int) -> LogWindow:
    start = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=minute)
    return LogWindow(start, 100 + minute, 0, 0, 0, 0, 0.0)


class SequenceTests(unittest.TestCase):
    def setUp(self):
        self.scaler = StandardScaler().fit(feature_matrix([sample(0), sample(2)]))

    def test_sliding_windows_keep_order_and_frozen_training_statistics(self):
        sequences, ends = build_sequences([sample(i) for i in range(12)], self.scaler)
        self.assertEqual(sequences.shape, (3, 10, len(FEATURES)))
        self.assertEqual(ends, [9, 10, 11])
        np.testing.assert_array_equal(sequences[0, 1:], sequences[1, :-1])
        self.assertEqual(sequences[-1, -1, 0], 10)
        self.assertEqual(self.scaler.n_samples_seen_, 2)
        self.assertTrue(np.isfinite(sequences).all())

    def test_gap_restarts_history(self):
        windows = [sample(i) for i in (0, 1, 2, 4, 5, 6)]
        sequences, ends = build_sequences(windows, self.scaler, length=3)
        self.assertEqual(ends, [2, 5])
        np.testing.assert_array_equal(sequences[:, :, 0], [[-1, 0, 1], [3, 4, 5]])

    def test_separate_inputs_cannot_join_across_split_boundaries(self):
        for windows in ([], [sample(i) for i in range(9)], [sample(i) for i in range(9, 18)]):
            sequences, ends = build_sequences(windows, self.scaler)
            self.assertEqual(sequences.shape, (0, 10, len(FEATURES)))
            self.assertEqual(ends, [])

    def test_utc_offsets_and_midnight(self):
        local = sample(0).window_start.astimezone(timezone(timedelta(hours=5, minutes=30)))
        window = LogWindow(local, 100, 0, 0, 0, 0, 0.0)
        _, ends = build_sequences([sample(-1), window], self.scaler, length=2)
        self.assertEqual(ends, [1])

    def test_invalid_order_and_timestamps(self):
        for windows in ([sample(1), sample(0)], [sample(1), sample(1)]):
            with self.assertRaises(ValueError):
                build_sequences(windows, self.scaler)
        for start in (datetime(2026, 1, 1), datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC)):
            with self.assertRaises(ValueError):
                build_sequences([LogWindow(start, 1, 0, 0, 0, 0, 0.0)], self.scaler)
        with self.assertRaises(ValueError):
            build_sequences([], self.scaler, length=0)
