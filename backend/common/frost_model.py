"""Radiative ground-frost scoring engine backed by Open-Meteo hourly data."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

FORECAST_API_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_API_URL = "https://archive-api.open-meteo.com/v1/archive"
IST_TIMEZONE = "Asia/Kolkata"
REPLAY_SNAPSHOT_PATH = Path(__file__).resolve().parent / "replay_jan2023.json"
_REPLAY_CACHE: dict[str, Any] | None = None

# Crop sensitivity thresholds in degrees Celsius at leaf/ground level.
CROP_THRESHOLDS: dict[str, dict[str, float]] = {
    "potato": {"high": 0.5, "medium": 2.5},
    "mustard": {"high": 0.0, "medium": 2.0},
    "pea": {"high": 0.5, "medium": 2.5},
    "vegetables": {"high": 0.5, "medium": 2.5},
}

FOG_WEATHER_CODES = {45, 48}


@dataclass
class FrostAssessment:
    target_date: str
    lat: float
    lon: float
    crop: str
    source: str
    tmin_air_c: float
    tmin_hour: str
    cloud_cover_pct: float
    wind_speed_kmh: float
    dew_point_c: float
    weather_code: int
    soil_temp_c: float | None
    clear_factor: float
    calm_factor: float
    dry_factor: float
    radiative_drop_c: float
    ground_min_c: float
    risk_level: str
    would_4c_rule_trigger: bool
    caught_only_by_pala_alert: bool
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _http_get_json(base_url: str, params: dict[str, Any], timeout: int = 15) -> dict[str, Any]:
    url = f"{base_url}?{urlencode(params)}"
    req = Request(url, headers={"User-Agent": "PalaAlert/1.0 (WinterHacks2026)"})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_hourly_weather(
    lat: float,
    lon: float,
    start_date: str,
    end_date: str,
    historical: bool = False,
) -> dict[str, Any]:
    """Fetch hourly weather from Open-Meteo Forecast or Historical Archive API.

    Note: Open-Meteo Forecast exposes `soil_temperature_0cm` while the ERA5
    Historical Archive exposes `soil_temperature_0_to_7cm`.
    """
    soil_field = "soil_temperature_0_to_7cm" if historical else "soil_temperature_0cm"
    hourly_fields = ",".join(
        [
            "temperature_2m",
            "cloud_cover",
            "wind_speed_10m",
            "dew_point_2m",
            "weather_code",
            soil_field,
        ]
    )
    params: dict[str, Any] = {
        "latitude": lat,
        "longitude": lon,
        "hourly": hourly_fields,
        "timezone": IST_TIMEZONE,
        "start_date": start_date,
        "end_date": end_date,
    }
    url = ARCHIVE_API_URL if historical else FORECAST_API_URL
    data = _http_get_json(url, params)
    data["_soil_field"] = soil_field
    data["_source"] = "open-meteo-archive" if historical else "open-meteo-forecast"
    return data


def extract_night_window(hourly: dict[str, Any], target_date: str, soil_field: str) -> list[dict[str, Any]]:
    """Return hourly records from 18:00 on target_date through 08:00 next morning."""
    base_dt = datetime.strptime(target_date, "%Y-%m-%d")
    start_dt = base_dt.replace(hour=18, minute=0)
    end_dt = (base_dt + timedelta(days=1)).replace(hour=8, minute=0)

    times = hourly.get("time", [])
    temps = hourly.get("temperature_2m", [])
    clouds = hourly.get("cloud_cover", [])
    winds = hourly.get("wind_speed_10m", [])
    dews = hourly.get("dew_point_2m", [])
    codes = hourly.get("weather_code", [])
    soils = hourly.get(soil_field, [None] * len(times))

    records: list[dict[str, Any]] = []
    for idx, ts in enumerate(times):
        dt = datetime.strptime(ts, "%Y-%m-%dT%H:%M")
        if start_dt <= dt <= end_dt:
            if temps[idx] is None:
                continue
            records.append(
                {
                    "time": ts,
                    "hour": dt.hour,
                    "temperature_2m": float(temps[idx]),
                    "cloud_cover": float(clouds[idx]) if clouds[idx] is not None else 0.0,
                    "wind_speed_10m": float(winds[idx]) if winds[idx] is not None else 0.0,
                    "dew_point_2m": float(dews[idx]) if dews[idx] is not None else float(temps[idx]),
                    "weather_code": int(codes[idx]) if codes[idx] is not None else 0,
                    "soil_temp": float(soils[idx]) if idx < len(soils) and soils[idx] is not None else None,
                }
            )
    return records


def score_night_records(
    records: list[dict[str, Any]],
    target_date: str,
    lat: float,
    lon: float,
    crop: str = "potato",
    source: str = "open-meteo-forecast",
) -> FrostAssessment:
    """Compute radiative ground-level minimum temperature and frost risk.

    Crop surfaces cool faster than 2m shelter air on clear, calm, non-foggy nights.
    """
    if not records:
        raise ValueError(f"No overnight weather records available for {target_date}")

    coldest = min(records, key=lambda r: r["temperature_2m"])
    tmin = coldest["temperature_2m"]
    cloud = coldest["cloud_cover"]
    wind = coldest["wind_speed_10m"]
    dew = coldest["dew_point_2m"]
    code = coldest["weather_code"]
    soil = coldest["soil_temp"]

    # Check evening dew-point spread (21:00-23:00) so dawn hoar-frost saturation
    # does not falsely look like insulating fog.
    evening_records = [r for r in records if r["hour"] in (21, 22, 23)]
    if evening_records:
        avg_evening_spread = sum(r["temperature_2m"] - r["dew_point_2m"] for r in evening_records) / len(
            evening_records
        )
    else:
        avg_evening_spread = tmin - dew

    clear = round(max(0.0, min(1.0, 1.0 - cloud / 100.0)), 3)
    if wind < 6.0:
        calm = 1.0
    elif wind < 11.0:
        calm = 0.7
    elif wind < 16.0:
        calm = 0.4
    else:
        calm = 0.2

    if code in FOG_WEATHER_CODES:
        dry = 0.45
    elif avg_evening_spread > 2.0:
        dry = 1.0
    else:
        dry = 0.75

    # On clear, calm, dry nights radiative cooling cools leaves up to ~4.5 C below 2m air.
    radiative_drop = round(4.5 * clear * calm * dry, 2)
    ground_min = round(tmin - radiative_drop, 2)

    # Cross-check against surface soil temperature when forecast soil temp is colder.
    effective_ground = ground_min
    if soil is not None and source == "open-meteo-forecast":
        effective_ground = round(min(ground_min, soil), 2)

    thresholds = CROP_THRESHOLDS.get(crop.lower(), CROP_THRESHOLDS["potato"])
    if effective_ground <= thresholds["high"]:
        risk_level = "HIGH"
    elif effective_ground <= thresholds["medium"]:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    would_4c_trigger = tmin <= 4.0
    caught_only_by_pala = risk_level == "HIGH" and not would_4c_trigger

    conditions = []
    if clear >= 0.7:
        conditions.append("clear sky")
    elif clear <= 0.3:
        conditions.append("cloud cover")
    if calm >= 0.7:
        conditions.append("calm wind")
    if code in FOG_WEATHER_CODES:
        conditions.append("insulating fog")
    elif dry >= 0.75:
        conditions.append("dry radiative night")

    cond_text = ", ".join(conditions) if conditions else "mixed night conditions"
    summary = (
        f"2m air min {tmin:.1f}°C -> est. leaf/ground {effective_ground:.1f}°C "
        f"({cond_text}; risk: {risk_level})."
    )

    return FrostAssessment(
        target_date=target_date,
        lat=lat,
        lon=lon,
        crop=crop.lower(),
        source=source,
        tmin_air_c=round(tmin, 2),
        tmin_hour=coldest["time"],
        cloud_cover_pct=round(cloud, 1),
        wind_speed_kmh=round(wind, 1),
        dew_point_c=round(dew, 2),
        weather_code=code,
        soil_temp_c=round(soil, 2) if soil is not None else None,
        clear_factor=clear,
        calm_factor=calm,
        dry_factor=dry,
        radiative_drop_c=radiative_drop,
        ground_min_c=effective_ground,
        risk_level=risk_level,
        would_4c_rule_trigger=would_4c_trigger,
        caught_only_by_pala_alert=caught_only_by_pala,
        summary=summary,
    )


def _load_replay_snapshot() -> dict[str, Any]:
    global _REPLAY_CACHE
    if _REPLAY_CACHE is not None:
        return _REPLAY_CACHE
    if REPLAY_SNAPSHOT_PATH.is_file():
        _REPLAY_CACHE = json.loads(REPLAY_SNAPSHOT_PATH.read_text(encoding="utf-8"))
    else:
        _REPLAY_CACHE = {"locations": {}}
    return _REPLAY_CACHE


def load_bundled_replay_records(lat: float, lon: float, target_date: str) -> list[dict[str, Any]] | None:
    """Return pre-bundled real Open-Meteo ERA5 hourly records if available (zero network)."""
    snapshot = _load_replay_snapshot()
    locations = snapshot.get("locations") or {}
    exact_key = f"{target_date}|{round(lat, 2):.2f}|{round(lon, 2):.2f}"
    entry = locations.get(exact_key)
    if entry and entry.get("records"):
        return entry["records"]

    # Match nearest cached location within ~0.25 deg (~25 km) for same replay date.
    best_entry = None
    best_dist = 0.25
    for key, candidate in locations.items():
        if not key.startswith(f"{target_date}|"):
            continue
        dist = abs(float(candidate.get("lat", 0.0)) - lat) + abs(float(candidate.get("lon", 0.0)) - lon)
        if dist < best_dist:
            best_dist = dist
            best_entry = candidate
    if best_entry and best_entry.get("records"):
        return best_entry["records"]
    return None


def assess_location(
    lat: float,
    lon: float,
    crop: str = "potato",
    target_date: str | None = None,
    historical: bool = False,
) -> FrostAssessment:
    """Fetch Open-Meteo hourly data (or bundled Jan 2023 archive snapshot) and score frost risk."""
    if target_date is None:
        target_date = date.today().isoformat()

    if historical:
        bundled = load_bundled_replay_records(lat=lat, lon=lon, target_date=target_date)
        if bundled:
            return score_night_records(
                records=bundled,
                target_date=target_date,
                lat=lat,
                lon=lon,
                crop=crop,
                source="open-meteo-archive-bundled",
            )

    next_date = (datetime.strptime(target_date, "%Y-%m-%d").date() + timedelta(days=1)).isoformat()

    raw = fetch_hourly_weather(lat, lon, target_date, next_date, historical=historical)
    records = extract_night_window(raw["hourly"], target_date, raw["_soil_field"])
    return score_night_records(
        records=records,
        target_date=target_date,
        lat=lat,
        lon=lon,
        crop=crop,
        source=raw["_source"],
    )
