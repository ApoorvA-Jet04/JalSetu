"""USB serial bridge from ESP32 to the JalSetu2 FastAPI backend.

Reads newline-delimited lines from a USB serial port. Only lines starting with
"JS " are treated as JSON readings. Every other line is ignored. The bridge
never invents, estimates, fills in, or modifies sensor values.
"""

import argparse
from datetime import datetime
import json
import time

PREFIX = "JS "
REQUIRED_FIELDS = ("device_id", "tds_ppm", "turbidity_v", "temperature_c")
RETRY_SECONDS = 3


def _log(message: str) -> None:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {message}", flush=True)


def parse_line(line: str) -> dict | None:
    """Parse a single serial line starting with 'JS ' into a reading dict.

    Returns None for any line that does not start with 'JS ', contains broken
    JSON, is not a JSON object, or is missing a required field.
    """
    if not line or not line.startswith(PREFIX):
        return None

    raw_json = line[len(PREFIX) :].strip()
    if not raw_json:
        return None

    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError:
        return None

    if not isinstance(data, dict):
        return None

    for field in REQUIRED_FIELDS:
        if field not in data or data[field] is None:
            return None

    return data


def list_serial_ports() -> None:
    """Print available COM / serial ports."""
    from serial.tools import list_ports

    ports = list(list_ports.comports())
    if not ports:
        print("No serial ports found.")
        return

    print("Available serial ports:")
    for port in ports:
        print(f"  {port.device} — {port.description}")


def post_reading(url: str, reading: dict) -> bool:
    """POST a single parsed reading to the backend with source='esp32'."""
    import requests

    # Do not modify any sensor fields; only tag the transport source.
    payload = dict(reading)
    payload["source"] = "esp32"

    try:
        response = requests.post(url, json=payload, timeout=10)
        if 200 <= response.status_code < 300:
            _log(
                f"OK HTTP {response.status_code} | device={payload.get('device_id')} "
                f"tds={payload.get('tds_ppm')} turb_v={payload.get('turbidity_v')} "
                f"temp_c={payload.get('temperature_c')}"
            )
            return True
        _log(
            f"ERROR HTTP {response.status_code} for {payload} | "
            f"Backend response: {response.text}"
        )
        return False
    except requests.ConnectionError as exc:
        _log(
            f"ERROR Cannot reach backend at {url} ({exc}). "
            "Make sure FastAPI is running on port 8000."
        )
        return False
    except requests.Timeout:
        _log(f"ERROR Timeout posting reading to {url} for {payload}.")
        return False
    except requests.RequestException as exc:
        _log(f"ERROR POST failed for {payload}: {exc}")
        return False


def run_bridge(port: str, baud: int, url: str) -> None:
    """Continuously read from USB serial and forward 'JS ' readings."""
    import serial

    _log(f"Starting serial bridge on {port} @ {baud} baud -> {url}")
    _log("Press Ctrl + C to stop.")

    while True:
        try:
            with serial.Serial(port, baudrate=baud, timeout=1) as ser:
                _log(f"Connected to {port}. Waiting for 'JS {{...}}' lines...")
                while True:
                    raw_line = ser.readline()
                    if not raw_line:
                        continue
                    text = raw_line.decode("utf-8", errors="ignore").strip()
                    reading = parse_line(text)
                    if reading is None:
                        if text.startswith(PREFIX):
                            _log(f"SKIP Invalid or incomplete 'JS ' reading line: {text}")
                        elif text.startswith("SKIP:"):
                            _log(f"ESP32 {text}")
                        continue
                    post_reading(url, reading)
        except serial.SerialException as exc:
            err_text = str(exc)
            if "PermissionError" in err_text or "Access is denied" in err_text:
                _log(
                    f"ERROR {port} is locked by another program (Access is denied). "
                    "Close Arduino IDE Serial Monitor or any other running serial_bridge.py, "
                    f"then wait — retrying in {RETRY_SECONDS}s..."
                )
            else:
                _log(
                    f"ERROR Cannot open {port} ({exc}). "
                    "Check the USB cable and COM port number. "
                    f"Retrying in {RETRY_SECONDS}s..."
                )
            list_serial_ports()
            time.sleep(RETRY_SECONDS)
        except KeyboardInterrupt:
            _log("Serial bridge stopped.")
            break
        except Exception as exc:
            _log(f"ERROR Unexpected serial bridge error: {type(exc).__name__}: {exc}")
            time.sleep(RETRY_SECONDS)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Forward ESP32 USB serial 'JS {...}' readings to JalSetu2."
    )
    parser.add_argument("--port", help="Serial port, for example COM5.")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate (default: 115200).")
    parser.add_argument(
        "--url",
        default="http://localhost:8000/api/readings",
        help="Backend readings endpoint URL.",
    )
    parser.add_argument(
        "--list-ports",
        action="store_true",
        help="List available serial ports and exit.",
    )
    args = parser.parse_args()

    if args.list_ports:
        list_serial_ports()
        return

    if not args.port:
        parser.error("Please provide --port (for example --port COM5) or use --list-ports.")

    run_bridge(args.port, args.baud, args.url)


if __name__ == "__main__":
    main()
