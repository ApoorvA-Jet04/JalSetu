from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Device, FirebaseSync, Reading
from app.services import firebase_sync


@pytest.fixture()
def db_session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    return TestingSessionLocal


@pytest.fixture()
def client(db_session_factory):
    def override_get_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_post_esp32_reading_writes_to_firebase_and_tracks_sync(
    client: TestClient, db_session_factory, monkeypatch
):
    fake_store: dict[str, dict] = {}

    def fake_get_ref(path: str):
        ref = MagicMock()
        ref.set.side_effect = lambda payload: fake_store.__setitem__(path, payload)
        return ref

    monkeypatch.setattr(firebase_sync, "get_firebase_reference", fake_get_ref)

    resp = client.post(
        "/api/readings",
        json={
            "device_id": "esp32-1",
            "checkpoint": "water_source",
            "tds_ppm": 240.5,
            "turbidity_v": 2.8,
            "turbidity_ntu": 3.2,
            "temperature_c": 25.4,
            "source": "esp32",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    reading_id = body["id"]

    expected_path = f"devices/esp32-1/readings/reading_{reading_id}"
    assert expected_path in fake_store
    payload = fake_store[expected_path]
    assert payload["device_id"] == "esp32-1"
    assert payload["checkpoint"] == "water_source"
    assert payload["tds_ppm"] == 240.5
    assert payload["turbidity_v"] == 2.8
    assert payload["turbidity_ntu"] == 3.2
    assert payload["temperature_c"] == 25.4
    assert payload["source"] == "esp32"
    assert datetime.fromisoformat(payload["recorded_at"]).tzinfo is not None

    with db_session_factory() as db:
        assert db.get(Reading, reading_id) is not None
        device = db.get(Device, "esp32-1")
        assert device is not None
        assert device.last_seen_at is not None
        sync_row = db.get(FirebaseSync, f"esp32-1_reading_{reading_id}")
        assert sync_row is not None
        assert sync_row.reading_id == reading_id


def test_turbidity_ntu_omitted_when_none(client: TestClient, monkeypatch):
    fake_store: dict[str, dict] = {}

    def fake_get_ref(path: str):
        ref = MagicMock()
        ref.set.side_effect = lambda payload: fake_store.__setitem__(path, payload)
        return ref

    monkeypatch.setattr(firebase_sync, "get_firebase_reference", fake_get_ref)

    resp = client.post(
        "/api/readings",
        json={
            "device_id": "esp32-2",
            "checkpoint": "tanker",
            "tds_ppm": 310.0,
            "turbidity_v": 2.1,
            "temperature_c": 26.0,
            "source": "esp32",
        },
    )
    assert resp.status_code == 201
    expected_path = f"devices/esp32-2/readings/reading_{resp.json()['id']}"
    assert "turbidity_ntu" not in fake_store[expected_path]


@pytest.mark.parametrize("non_esp_source", ["test", "simulated"])
def test_non_esp32_readings_are_not_uploaded_to_firebase(
    client: TestClient, monkeypatch, non_esp_source: str
):
    mock_get_ref = MagicMock()
    monkeypatch.setattr(firebase_sync, "get_firebase_reference", mock_get_ref)

    resp = client.post(
        "/api/readings",
        json={
            "device_id": "sim-1",
            "checkpoint": "water_source",
            "tds_ppm": 180.0,
            "turbidity_v": 3.0,
            "temperature_c": 24.0,
            "source": non_esp_source,
        },
    )
    assert resp.status_code == 201
    mock_get_ref.assert_not_called()


def test_firebase_outage_keeps_sqlite_reading_and_retries_on_sync(
    client: TestClient, db_session_factory, monkeypatch
):
    # Simulate Firebase outage during POST /api/readings
    def failing_get_ref(_path: str):
        raise ConnectionError("Firebase temporarily unreachable")

    monkeypatch.setattr(firebase_sync, "get_firebase_reference", failing_get_ref)

    resp = client.post(
        "/api/readings",
        json={
            "device_id": "esp32-1",
            "checkpoint": "overhead_tank",
            "tds_ppm": 275.0,
            "turbidity_v": 2.7,
            "temperature_c": 27.1,
            "source": "esp32",
        },
    )
    assert resp.status_code == 201
    reading_id = resp.json()["id"]

    # Reading is safely in SQLite, not yet in FirebaseSync.
    with db_session_factory() as db:
        assert db.get(Reading, reading_id) is not None
        assert db.get(FirebaseSync, f"esp32-1_reading_{reading_id}") is None

    # Restore Firebase and run sync -> should retry push with zero duplicates.
    fake_store: dict[str, dict] = {}

    def restored_get_ref(path: str):
        ref = MagicMock()
        ref.set.side_effect = lambda payload: fake_store.__setitem__(path, payload)
        return ref

    monkeypatch.setattr(firebase_sync, "get_firebase_reference", restored_get_ref)
    monkeypatch.setattr(
        firebase_sync,
        "get_firebase_data",
        lambda _path="devices": {
            "esp32-1": {
                "readings": {
                    f"reading_{reading_id}": fake_store.get(
                        f"devices/esp32-1/readings/reading_{reading_id}", {}
                    )
                }
            }
        },
    )

    sync_resp = client.post("/api/readings/sync-firebase")
    assert sync_resp.status_code == 200
    sync_data = sync_resp.json()
    assert sync_data["pushed"] == 1
    assert sync_data["push_failed"] == 0
    assert sync_data["synced"] == 0
    assert sync_data["skipped"] == 1

    with db_session_factory() as db:
        rows = list(db.scalars(select(Reading)).all())
        assert len(rows) == 1
        assert db.get(FirebaseSync, f"esp32-1_reading_{reading_id}") is not None


def test_sync_prevents_duplicates_and_skips_test_simulated(
    client: TestClient, db_session_factory, monkeypatch
):
    monkeypatch.setattr(
        firebase_sync,
        "get_firebase_data",
        lambda _path="devices": {
            "esp32-1": {
                "readings": {
                    "-Nabc123": {
                        "device_id": "esp32-1",
                        "checkpoint": "water_source",
                        "tds_ppm": 220.0,
                        "turbidity_v": 3.0,
                        "temperature_c": 24.5,
                        "source": "esp32",
                        "recorded_at": "2026-12-22T12:00:00+00:00",
                    },
                    "-Ntest999": {
                        "device_id": "esp32-1",
                        "checkpoint": "water_source",
                        "tds_ppm": 100.0,
                        "turbidity_v": 4.0,
                        "temperature_c": 20.0,
                        "source": "test",
                        "recorded_at": "2026-12-22T12:01:00+00:00",
                    },
                    "-Nsim888": {
                        "device_id": "esp32-1",
                        "checkpoint": "water_source",
                        "tds_ppm": 150.0,
                        "turbidity_v": 3.5,
                        "temperature_c": 22.0,
                        "source": "simulated",
                        "recorded_at": "2026-12-22T12:02:00+00:00",
                    },
                }
            }
        },
    )

    first = client.post("/api/readings/sync-firebase")
    assert first.status_code == 200
    assert first.json()["synced"] == 1
    assert first.json()["skipped"] == 2

    second = client.post("/api/readings/sync-firebase")
    assert second.status_code == 200
    assert second.json()["synced"] == 0
    assert second.json()["skipped"] == 3

    with db_session_factory() as db:
        rows = list(db.scalars(select(Reading)).all())
        assert len(rows) == 1
        assert rows[0].recorded_at.replace(tzinfo=timezone.utc) == datetime(
            2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc
        )


def test_idempotent_push_uses_same_key_on_retry(db_session_factory, monkeypatch):
    calls: list[tuple[str, dict]] = []

    def fake_get_ref(path: str):
        ref = MagicMock()
        ref.set.side_effect = lambda payload: calls.append((path, payload))
        return ref

    monkeypatch.setattr(firebase_sync, "get_firebase_reference", fake_get_ref)

    with db_session_factory() as db:
        reading = Reading(
            device_id="esp32-1",
            checkpoint="building_outlet",
            tds_ppm=190.0,
            turbidity_v=3.2,
            temperature_c=23.8,
            source="esp32",
            recorded_at=datetime.now(timezone.utc),
        )
        db.add(reading)
        db.commit()
        db.refresh(reading)

        assert firebase_sync.push_reading_to_firebase(db, reading) is True
        assert firebase_sync.push_reading_to_firebase(db, reading) is True
        assert len(calls) == 1
        assert calls[0][0] == f"devices/esp32-1/readings/reading_{reading.id}"
