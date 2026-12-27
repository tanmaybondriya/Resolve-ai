"""Compare the original forest and an hourly volume check on a new synthetic day."""

import csv
import json
from datetime import UTC, timedelta

import numpy as np
from sklearn.ensemble import IsolationForest

from backend.app.modules.logs.features import LogWindow
from ml.preprocessing.synthetic import MINUTES_PER_DAY, START, generate_windows, simulate_minutes
from ml.training.isolation_forest import OUTPUT, evaluate, feature_matrix


HOLDOUT_SEED = 20261226


def fresh_holdout() -> list[tuple[LogWindow, str]]:
    schedule = ["normal"] * MINUTES_PER_DAY
    for minute, name in (
        (75, "low_volume"), (280, "error_burst"), (490, "volume_spike"),
        (755, "warning_burst"), (990, "volume_spike"), (1235, "error_burst"),
    ):
        schedule[minute:minute + 10] = [name] * 10
    return simulate_minutes(schedule, START + timedelta(days=4), np.random.default_rng(HOLDOUT_SEED))


def fit_hourly_profile(training: list[LogWindow]) -> dict[int, tuple[float, float]]:
    volumes = {hour: [] for hour in range(24)}
    for window in training:
        volumes[window.window_start.astimezone(UTC).hour].append(window.total_count)
    if any(not values for values in volumes.values()):
        raise ValueError("The training baseline must cover every UTC hour")
    return {
        hour: (float(np.mean(values)), max(1.0, float(np.std(values))))
        for hour, values in volumes.items()
    }


def volume_scores(windows: list[LogWindow], profile: dict[int, tuple[float, float]]) -> np.ndarray:
    scores = []
    for window in windows:
        mean, spread = profile[window.window_start.astimezone(UTC).hour]
        scores.append(abs(window.total_count - mean) / spread)
    return np.array(scores)


def main() -> None:
    normal = [window for window, _ in generate_windows()[:3 * MINUTES_PER_DAY]]
    training = normal[:2 * MINUTES_PER_DAY]
    calibration = normal[2 * MINUTES_PER_DAY:]
    forest = IsolationForest(n_estimators=100, random_state=42)
    forest.fit(feature_matrix(training))
    profile = fit_hourly_profile(training)

    normal_scores = -forest.score_samples(feature_matrix(calibration))
    normal_volume = volume_scores(calibration, profile)
    # Split the nominal 1% false-alarm budget between the forest and volume checks.
    baseline_cutoff = float(np.quantile(normal_scores, 0.99, method="higher"))
    forest_cutoff = float(np.quantile(normal_scores, 0.995, method="higher"))
    volume_cutoff = float(np.quantile(normal_volume, 0.995, method="higher"))

    samples = fresh_holdout()
    windows = [window for window, _ in samples]
    scenarios = [scenario for _, scenario in samples]
    scores = -forest.score_samples(feature_matrix(windows))
    deviations = volume_scores(windows, profile)
    # A ratio above one means at least one of the two cutoffs was exceeded.
    combined = np.maximum(scores / forest_cutoff, deviations / volume_cutoff)
    report = {
        "holdout_seed": HOLDOUT_SEED,
        "baseline": evaluate(scenarios, scores, baseline_cutoff),
        "traffic_aware": evaluate(scenarios, combined, 1.0),
        "forest_cutoff": forest_cutoff,
        "volume_cutoff": volume_cutoff,
        "hourly_mean_and_std": profile,
        "calibration_alerts": {
            "baseline": int((normal_scores > baseline_cutoff).sum()),
            "traffic_aware": int(((normal_scores > forest_cutoff) | (normal_volume > volume_cutoff)).sum()),
        },
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with (OUTPUT / "traffic_comparison.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow([
            "window_start", "scenario", "total_count", "expected_count", "volume_deviation",
            "forest_score", "baseline_flag", "traffic_aware_flag",
        ])
        for i, (window, scenario) in enumerate(samples):
            writer.writerow([
                window.window_start.isoformat(), scenario, window.total_count,
                profile[window.window_start.hour][0], deviations[i], scores[i],
                int(scores[i] > baseline_cutoff), int(combined[i] > 1.0),
            ])
    summary = json.dumps(report, indent=2)
    (OUTPUT / "traffic_comparison.json").write_text(summary + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "hourly_mean_and_std"}, indent=2))


if __name__ == "__main__":
    main()
