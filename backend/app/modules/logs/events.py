from collections.abc import Iterable, Iterator
from datetime import UTC, timedelta

from .schemas import AnomalyEvent, AnomalyWindow


def group_events(windows: Iterable[AnomalyWindow]) -> Iterator[AnomalyEvent]:
    """Combine consecutive flagged UTC minutes, retaining the first peak on ties."""
    current = None
    for window in windows:
        start = window.window_start.astimezone(UTC)
        if current is not None and (not window.flagged or start != current.end_exclusive):
            yield current
            current = None
        if not window.flagged:
            continue

        end = start + timedelta(minutes=1)
        if current is None:
            current = AnomalyEvent(
                start=start,
                end_exclusive=end,
                duration_minutes=1,
                total_count=window.total_count,
                peak_minute=start,
                peak_score_ratio=window.score_ratio,
                triggers=sorted(set(window.triggers)),
            )
            continue

        current.end_exclusive = end
        current.duration_minutes += 1
        current.total_count += window.total_count
        current.triggers = sorted(set(current.triggers).union(window.triggers))
        if window.score_ratio > current.peak_score_ratio:
            current.peak_minute = start
            current.peak_score_ratio = window.score_ratio
    if current is not None:
        yield current
