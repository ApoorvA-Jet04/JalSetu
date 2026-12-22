from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import DEFAULT_THRESHOLDS, Threshold, utc_now


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        for item in DEFAULT_THRESHOLDS:
            db.add(Threshold(**item, updated_at=utc_now()))
        db.commit()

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


def test_complaint_full_lifecycle_and_validations(client: TestClient):
    # Create complaint with past deadline -> should be Overdue.
    past_deadline = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    created = client.post(
        "/api/complaints",
        json={
            "title": "Elevated TDS at tanker",
            "description": "Observed during morning check",
            "checkpoint": "tanker",
            "reported_by": "Apoorva",
            "deadline": past_deadline,
        },
    )
    assert created.status_code == 201
    cid = created.json()["id"]
    assert created.json()["status"] == "Open"
    assert created.json()["is_overdue"] is True

    # Invalid skip: Open -> Resolved must return 422.
    skip = client.patch(
        f"/api/complaints/{cid}/status",
        json={"status": "Resolved", "note": "Skipping ahead"},
    )
    assert skip.status_code == 422
    assert "Invalid status transition" in skip.json()["detail"]

    # Open -> Assigned
    assigned = client.patch(
        f"/api/complaints/{cid}/status",
        json={"status": "Assigned", "assigned_to": "Ramesh"},
    )
    assert assigned.status_code == 200
    assert assigned.json()["status"] == "Assigned"
    assert assigned.json()["assigned_to"] == "Ramesh"

    # Assigned -> In progress
    in_prog = client.patch(
        f"/api/complaints/{cid}/status",
        json={"status": "In progress", "note": "Inspecting tanker inlet"},
    )
    assert in_prog.status_code == 200
    assert in_prog.json()["status"] == "In progress"

    # Resolved without note -> 422
    no_note = client.patch(
        f"/api/complaints/{cid}/status",
        json={"status": "Resolved"},
    )
    assert no_note.status_code == 422
    assert "note" in no_note.json()["detail"].lower()

    # Resolved with note -> 200
    resolved = client.patch(
        f"/api/complaints/{cid}/status",
        json={"status": "Resolved", "note": "Flushed tanker and cleaned filter", "performed_by": "Ramesh"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "Resolved"
    assert resolved.json()["is_overdue"] is False

    # Add manual maintenance log
    log_resp = client.post(
        f"/api/complaints/{cid}/logs",
        json={"note": "Rechecked valve seal", "performed_by": "Ramesh"},
    )
    assert log_resp.status_code == 201

    # Verified without real esp32 reading at tanker -> 422
    verify_fail = client.patch(
        f"/api/complaints/{cid}/status",
        json={"status": "Verified"},
    )
    assert verify_fail.status_code == 422
    assert "post-work" in verify_fail.json()["detail"].lower()

    # Record a real esp32 reading at tanker -> now Verified succeeds!
    r = client.post(
        "/api/readings",
        json={
            "device_id": "esp32-1",
            "checkpoint": "tanker",
            "tds_ppm": 210.0,
            "turbidity_v": 2.9,
            "temperature_c": 24.5,
            "source": "esp32",
        },
    )
    assert r.status_code == 201
    reading_id = r.json()["id"]

    verified = client.patch(
        f"/api/complaints/{cid}/status",
        json={"status": "Verified", "performed_by": "Apoorva"},
    )
    assert verified.status_code == 200
    body = verified.json()
    assert body["status"] == "Verified"
    assert body["post_work_reading_id"] == reading_id
    assert body["post_work_reading"]["id"] == reading_id
    assert len(body["logs"]) == 3


def test_complaint_from_alert_attaches_latest_reading_and_filters(client: TestClient):
    # Post a real reading high enough to trigger a RULE alert (default inspect_high=1000).
    r = client.post(
        "/api/readings",
        json={
            "device_id": "esp32-1",
            "checkpoint": "overhead_tank",
            "tds_ppm": 1200.0,
            "turbidity_v": 2.9,
            "temperature_c": 25.0,
            "source": "esp32",
        },
    )
    assert r.status_code == 201
    reading_id = r.json()["id"]

    alerts = client.get("/api/alerts")
    assert alerts.status_code == 200
    assert len(alerts.json()) >= 1
    alert_id = alerts.json()[0]["id"]

    created = client.post(
        "/api/complaints",
        json={
            "title": "Follow up on RULE alert",
            "description": "Created from alert",
            "checkpoint": "overhead_tank",
            "reported_by": "Operator",
            "source_alert_id": alert_id,
        },
    )
    assert created.status_code == 201
    assert created.json()["source_alert_id"] == alert_id
    assert created.json()["evidence_reading_id"] == reading_id

    filtered = client.get("/api/complaints?checkpoint=overhead_tank&status=Open")
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
