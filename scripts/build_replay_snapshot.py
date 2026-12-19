"""Fetch real Open-Meteo ERA5 Jan 16, 2023 hourly data for all 15 seed farm villages
and bundle it into backend/common/replay_jan2023.json so demo replay works offline.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from common.frost_model import extract_night_window, fetch_hourly_weather  # noqa: E402
from common.seed_data import SEED_FARMERS  # noqa: E402

REPLAY_DATE = "2023-01-16"
NEXT_DATE = "2023-01-17"


def _fetch_with_retry(lat: float, lon: float, attempts: int = 4) -> dict:
    last_err: Exception | None = None
    for idx in range(1, attempts + 1):
        try:
            return fetch_hourly_weather(
                lat=lat,
                lon=lon,
                start_date=REPLAY_DATE,
                end_date=NEXT_DATE,
                historical=True,
            )
        except Exception as exc:
            last_err = exc
            time.sleep(1.5 * idx)
    raise RuntimeError(f"Failed to fetch ({lat}, {lon}) after {attempts} attempts: {last_err}")


def build_snapshot() -> dict:
    out_path = ROOT / "backend" / "common" / "replay_jan2023.json"
    existing = {}
    if out_path.is_file():
        existing = json.loads(out_path.read_text(encoding="utf-8")).get("locations", {})

    snapshot: dict = {
        "source": "Open-Meteo ERA5 Historical Archive (bundled offline snapshot)",
        "targetDate": REPLAY_DATE,
        "locations": dict(existing),
    }

    for farmer in SEED_FARMERS:
        lat = round(float(farmer["lat"]), 2)
        lon = round(float(farmer["lon"]), 2)
        key = f"{REPLAY_DATE}|{lat:.2f}|{lon:.2f}"
        if key in snapshot["locations"]:
            continue
        raw = _fetch_with_retry(lat, lon)
        records = extract_night_window(raw["hourly"], REPLAY_DATE, raw["_soil_field"])
        snapshot["locations"][key] = {
            "village": farmer["village"],
            "district": farmer["district"],
            "lat": lat,
            "lon": lon,
            "records": records,
        }
        tmin = min(r["temperature_2m"] for r in records)
        print(f"Cached {farmer['village']:14s} ({farmer['district']:12s}) | {key} | Tmin={tmin:.1f}C ({len(records)} hrs)")
        time.sleep(0.35)

    out_path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    print(f"Saved bundled offline replay snapshot ({len(snapshot['locations'])} villages) -> {out_path}")
    return snapshot


if __name__ == "__main__":
    build_snapshot()
