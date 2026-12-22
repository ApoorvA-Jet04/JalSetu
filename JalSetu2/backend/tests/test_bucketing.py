from datetime import datetime, timedelta, timezone

from app.models import Reading
from app.services.bucketing import bucket_readings


def test_bucket_readings_caps_at_max_points():
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=1)

    # Create 1,200 readings spaced 3 seconds apart across 1 hour.
    readings = [
        Reading(
            id=i,
            device_id="esp32-1",
            checkpoint="water_source",
            tds_ppm=200.0 + (i % 10),
            turbidity_v=2.5,
            temperature_c=24.0,
            source="esp32",
            recorded_at=start + timedelta(seconds=i * 3),
        )
        for i in range(1200)
    ]

    bucket_seconds, points = bucket_readings(readings, start, now, max_points=500)
    assert bucket_seconds >= 8
    assert 0 < len(points) <= 500
    assert sum(p["count"] for p in points) == 1200
    assert all(not p["has_test"] for p in points)


def test_bucket_readings_averages_values_and_flags_test_source():
    start = datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc)
    end = start + timedelta(hours=1)

    readings = [
        Reading(
            id=1,
            device_id="esp32-1",
            checkpoint="tanker",
            tds_ppm=100.0,
            turbidity_v=2.0,
            temperature_c=20.0,
            source="esp32",
            recorded_at=start + timedelta(seconds=1),
        ),
        Reading(
            id=2,
            device_id="test-1",
            checkpoint="tanker",
            tds_ppm=300.0,
            turbidity_v=4.0,
            temperature_c=26.0,
            source="test",
            recorded_at=start + timedelta(seconds=2),
        ),
    ]

    _bucket_seconds, points = bucket_readings(readings, start, end, max_points=500)
    assert len(points) == 1
    assert points[0]["tds_ppm"] == 200.0
    assert points[0]["turbidity_v"] == 3.0
    assert points[0]["temperature_c"] == 23.0
    assert points[0]["count"] == 2
    assert points[0]["has_test"] is True
