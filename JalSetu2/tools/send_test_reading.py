"""Send ONE clearly labeled test reading (source="test") to the JalSetu2 backend.

Per PROJECT_RULES.md, test readings are always marked source="test" and are
excluded from sensor connection status and AI training.
"""

import argparse
import json
import urllib.error
import urllib.request


def main() -> None:
    parser = argparse.ArgumentParser(description="Post one test reading to JalSetu2.")
    parser.add_argument(
        "--url",
        default="http://127.0.0.1:8000/api/readings",
        help="Target readings endpoint URL.",
    )
    parser.add_argument("--device-id", default="test-device-01")
    parser.add_argument(
        "--checkpoint",
        default="water_source",
        choices=[
            "water_source",
            "tanker",
            "underground_sump",
            "overhead_tank",
            "building_outlet",
        ],
    )
    parser.add_argument("--tds-ppm", type=float, default=180.0)
    parser.add_argument("--turbidity-v", type=float, default=2.8)
    parser.add_argument("--turbidity-ntu", type=float, default=None)
    parser.add_argument("--temperature-c", type=float, default=24.5)
    args = parser.parse_args()

    payload = {
        "device_id": args.device_id,
        "checkpoint": args.checkpoint,
        "tds_ppm": args.tds_ppm,
        "turbidity_v": args.turbidity_v,
        "turbidity_ntu": args.turbidity_ntu,
        "temperature_c": args.temperature_c,
        "source": "test",
    }

    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        args.url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = response.read().decode("utf-8")
            print(f"HTTP {response.status}")
            print(body)
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8", errors="replace")
        print(f"HTTP {err.code} error: {body}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
