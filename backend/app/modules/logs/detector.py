"""Shared scoring for offline evaluation and inference on normalized UTC minutes."""

from collections.abc import Iterable
from datetime import UTC
from pathlib import Path

import joblib
import numpy as np
from sklearn import __version__ as sklearn_version

from .features import LogWindow


FEATURES = (
    "total_count", "warning_count", "error_count", "critical_count", "unknown_count", "error_rate",
)
OUTPUT = Path(__file__).resolve().parents[4] / "ml" / "artifacts"
BUNDLE = OUTPUT / "traffic_forest.joblib"


def feature_matrix(windows: Iterable[LogWindow]) -> np.ndarray:
    return np.array([[getattr(window, name) for name in FEATURES] for window in windows])


def volume_scores(windows: list[LogWindow], profile: dict[int, tuple[float, float]]) -> np.ndarray:
    scores = []
    for window in windows:
        mean, spread = profile[window.window_start.astimezone(UTC).hour]
        scores.append(abs(window.total_count - mean) / spread)
    return np.array(scores)


def load_detector() -> dict:
    # Only load the trusted local artifact produced by the comparison runner.
    if not BUNDLE.is_file():
        raise ValueError("Run python -m ml.evaluation.traffic_baseline to generate the detector")
    bundle = joblib.load(BUNDLE)
    if bundle["sklearn_version"] != sklearn_version or bundle["features"] != FEATURES:
        raise ValueError("Incompatible model version or feature order. Regenerate the detector.")
    if bundle["window_seconds"] != 60 or bundle["model"].n_features_in_ != len(FEATURES):
        raise ValueError("Incompatible window size or feature count")
    for key in ("forest_cutoff", "volume_cutoff"):
        if not np.isfinite(bundle[key]) or bundle[key] <= 0:
            raise ValueError("Invalid detector threshold")
    for hour in range(24):
        mean, spread = bundle["profile"][hour]
        if not np.isfinite(mean) or not np.isfinite(spread) or spread <= 0:
            raise ValueError("Invalid hourly traffic profile")
    return bundle


def score_windows(windows: list[LogWindow], bundle: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    forest_scores = -bundle["model"].score_samples(feature_matrix(windows))
    deviations = volume_scores(windows, bundle["profile"])
    combined = np.maximum(
        forest_scores / bundle["forest_cutoff"], deviations / bundle["volume_cutoff"]
    )
    return forest_scores, deviations, combined


def score_rows(windows: list[LogWindow], detector: dict) -> list[dict]:
    """Keep CLI and API decision rules identical, including strict cutoff comparisons."""
    if not windows:
        return []
    forest, volume, combined = score_windows(windows, detector)
    results = []
    for window, score, deviation, ratio in zip(windows, forest, volume, combined, strict=True):
        triggers = []
        if score > detector["forest_cutoff"]:
            triggers.append("isolation_forest")
        if deviation > detector["volume_cutoff"]:
            expected, _ = detector["profile"][window.window_start.astimezone(UTC).hour]
            triggers.append("high_volume" if window.total_count > expected else "low_volume")
        results.append({
            "window_start": window.window_start.isoformat(),
            "total_count": window.total_count,
            "forest_score": float(score),
            "volume_deviation": float(deviation),
            "score_ratio": float(ratio),
            "flagged": bool(triggers),
            "triggers": triggers,
        })
    return results
