from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import groupby


@dataclass(frozen=True)
class LogWindow:
    window_start: datetime
    total_count: int
    warning_count: int
    error_count: int
    critical_count: int
    unknown_count: int
    error_rate: float


def minute_start(entry: tuple[datetime, str]) -> datetime:
    timestamp, _ = entry
    if timestamp.tzinfo is None:
        raise ValueError("Expected a timezone-aware normalized timestamp")
    return timestamp.astimezone(UTC).replace(second=0, microsecond=0)


def build_windows(entries: Iterable[tuple[datetime, str]]) -> Iterator[LogWindow]:
    """Group timestamp-ordered, normalized events into observed UTC minutes."""
    previous = None
    for start, group in groupby(entries, key=minute_start):
        if previous is not None and start < previous:
            raise ValueError("Entries must be ordered by timestamp")
        previous = start
        counts = Counter(severity for _, severity in group)
        total = counts.total()
        yield LogWindow(
            window_start=start,
            total_count=total,
            warning_count=counts["WARNING"],
            error_count=counts["ERROR"],
            critical_count=counts["CRITICAL"],
            unknown_count=counts["UNKNOWN"],
            error_rate=(counts["ERROR"] + counts["CRITICAL"]) / total,
        )
