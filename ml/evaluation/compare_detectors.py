"""Compare three frozen detectors with python -m ml.evaluation.compare_detectors."""

import csv
import json
from collections import Counter
from datetime import UTC, datetime, timedelta

import joblib
import numpy as np
import torch

from backend.app.modules.logs.detector import FEATURES, OUTPUT, feature_matrix, load_detector, score_windows
from ml.preprocessing.sequences import SEQUENCE_LENGTH, build_sequences
from ml.preprocessing.synthetic import MINUTES_PER_DAY, simulate_minutes
from ml.training.isolation_forest import evaluate
from ml.training.lstm_autoencoder import LSTMAutoencoder, reconstruction_errors


START = datetime(2026, 2, 1, tzinfo=UTC)
SEED = 20261231
DAYS = 8
SCENARIOS = ("volume_spike", "low_volume", "error_burst", "warning_burst")


def holdout_days():
    """Run six ten-minute episodes per day, balanced over eight independent runs."""
    for day, seed in enumerate(np.random.SeedSequence(SEED).spawn(DAYS)):
        rng = np.random.default_rng(seed)
        schedule = ["normal"] * MINUTES_PER_DAY
        names = [SCENARIOS[(day * 6 + slot) % len(SCENARIOS)] for slot in range(6)]
        rng.shuffle(names)
        for slot, name in enumerate(names):
            start = slot * 240 + int(rng.integers(15, 216))
            schedule[start:start + 10] = [name] * 10
        yield simulate_minutes(schedule, START + timedelta(days=day), rng)


def episode_metrics(labels: list[str], flags: np.ndarray) -> dict:
    episodes = Counter()
    detected = Counter()
    delays = []
    for i, name in enumerate(labels):
        if name == "normal" or (i and labels[i - 1] == name):
            continue
        episodes[name] += 1
        end = i + 1
        while end < len(labels) and labels[end] == name:
            end += 1
        hits = np.flatnonzero(flags[i:end])
        if hits.size:
            detected[name] += 1
            delays.append(int(hits[0]))
    return {
        "episodes": episodes.total(),
        "detected_episodes": detected.total(),
        "median_minutes_to_first_flag_when_detected": float(np.median(delays)) if delays else None,
        "episodes_by_scenario": {
            name: {"total": count, "detected": detected[name]} for name, count in episodes.items()
        },
    }


def main() -> None:
    torch.set_num_threads(1)
    baseline = joblib.load(OUTPUT / "isolation_forest.joblib")
    traffic = load_detector()
    checkpoint = torch.load(OUTPUT / "lstm_autoencoder.pt", map_location="cpu", weights_only=True)
    preprocessing = joblib.load(OUTPUT / "lstm_preprocessing.joblib")
    scaler = preprocessing["scaler"]
    if not (
        baseline["features"] == checkpoint["features"] == preprocessing["features"] == FEATURES
        and checkpoint["sequence_length"] == preprocessing["sequence_length"] == SEQUENCE_LENGTH
        and checkpoint["window_seconds"] == preprocessing["window_seconds"] == 60
        and checkpoint["score_method"] == "last_minute_mse"
        and np.array_equal(scaler.mean_, checkpoint["mean"])
        and np.array_equal(scaler.scale_, checkpoint["scale"])
    ):
        raise ValueError("The saved detectors and preprocessing metadata are incompatible")
    model = LSTMAutoencoder(len(FEATURES), checkpoint["hidden_size"])
    model.load_state_dict(checkpoint["state_dict"])
    thresholds = {
        "forest": baseline["threshold"],
        "traffic_aware": 1.0,
        "lstm": checkpoint["threshold"],
    }
    scores = {name: [] for name in thresholds}
    timestamps, labels = [], []
    for samples in holdout_days():
        windows = [window for window, _ in samples]
        sequences, ends = build_sequences(windows, scaler)
        # Every detector receives exactly the same end minutes, without cross-day context.
        observed = [windows[i] for i in ends]
        timestamps.extend(window.window_start.isoformat() for window in observed)
        labels.extend(samples[i][1] for i in ends)
        scores["forest"].extend(-baseline["model"].score_samples(feature_matrix(observed)))
        scores["traffic_aware"].extend(score_windows(observed, traffic)[2])
        scores["lstm"].extend(reconstruction_errors(model, torch.from_numpy(sequences)))

    report = {
        "seed": SEED, "days": DAYS, "first_minute": timestamps[0], "last_minute": timestamps[-1],
        "forest_cutoff": traffic["forest_cutoff"], "volume_cutoff": traffic["volume_cutoff"],
        "detectors": {},
    }
    flags = {}
    for name, threshold in thresholds.items():
        values = np.asarray(scores[name])
        if len(values) != len(labels) or not np.isfinite(values).all():
            raise ValueError(f"Missing or invalid scores for {name}")
        flags[name] = values > threshold
        report["detectors"][name] = {
            **evaluate(labels, values, threshold),
            **episode_metrics(labels, flags[name]),
        }

    with (OUTPUT / "detector_comparison.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["minute", "scenario", *scores, *(name + "_flag" for name in flags)])
        for i, (minute, label) in enumerate(zip(timestamps, labels, strict=True)):
            writer.writerow([
                minute, label, *(values[i] for values in scores.values()),
                *(int(predicted[i]) for predicted in flags.values()),
            ])
    summary = json.dumps(report, indent=2, allow_nan=False)
    (OUTPUT / "detector_comparison.json").write_text(summary + "\n", encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    main()
