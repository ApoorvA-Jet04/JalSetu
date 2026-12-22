"""Tests for RULE alerts, STATISTICAL Z-score, cooldown, and AI status.

All synthetic readings live strictly inside these tests (in-memory SQLite)
and are never stored in backend/jalsetu.db.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import DEFAULT_THRESHOLDS, Reading, Threshold, utc_now
from app.services.alerts import (
    evaluate_rule_alerts,
    evaluate_statistical_alerts,
    save_alert_with_cooldown,
)


def _make_thresholds() -> dict[str, Threshold]:
    return {
        item["parameter"]: Threshold(**item, updated_at=utc_now())
        for item in DEFAULT_THRESHOLDS
    }


def _make_reading(
    rid: int,
    *,
    tds_ppm: float = 200.0,
    turbidity_v: float = 3.0,
    temperature_c: float = 25.0,
    source: str = "esp32",
    checkpoint: str = "water_source",
) -> Reading:
    return Reading(
        id=rid,
        device_id="test-esp32",
        checkpoint=checkpoint,
        tds_ppm=tds_ppm,
        turbidity_v=turbidity_v,
        temperature_c=temperature_c,
        source=source,
        recorded_at=utc_now(),
    )


def test_rule_alerts_watch_and_inspect():
    thresholds = _make_thresholds()

    normal = _make_reading(1, tds_ppm=200.0, turbidity_v=3.0, temperature_c=25.0)
    assert evaluate_rule_alerts(normal, thresholds) == []

    watch = _make_reading(2, tds_ppm=600.0, turbidity_v=3.0, temperature_c=25.0)
    watch_alerts = evaluate_rule_alerts(watch, thresholds)
    assert len(watch_alerts) == 1
    assert watch_alerts[0]["type"] == "RULE"
    assert watch_alerts[0]["severity"] == "watch"

    inspect = _make_reading(3, tds_ppm=1200.0, turbidity_v=1.0, temperature_c=50.0)
    inspect_alerts = evaluate_rule_alerts(inspect, thresholds)
    assert len(inspect_alerts) == 3
    assert all(a["type"] == "RULE" and a["severity"] == "inspect" for a in inspect_alerts)
    assert all("safe" not in a["message"].lower() for a in inspect_alerts)


def test_statistical_zscore_needs_20_readings():
    history = [_make_reading(i, tds_ppm=200.0 + (i % 3)) for i in range(1, 20)]
    outlier = _make_reading(99, tds_ppm=900.0)
    assert evaluate_statistical_alerts(outlier, history) == []


def test_statistical_zscore_handles_zero_deviation():
    # All 30 baseline readings identical -> std == 0 -> must not crash or raise ZeroDivisionError.
    history = [_make_reading(i, tds_ppm=200.0, turbidity_v=3.0, temperature_c=25.0) for i in range(1, 31)]
    candidate = _make_reading(99, tds_ppm=500.0, turbidity_v=3.0, temperature_c=25.0)
    assert evaluate_statistical_alerts(candidate, history) == []


def test_statistical_zscore_detects_outlier():
    # 25 realistic synthetic readings with slight variation around 200 ppm.
    history = [
        _make_reading(i, tds_ppm=200.0 + (1.0 if i % 2 == 0 else -1.0))
        for i in range(1, 26)
    ]
    outlier = _make_reading(99, tds_ppm=260.0)
    alerts = evaluate_statistical_alerts(outlier, history)
    assert len(alerts) == 1
    assert alerts[0]["type"] == "STATISTICAL"
    assert alerts[0]["severity"] == "inspect"
    assert "Z-score" in alerts[0]["message"]


def test_alert_cooldown_and_ai_untrained_status():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    with TestingSessionLocal() as db:
        t0 = datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc)
        first = save_alert_with_cooldown(
            db,
            alert_type="RULE",
            severity="watch",
            checkpoint="water_source",
            message="TDS in watch range",
            reading_id=None,
            now=t0,
        )
        db.commit()
        assert first is not None

        # 5 minutes later -> suppressed by 10-minute cooldown.
        dup = save_alert_with_cooldown(
            db,
            alert_type="RULE",
            severity="watch",
            checkpoint="water_source",
            message="TDS in watch range",
            reading_id=None,
            now=t0 + timedelta(minutes=5),
        )
        assert dup is None

        # 11 minutes later -> allowed again.
        after = save_alert_with_cooldown(
            db,
            alert_type="RULE",
            severity="watch",
            checkpoint="water_source",
            message="TDS in watch range",
            reading_id=None,
            now=t0 + timedelta(minutes=11),
        )
        db.commit()
        assert after is not None

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            status_resp = client.get("/api/ai/status")
            assert status_resp.status_code == 200
            status_body = status_resp.json()
            assert status_body["min_readings"] == 200
            assert (
                status_body["checkpoints"][0]["message"]
                == "AI model not trained yet (0 of 200 real readings)"
            )

            train_resp = client.post("/api/ai/train")
            assert train_resp.status_code == 200
            assert all(not r["trained"] for r in train_resp.json()["results"])
    finally:
        app.dependency_overrides.clear()
