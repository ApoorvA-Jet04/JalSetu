"""Helpers to average readings into time buckets for charting."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import math

from app.models import Reading

RANGE_DURATIONS: dict[str, timedelta] = {
    "1h": timedelta(hours=1),
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
}


def compute_bucket_seconds(window_seconds: float, max_points: int) -> int:
    """Choose a bucket width in seconds so the window has at most max_points buckets."""
    safe_window = max(1.0, window_seconds)
    safe_max = max(1, max_points)
    return max(1, math.ceil(safe_window / safe_max))


def bucket_readings(
    readings: list[Reading],
    window_start: datetime,
    window_end: datetime,
    max_points: int = 500,
) -> tuple[int, list[dict]]:
    """Group readings into evenly spaced time buckets and return (bucket_seconds, points).

    Points are sorted oldest-first for direct use in line charts.
    """
    window_seconds = (window_end - window_start).total_seconds()
    bucket_seconds = compute_bucket_seconds(window_seconds, max_points)

    if not readings:
        return bucket_seconds, []

    grouped: dict[int, list[Reading]] = defaultdict(list)
    for reading in readings:
        ts = reading.recorded_at
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        epoch = ts.timestamp()
        bucket_epoch = int(epoch // bucket_seconds) * bucket_seconds
        grouped[bucket_epoch].append(reading)

    points: list[dict] = []
    for bucket_epoch in sorted(grouped.keys()):
        items = grouped[bucket_epoch]
        count = len(items)
        points.append(
            {
                "timestamp": datetime.fromtimestamp(bucket_epoch, tz=timezone.utc),
                "tds_ppm": round(sum(r.tds_ppm for r in items) / count, 2),
                "turbidity_v": round(sum(r.turbidity_v for r in items) / count, 3),
                "temperature_c": round(sum(r.temperature_c for r in items) / count, 2),
                "count": count,
                "has_test": any(r.source != "esp32" for r in items),
            }
        )

    return bucket_seconds, points
