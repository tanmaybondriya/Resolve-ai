"""Prepare consecutive minute sequences with python -m ml.preprocessing.sequences."""

import json
from datetime import UTC, timedelta

import joblib
import numpy as np
from sklearn.preprocessing import StandardScaler

from backend.app.modules.logs.detector import FEATURES, OUTPUT, feature_matrix
from backend.app.modules.logs.features import LogWindow
from ml.preprocessing.synthetic import MINUTES_PER_DAY, generate_windows


SEQUENCE_LENGTH = 10


def build_sequences(
    windows: list[LogWindow], scaler: StandardScaler, length: int = SEQUENCE_LENGTH
) -> tuple[np.ndarray, list[int]]:
    """Return scaled sequences and their last row indices for one ordered upload or split."""
    if length < 1:
        raise ValueError("Sequence length must be positive")
    ends = []
    previous = None
    run_length = 0
    for index, window in enumerate(windows):
        start = window.window_start
        if start.tzinfo is None or start.second or start.microsecond:
            raise ValueError("Expected timezone-aware minute boundaries")
        start = start.astimezone(UTC)
        if previous is not None and start <= previous:
            raise ValueError("Expected strictly increasing window timestamps")
        if previous is None or start - previous != timedelta(minutes=1):
            run_length = 0
        run_length += 1
        if run_length >= length:
            ends.append(index)
        previous = start

    if not ends:
        return np.empty((0, length, len(FEATURES)), dtype=np.float32), ends

    scaled = scaler.transform(feature_matrix(windows)).astype(np.float32)
    sequences = np.stack([scaled[end + 1 - length:end + 1] for end in ends])
    return sequences, ends


def main() -> None:
    samples = generate_windows()
    training_end = 2 * MINUTES_PER_DAY
    test_start = 3 * MINUTES_PER_DAY
    splits = {
        "train": samples[:training_end],
        "calibration": samples[training_end:test_start],
        "test": samples[test_start:],
    }
    # Fit on individual normal minutes before overlap can give some minutes more weight.
    scaler = StandardScaler().fit(feature_matrix(window for window, _ in splits["train"]))
    arrays = {}
    summary = {}
    for name, split in splits.items():
        windows = [window for window, _ in split]
        sequences, ends = build_sequences(windows, scaler)
        arrays[f"X_{name}"] = sequences
        arrays[f"{name}_end"] = np.array([windows[i].window_start.isoformat() for i in ends])
        summary[name] = {"minutes": len(windows), "shape": list(sequences.shape)}
        if name == "test":
            # A sequence describes the current minute using only its preceding context.
            arrays["test_scenario"] = np.array([split[i][1] for i in ends])
            arrays["y_test"] = arrays["test_scenario"] != "normal"
            summary[name]["anomalous_end_minutes"] = int(arrays["y_test"].sum())

    OUTPUT.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUTPUT / "lstm_sequences.npz", **arrays)
    joblib.dump(
        {"scaler": scaler, "features": FEATURES, "sequence_length": SEQUENCE_LENGTH,
         "window_seconds": 60},
        OUTPUT / "lstm_preprocessing.joblib",
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
