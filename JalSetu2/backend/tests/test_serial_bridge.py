import importlib.util
from pathlib import Path

BRIDGE_PATH = Path(__file__).resolve().parents[2] / "tools" / "serial_bridge.py"
spec = importlib.util.spec_from_file_location("serial_bridge", BRIDGE_PATH)
assert spec is not None and spec.loader is not None
serial_bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(serial_bridge)

parse_line = serial_bridge.parse_line


def test_parse_line_valid():
    line = (
        'JS {"device_id":"esp32-1","checkpoint":"water_source",'
        '"tds_ppm":215.4,"turbidity_v":2.85,"temperature_c":24.6}'
    )
    result = parse_line(line)
    assert result == {
        "device_id": "esp32-1",
        "checkpoint": "water_source",
        "tds_ppm": 215.4,
        "turbidity_v": 2.85,
        "temperature_c": 24.6,
    }


def test_parse_line_without_prefix_ignored():
    assert parse_line("Booting ESP32...") is None
    assert parse_line('{"device_id":"esp32-1","tds_ppm":200,"turbidity_v":2.5,"temperature_c":24}') is None
    assert parse_line("JS_NO_SPACE {}") is None
    assert parse_line("") is None


def test_parse_line_broken_json_ignored():
    assert parse_line('JS {"device_id":"esp32-1", tds_ppm: 200') is None
    assert parse_line("JS not-json-at-all") is None
    assert parse_line("JS [1, 2, 3]") is None


def test_parse_line_missing_required_field_ignored():
    # Missing temperature_c -> must return None (never invent or fill in values).
    line = 'JS {"device_id":"esp32-1","tds_ppm":215.4,"turbidity_v":2.85}'
    assert parse_line(line) is None

    # Explicit null required field -> must return None.
    line_null = (
        'JS {"device_id":"esp32-1","tds_ppm":null,"turbidity_v":2.85,"temperature_c":24.6}'
    )
    assert parse_line(line_null) is None
