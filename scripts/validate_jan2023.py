"""Validate the Pala Alert ground-frost model against January 2023 historical weather.

Queries real Open-Meteo ERA5 archive data for Punjab & Rajasthan frost belts
(Jalandhar, Hoshiarpur, Bharatpur, Hanumangarh) for Jan 1-31, 2023 and saves
the structured JSON dataset for the backend validation API.
"""

from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from common.frost_model import (  # noqa: E402
    extract_night_window,
    fetch_hourly_weather,
    score_night_records,
)

LOCATIONS = [
    {"id": "jalandhar", "name": "Jalandhar, Punjab", "crop": "potato", "lat": 31.3260, "lon": 75.5762},
    {"id": "hoshiarpur", "name": "Hoshiarpur, Punjab", "crop": "potato", "lat": 31.5143, "lon": 75.9115},
    {"id": "bharatpur", "name": "Bharatpur, Rajasthan", "crop": "mustard", "lat": 27.2152, "lon": 77.4909},
    {"id": "hanumangarh", "name": "Hanumangarh, Rajasthan", "crop": "mustard", "lat": 29.5815, "lon": 74.3294},
]


def run_validation() -> dict:
    start_str = "2023-01-01"
    end_str = "2023-02-01"
    results: dict = {
        "generated_from": "Open-Meteo ERA5 Historical Weather Archive (Jan 2023)",
        "window": "2023-01-01 to 2023-01-31 (6 PM to 8 AM IST each night)",
        "locations": [],
    }

    for loc in LOCATIONS:
        raw = fetch_hourly_weather(
            lat=loc["lat"],
            lon=loc["lon"],
            start_date=start_str,
            end_date=end_str,
            historical=True,
        )
        nights = []
        high_nights = 0
        medium_nights = 0
        naive_4c_nights = 0
        caught_only_by_pala = 0

        cur = date(2023, 1, 1)
        while cur <= date(2023, 1, 31):
            d_str = cur.isoformat()
            recs = extract_night_window(raw["hourly"], d_str, raw["_soil_field"])
            if recs:
                assessment = score_night_records(
                    records=recs,
                    target_date=d_str,
                    lat=loc["lat"],
                    lon=loc["lon"],
                    crop=loc["crop"],
                    source=raw["_source"],
                )
                nights.append(assessment.to_dict())
                if assessment.risk_level == "HIGH":
                    high_nights += 1
                elif assessment.risk_level == "MEDIUM":
                    medium_nights += 1
                if assessment.would_4c_rule_trigger:
                    naive_4c_nights += 1
                if assessment.caught_only_by_pala_alert:
                    caught_only_by_pala += 1
            cur += timedelta(days=1)

        coldest = min(nights, key=lambda n: n["ground_min_c"])
        results["locations"].append(
            {
                "id": loc["id"],
                "name": loc["name"],
                "crop": loc["crop"],
                "lat": loc["lat"],
                "lon": loc["lon"],
                "stats": {
                    "total_nights": len(nights),
                    "high_risk_nights": high_nights,
                    "medium_risk_nights": medium_nights,
                    "naive_4c_alerts": naive_4c_nights,
                    "missed_by_4c_caught_by_pala": caught_only_by_pala,
                    "coldest_night": coldest["target_date"],
                    "coldest_air_c": coldest["tmin_air_c"],
                    "coldest_ground_c": coldest["ground_min_c"],
                },
                "nights": nights,
            }
        )

    out_path = ROOT / "backend" / "common" / "validation_jan2023.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Saved {out_path}")
    return results


if __name__ == "__main__":
    run_validation()
