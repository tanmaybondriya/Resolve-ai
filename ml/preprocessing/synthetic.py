"""Reproducible synthetic payment-service events for the first offline baseline."""

from datetime import UTC, datetime, timedelta

import numpy as np

from backend.app.modules.logs.features import LogWindow, build_windows


START = datetime(2026, 1, 1, tzinfo=UTC)
MINUTES_PER_DAY = 24 * 60
SEVERITIES = ("WARNING", "ERROR", "CRITICAL", "UNKNOWN", "INFO")


def generate_windows(seed: int = 42) -> list[tuple[LogWindow, str]]:
    """Two normal training days, one normal calibration day and one mixed test day."""
    rng = np.random.default_rng(seed)
    scenarios = ["normal"] * (4 * MINUTES_PER_DAY)
    for start, scenario in (
        (120, "volume_spike"), (360, "error_burst"), (650, "warning_burst"),
        (900, "low_volume"), (1080, "error_burst"), (1320, "volume_spike"),
    ):
        index = 3 * MINUTES_PER_DAY + start
        scenarios[index:index + 10] = [scenario] * 10

    return simulate_minutes(scenarios, START, rng)


def simulate_minutes(
    scenarios: list[str], start_time: datetime, rng: np.random.Generator
) -> list[tuple[LogWindow, str]]:
    """Simulate a minute-aligned scenario schedule using the API's feature builder."""
    def events():
        for minute, scenario in enumerate(scenarios):
            # Daily traffic variation and ordinary minute-to-minute noise.
            baseline = 100 + 35 * np.sin(2 * np.pi * (minute - 360) / MINUTES_PER_DAY)
            multiplier = {"volume_spike": 3.0, "low_volume": 0.2}.get(scenario, 1.0)
            volume = max(1, rng.poisson(baseline * multiplier))
            warning = 0.25 if scenario == "warning_burst" else 0.04
            error = 0.20 if scenario == "error_burst" else 0.008
            critical = 0.02 if scenario == "error_burst" else 0.002
            probabilities = [warning, error, critical, 0.003]
            counts = rng.multinomial(volume, [*probabilities, 1 - sum(probabilities)])
            timestamp = start_time + timedelta(minutes=minute)
            for severity, count in zip(SEVERITIES, counts, strict=True):
                for _ in range(count):
                    yield timestamp, severity

    return list(zip(build_windows(events()), scenarios, strict=True))
