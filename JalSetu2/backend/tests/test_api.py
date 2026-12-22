from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


@pytest.fixture()
def client():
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

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_health_reports_database_and_count(client: TestClient):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database"] == "ok"
    assert data["reading_count"] == 0

    post = client.post(
        "/api/readings",
        json={
            "device_id": "esp32-1",
            "checkpoint": "water_source",
            "tds_ppm": 210,
            "turbidity_v": 2.9,
            "temperature_c": 24.0,
        },
    )
    assert post.status_code == 201

    resp2 = client.get("/api/health")
    assert resp2.status_code == 200
    assert resp2.json()["reading_count"] == 1


def test_valid_reading_uses_server_utc_and_default_source(client: TestClient):
    resp = client.post(
        "/api/readings",
        json={
            "device_id": "esp32-1",
            "checkpoint": "overhead_tank",
            "tds_ppm": 300.5,
            "turbidity_v": 3.1,
            "turbidity_ntu": 2.4,
            "temperature_c": 26.2,
            "recorded_at": "1999-01-01T00:00:00Z",  # must be ignored
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["source"] == "esp32"
    assert body["checkpoint"] == "overhead_tank"
    assert body["turbidity_ntu"] == 2.4
    recorded_year = datetime.fromisoformat(body["recorded_at"].replace("Z", "+00:00")).year
    assert recorded_year >= 2026


@pytest.mark.parametrize(
    "bad_payload, expected_fragment",
    [
        (
            {
                "device_id": "esp32-1",
                "checkpoint": "tanker",
                "tds_ppm": 5500,
                "turbidity_v": 2.0,
                "temperature_c": 25.0,
            },
            "tds_ppm must be between 0 and 5000",
        ),
        (
            {
                "device_id": "esp32-1",
                "checkpoint": "tanker",
                "tds_ppm": 150,
                "turbidity_v": 5.5,
                "temperature_c": 25.0,
            },
            "turbidity_v must be between 0 and 5",
        ),
        (
            {
                "device_id": "esp32-1",
                "checkpoint": "tanker",
                "tds_ppm": 150,
                "turbidity_v": 2.0,
                "temperature_c": -127,
            },
            "-127",
        ),
        (
            {
                "device_id": "esp32-1",
                "checkpoint": "tanker",
                "tds_ppm": 150,
                "turbidity_v": 2.0,
                "temperature_c": "NaN",
            },
            "finite number",
        ),
        (
            {
                "device_id": "esp32-1",
                "checkpoint": "tanker",
                "tds_ppm": 150,
                "turbidity_v": 2.0,
                "temperature_c": 90.0,
            },
            "temperature_c must be between -10 and 85",
        ),
    ],
)
def test_invalid_readings_rejected_with_422(
    client: TestClient, bad_payload: dict, expected_fragment: str
):
    resp = client.post("/api/readings", json=bad_payload)
    assert resp.status_code == 422
    assert expected_fragment in resp.text


def test_raw_nan_json_rejected_with_422(client: TestClient):
    raw = (
        '{"device_id":"esp32-1","checkpoint":"tanker",'
        '"tds_ppm":NaN,"turbidity_v":2.0,"temperature_c":25.0}'
    )
    resp = client.post(
        "/api/readings",
        content=raw,
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 422


def test_missing_checkpoint_uses_active_or_rejects(client: TestClient):
    # Unknown device without checkpoint -> rejected with clear 422 message.
    resp = client.post(
        "/api/readings",
        json={
            "device_id": "esp32-new",
            "tds_ppm": 180,
            "turbidity_v": 2.5,
            "temperature_c": 24.0,
        },
    )
    assert resp.status_code == 422
    assert "active_checkpoint" in resp.json()["detail"]

    # Configure device checkpoint via PUT.
    put = client.put(
        "/api/devices/esp32-new/checkpoint",
        json={"active_checkpoint": "underground_sump"},
    )
    assert put.status_code == 200
    assert put.json()["active_checkpoint"] == "underground_sump"
    assert put.json()["last_seen_at"] is None

    # GET returns configured checkpoint.
    get_dev = client.get("/api/devices/esp32-new/checkpoint")
    assert get_dev.status_code == 200
    assert get_dev.json()["active_checkpoint"] == "underground_sump"

    # Now POST without checkpoint succeeds and uses underground_sump.
    ok = client.post(
        "/api/readings",
        json={
            "device_id": "esp32-new",
            "tds_ppm": 180,
            "turbidity_v": 2.5,
            "temperature_c": 24.0,
        },
    )
    assert ok.status_code == 201
    assert ok.json()["checkpoint"] == "underground_sump"


def test_history_filter_and_latest_exclude_test_data(client: TestClient):
    # One real esp32 reading, one test reading, one simulated reading.
    client.post(
        "/api/readings",
        json={
            "device_id": "esp32-real",
            "checkpoint": "water_source",
            "tds_ppm": 200,
            "turbidity_v": 3.0,
            "temperature_c": 25.0,
            "source": "esp32",
        },
    )
    client.post(
        "/api/readings",
        json={
            "device_id": "test-dev",
            "checkpoint": "water_source",
            "tds_ppm": 999,
            "turbidity_v": 1.0,
            "temperature_c": 22.0,
            "source": "test",
        },
    )
    client.post(
        "/api/readings",
        json={
            "device_id": "sim-dev",
            "checkpoint": "building_outlet",
            "tds_ppm": 350,
            "turbidity_v": 2.2,
            "temperature_c": 27.0,
            "source": "simulated",
        },
    )

    # Latest only returns esp32 readings and real devices.
    latest = client.get("/api/readings/latest")
    assert latest.status_code == 200
    latest_data = latest.json()
    assert latest_data["checkpoints"]["water_source"]["source"] == "esp32"
    assert latest_data["checkpoints"]["water_source"]["tds_ppm"] == 200
    assert latest_data["checkpoints"]["building_outlet"] is None
    assert [d["device_id"] for d in latest_data["devices"]] == ["esp32-real"]
    assert latest_data["devices"][0]["last_seen_at"] is not None

    # Default history (include_test=false) excludes test and simulated.
    h_default = client.get("/api/readings/history?checkpoint=water_source")
    assert h_default.status_code == 200
    assert len(h_default.json()) == 1
    assert h_default.json()[0]["source"] == "esp32"

    # include_test=true includes test readings for that checkpoint.
    h_with_test = client.get(
        "/api/readings/history?checkpoint=water_source&include_test=true&limit=10"
    )
    assert h_with_test.status_code == 200
    assert len(h_with_test.json()) == 2

    # limit works.
    h_limit = client.get("/api/readings/history?include_test=true&limit=1")
    assert h_limit.status_code == 200
    assert len(h_limit.json()) == 1

    # from/to time window works.
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    h_future = client.get(
        "/api/readings/history",
        params={"from": future, "include_test": "true"},
    )
    assert h_future.status_code == 200
    assert h_future.json() == []


def test_source_query_param_on_latest_and_history(client: TestClient):
    client.post(
        "/api/readings",
        json={
            "device_id": "esp32-real",
            "checkpoint": "water_source",
            "tds_ppm": 200,
            "turbidity_v": 3.0,
            "temperature_c": 25.0,
            "source": "esp32",
        },
    )
    client.post(
        "/api/readings",
        json={
            "device_id": "test-dev",
            "checkpoint": "water_source",
            "tds_ppm": 450,
            "turbidity_v": 1.8,
            "temperature_c": 23.0,
            "source": "test",
        },
    )
    client.post(
        "/api/readings",
        json={
            "device_id": "sim-dev",
            "checkpoint": "building_outlet",
            "tds_ppm": 350,
            "turbidity_v": 2.2,
            "temperature_c": 27.0,
            "source": "simulated",
        },
    )

    latest_test = client.get("/api/readings/latest?source=test")
    assert latest_test.status_code == 200
    assert latest_test.json()["checkpoints"]["water_source"]["source"] == "test"
    assert latest_test.json()["checkpoints"]["water_source"]["tds_ppm"] == 450
    # Device list still shows only real esp32 device.
    assert [d["device_id"] for d in latest_test.json()["devices"]] == ["esp32-real"]

    latest_sim = client.get("/api/readings/latest?source=simulated")
    assert latest_sim.status_code == 200
    assert latest_sim.json()["checkpoints"]["building_outlet"]["source"] == "simulated"
    assert latest_sim.json()["checkpoints"]["water_source"] is None

    history_test = client.get("/api/readings/history?source=test")
    assert history_test.status_code == 200
    assert len(history_test.json()) == 1
    assert history_test.json()[0]["source"] == "test"

    history_sim = client.get("/api/readings/history?source=simulated")
    assert history_sim.status_code == 200
    assert len(history_sim.json()) == 1
    assert history_sim.json()[0]["source"] == "simulated"

    invalid_source = client.get("/api/readings/latest?source=bogus")
    assert invalid_source.status_code == 422


def test_series_endpoint_filters_test_data(client: TestClient):
    client.post(
        "/api/readings",
        json={
            "device_id": "esp32-real",
            "checkpoint": "water_source",
            "tds_ppm": 200,
            "turbidity_v": 3.0,
            "temperature_c": 25.0,
            "source": "esp32",
        },
    )
    client.post(
        "/api/readings",
        json={
            "device_id": "test-dev",
            "checkpoint": "water_source",
            "tds_ppm": 600,
            "turbidity_v": 1.2,
            "temperature_c": 21.0,
            "source": "test",
        },
    )

    resp_default = client.get("/api/readings/series?checkpoint=water_source&range=1h")
    assert resp_default.status_code == 200
    body_default = resp_default.json()
    assert body_default["total_readings"] == 1
    assert len(body_default["points"]) == 1
    assert body_default["points"][0]["tds_ppm"] == 200.0
    assert body_default["points"][0]["has_test"] is False

    resp_with_test = client.get(
        "/api/readings/series?checkpoint=water_source&range=1h&include_test=true"
    )
    assert resp_with_test.status_code == 200
    body_with_test = resp_with_test.json()
    assert body_with_test["total_readings"] == 2
    assert len(body_with_test["points"]) <= 500
    assert body_with_test["points"][0]["has_test"] is True


def test_thresholds_get_update_validate_and_reset(client: TestClient):
    res = client.get("/api/thresholds")
    assert res.status_code == 200
    items = res.json()
    assert [t["parameter"] for t in items] == ["tds_ppm", "turbidity_v", "temperature_c"]
    assert all(
        t["label"] == "placeholder: verify against IS 10500 and your sensor calibration"
        for t in items
    )

    # Update tds_ppm
    upd = client.put(
        "/api/thresholds",
        json=[
            {
                "parameter": "tds_ppm",
                "watch_low": None,
                "watch_high": 400.0,
                "inspect_low": None,
                "inspect_high": 800.0,
            }
        ],
    )
    assert upd.status_code == 200
    tds = next(t for t in upd.json() if t["parameter"] == "tds_ppm")
    assert tds["watch_high"] == 400.0
    assert tds["inspect_high"] == 800.0

    # Invalid ordering (watch_high > inspect_high) -> 422
    bad = client.put(
        "/api/thresholds",
        json=[
            {
                "parameter": "tds_ppm",
                "watch_low": None,
                "watch_high": 900.0,
                "inspect_low": None,
                "inspect_high": 500.0,
            }
        ],
    )
    assert bad.status_code == 422

    # Reset back to defaults
    rst = client.post("/api/thresholds/reset")
    assert rst.status_code == 200
    tds_reset = next(t for t in rst.json() if t["parameter"] == "tds_ppm")
    assert tds_reset["watch_high"] == 500.0
    assert tds_reset["inspect_high"] == 1000.0


def test_passport_journey_and_largest_tds_change(client: TestClient):
    # Empty state first
    empty = client.get("/api/passport")
    assert empty.status_code == 200
    empty_body = empty.json()
    assert [c["checkpoint"] for c in empty_body["journey"]] == [
        "water_source",
        "tanker",
        "underground_sump",
        "overhead_tank",
        "building_outlet",
    ]
    assert empty_body["largest_tds_change"] is None

    # Add consecutive readings across 3 checkpoints
    client.post(
        "/api/readings",
        json={
            "device_id": "esp32-1",
            "checkpoint": "water_source",
            "tds_ppm": 200.0,
            "turbidity_v": 2.9,
            "temperature_c": 24.0,
        },
    )
    client.post(
        "/api/readings",
        json={
            "device_id": "esp32-1",
            "checkpoint": "tanker",
            "tds_ppm": 450.0,
            "turbidity_v": 2.3,
            "temperature_c": 26.0,
        },
    )
    client.post(
        "/api/readings",
        json={
            "device_id": "esp32-1",
            "checkpoint": "underground_sump",
            "tds_ppm": 420.0,
            "turbidity_v": 2.5,
            "temperature_c": 25.0,
        },
    )

    resp = client.get("/api/passport")
    assert resp.status_code == 200
    body = resp.json()
    change = body["largest_tds_change"]
    assert change is not None
    assert change["from_checkpoint"] == "water_source"
    assert change["to_checkpoint"] == "tanker"
    assert change["delta_tds_ppm"] == 250.0
    assert change["from_recorded_at"] is not None
    assert change["to_recorded_at"] is not None
    assert (
        change["message"]
        == "Significant variation between Water Source and Tanker; inspect and repeat the reading"
    )
    # Hourly averages populated for water_source
    assert len(body["journey"][0]["hourly_averages"]) == 1
    assert body["journey"][0]["hourly_averages"][0]["tds_ppm"] == 200.0
