"""Run from the repository root with python -m ml.training.isolation_forest."""

import csv
import json
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, confusion_matrix, precision_recall_fscore_support

from backend.app.modules.logs.features import LogWindow
from ml.preprocessing.synthetic import MINUTES_PER_DAY, generate_windows


FEATURES = (
    "total_count", "warning_count", "error_count", "critical_count", "unknown_count", "error_rate",
)
OUTPUT = Path(__file__).resolve().parents[1] / "artifacts"


def feature_matrix(windows: Iterable[LogWindow]) -> np.ndarray:
    return np.array([[getattr(window, name) for name in FEATURES] for window in windows])


def evaluate(scenarios: list[str], test_scores: np.ndarray, threshold: float) -> dict:
    predicted = test_scores > threshold
    actual = np.array([scenario != "normal" for scenario in scenarios])
    precision, recall, f1, _ = precision_recall_fscore_support(
        actual, predicted, average="binary", zero_division=0
    )
    tn, fp, fn, tp = confusion_matrix(actual, predicted, labels=[False, True]).ravel().tolist()
    detected = Counter(name for name, flag in zip(scenarios, predicted, strict=True) if flag)
    return {
        "test_windows": len(actual),
        "threshold": threshold,
        "true_positives": tp, "false_positives": fp,
        "true_negatives": tn, "false_negatives": fn,
        "precision": float(precision), "recall": float(recall), "f1": float(f1),
        "average_precision": float(average_precision_score(actual, test_scores)),
        "by_scenario": {
            name: {"windows": count, "flagged": detected[name]}
            for name, count in Counter(scenarios).items()
        },
    }


def main() -> None:
    samples = generate_windows()
    train_end = 2 * MINUTES_PER_DAY
    test_start = 3 * MINUTES_PER_DAY
    matrix = feature_matrix(window for window, _ in samples)

    model = IsolationForest(n_estimators=100, random_state=42)
    model.fit(matrix[:train_end])
    # Invert scikit-learn's score so larger values mean more anomalous windows.
    scores = -model.score_samples(matrix)
    threshold = float(np.quantile(scores[train_end:test_start], 0.99, method="higher"))
    scenarios = [scenario for _, scenario in samples[test_start:]]
    report = {
        "training_windows": train_end,
        "calibration_windows": test_start - train_end,
        **evaluate(scenarios, scores[test_start:], threshold),
    }

    OUTPUT.mkdir(parents=True, exist_ok=True)
    with (OUTPUT / "windows.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["window_start", *FEATURES, "split", "scenario", "is_anomaly", "score", "flagged"])
        for index, (window, scenario) in enumerate(samples):
            split = "train" if index < train_end else "calibration" if index < test_start else "test"
            writer.writerow([
                window.window_start.isoformat(), *matrix[index], split, scenario,
                int(scenario != "normal"), scores[index], int(scores[index] > threshold),
            ])
    joblib.dump(
        {"model": model, "features": FEATURES, "threshold": threshold},
        OUTPUT / "isolation_forest.joblib",
    )
    summary = json.dumps(report, indent=2)
    (OUTPUT / "metrics.json").write_text(summary + "\n", encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    main()
