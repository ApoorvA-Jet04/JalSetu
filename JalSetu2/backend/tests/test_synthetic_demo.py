import csv
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

SYNTHETIC_DIR = Path(__file__).resolve().parents[2] / "data" / "synthetic"
EXPECTED_CHECKPOINTS = {
    "water_source",
    "tanker",
    "underground_sump",
    "overhead_tank",
    "building_outlet",
}
EXPECTED_SCENARIOS = {
    "normal",
    "gradual_deterioration",
    "sudden_deterioration",
    "recovery",
    "sensor_failure",
    "checkpoint_comparison",
}


def test_synthetic_files_exist_and_csv_matches_json():
    required_files = (
        "synthetic_water_quality_30days.csv",
        "synthetic_water_quality_30days.json",
        "checkpoint_summary.csv",
        "scenario_metadata.json",
        "synthetic_dataset_documentation.md",
        "README.md",
    )
    for name in required_files:
        assert (SYNTHETIC_DIR / name).exists(), f"Missing {name}"

    with (SYNTHETIC_DIR / "synthetic_water_quality_30days.json").open(encoding="utf-8") as fh:
        json_rows = json.load(fh)
    with (SYNTHETIC_DIR / "synthetic_water_quality_30days.csv").open(encoding="utf-8") as fh:
        csv_rows = list(csv.DictReader(fh))

    assert len(json_rows) == len(csv_rows)
    assert len(json_rows) > 1500
    assert all(r["source"] == "simulated" for r in json_rows)
    assert all(r["source"] == "simulated" for r in csv_rows)
    assert all(r["turbidity_ntu"] is None for r in json_rows)
    assert {r["checkpoint"] for r in json_rows} == EXPECTED_CHECKPOINTS
    assert {r["scenario"] for r in json_rows} == EXPECTED_SCENARIOS


def test_demo_api_endpoints_and_isolation():
    client = TestClient(app)

    r_sum = client.get("/api/demo/summary")
    assert r_sum.status_code == 200
    sum_data = r_sum.json()
    assert sum_data["mode"] == "DEMO"
    assert sum_data["source"] == "simulated"

    r_read = client.get("/api/demo/readings?checkpoint=tanker&scenario=sudden_deterioration")
    assert r_read.status_code == 200
    read_data = r_read.json()
    assert read_data["source"] == "simulated"
    assert read_data["total_matched"] > 0
    assert all(r["checkpoint"] == "tanker" for r in read_data["readings"])

    r_comp = client.get("/api/demo/comparison?scenario=all")
    assert r_comp.status_code == 200
    comp_data = r_comp.json()
    assert len(comp_data["checkpoints"]) == 5
    assert len(comp_data["transitions"]) == 4

    r_anal = client.get("/api/demo/analysis")
    assert r_anal.status_code == 200
    anal_data = r_anal.json()
    assert anal_data["source"] == "simulated"
    assert "overall_metrics" in anal_data
    assert 0.0 <= anal_data["overall_metrics"]["precision"] <= 1.0
    assert 0.0 <= anal_data["overall_metrics"]["recall"] <= 1.0
    assert len(anal_data["checkpoints"]) == 5

    r_reset = client.post("/api/demo/reset")
    assert r_reset.status_code == 200
    assert r_reset.json()["total_records"] == sum_data["total_records"]
