from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import DEFAULT_THRESHOLDS, Reading, Threshold, utc_now


@pytest.fixture()
def db_session_factory():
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


def test_ai_insights_empty_database(client: TestClient):
    resp = client.get("/api/ai/insights")
    assert resp.status_code == 200
    data = resp.json()
    assert data["overall_status"] == "No Data"
    assert data["overall_risk_score"] is None
    assert data["overall_risk_category"] == "No Data"
    assert data["checkpoints_with_data"] == 0
    assert len(data["checkpoints"]) == 5
    assert data["detected_issues"] == []
    assert data["deterioration"] == []


def test_ai_insights_ignores_test_and_simulated(client: TestClient, db_session_factory):
    with db_session_factory() as db:
        db.add(
            Reading(
                device_id="sim-1",
                checkpoint="water_source",
                tds_ppm=1800.0,
                turbidity_v=0.8,
                temperature_c=50.0,
                source="simulated",
                recorded_at=datetime.now(timezone.utc),
            )
        )
        db.commit()

    resp = client.get("/api/ai/insights")
    assert resp.status_code == 200
    data = resp.json()
    assert data["overall_status"] == "No Data"
    assert data["overall_risk_score"] is None
    assert data["overall_risk_category"] == "No Data"
    assert data["checkpoints_with_data"] == 0


def test_ai_insights_detects_issue_and_deterioration_without_trained_model(
    client: TestClient, db_session_factory
):
    now = datetime.now(timezone.utc)
    with db_session_factory() as db:
        db.add_all(
            [
                Reading(
                    device_id="esp32-1",
                    checkpoint="water_source",
                    tds_ppm=220.0,
                    turbidity_v=3.2,
                    temperature_c=24.0,
                    source="esp32",
                    recorded_at=now,
                ),
                Reading(
                    device_id="esp32-1",
                    checkpoint="tanker",
                    tds_ppm=620.0,
                    turbidity_v=2.1,
                    temperature_c=25.0,
                    source="esp32",
                    recorded_at=now,
                ),
            ]
        )
        db.commit()

    resp = client.get("/api/ai/insights")
    assert resp.status_code == 200
    data = resp.json()
    assert data["overall_status"] == "Watch"
    assert data["overall_risk_score"] is not None
    assert 20 <= data["overall_risk_score"] <= 100
    assert data["overall_risk_checkpoint"] == "tanker"
    assert "scoring_methodology" in data
    assert data["ai_models_trained"] == 0
    assert data["checkpoints_with_data"] == 2
    assert len(data["detected_issues"]) >= 1
    issue = data["detected_issues"][0]
    assert issue["what_happened"]
    assert issue["possible_causes"]
    assert issue["recommended_action"]
    assert len(data["deterioration"]) >= 1
    assert data["deterioration"][0]["from_checkpoint"] == "water_source"
    assert data["deterioration"][0]["to_checkpoint"] == "tanker"
