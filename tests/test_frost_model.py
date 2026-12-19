"""Unit tests for the radiative ground-frost scoring engine."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from common.frost_model import extract_night_window, score_night_records  # noqa: E402


def _make_night(temp: float, cloud: float, wind: float, dew: float, code: int = 0) -> list[dict]:
    return [
        {
            "time": "2023-01-16T22:00",
            "hour": 22,
            "temperature_2m": temp + 2.0,
            "cloud_cover": cloud,
            "wind_speed_10m": wind,
            "dew_point_2m": dew,
            "weather_code": code,
            "soil_temp": None,
        },
        {
            "time": "2023-01-17T06:00",
            "hour": 6,
            "temperature_2m": temp,
            "cloud_cover": cloud,
            "wind_speed_10m": wind,
            "dew_point_2m": dew,
            "weather_code": code,
            "soil_temp": None,
        },
    ]


class TestFrostModel(unittest.TestCase):
    def test_clear_calm_dry_night_catches_frost_above_4c_air(self) -> None:
        # Mirrors Hoshiarpur Jan 16, 2023: air min 4.5C, clear sky, calm wind -> ground 0.0C
        recs = _make_night(temp=4.5, cloud=0.0, wind=2.3, dew=1.0, code=0)
        res = score_night_records(recs, "2023-01-16", 31.51, 75.91, crop="potato")
        self.assertEqual(res.risk_level, "HIGH")
        self.assertLessEqual(res.ground_min_c, 0.5)
        self.assertFalse(res.would_4c_rule_trigger)
        self.assertTrue(res.caught_only_by_pala_alert)

    def test_overcast_night_suppresses_false_alarm(self) -> None:
        # Mirrors Jalandhar Jan 17, 2023: air min 2.1C but 99% cloud cover blocks radiative drop
        recs = _make_night(temp=2.1, cloud=99.0, wind=4.5, dew=1.0, code=3)
        res = score_night_records(recs, "2023-01-17", 31.32, 75.57, crop="potato")
        self.assertEqual(res.risk_level, "MEDIUM")
        self.assertGreater(res.ground_min_c, 1.5)

    def test_insulating_fog_reduces_radiative_cooling(self) -> None:
        clear_recs = _make_night(temp=4.5, cloud=0.0, wind=3.0, dew=1.0, code=0)
        fog_recs = _make_night(temp=4.5, cloud=0.0, wind=3.0, dew=4.2, code=45)
        clear_res = score_night_records(clear_recs, "2023-01-16", 31.32, 75.57, crop="potato")
        fog_res = score_night_records(fog_recs, "2023-01-16", 31.32, 75.57, crop="potato")
        self.assertGreater(fog_res.ground_min_c, clear_res.ground_min_c)

    def test_extract_night_window_filters_6pm_to_8am(self) -> None:
        hourly = {
            "time": [
                "2023-01-16T15:00",
                "2023-01-16T18:00",
                "2023-01-17T06:00",
                "2023-01-17T08:00",
                "2023-01-17T11:00",
            ],
            "temperature_2m": [15.0, 9.0, 1.2, 3.0, 14.0],
            "cloud_cover": [0, 0, 0, 0, 0],
            "wind_speed_10m": [5, 3, 2, 4, 8],
            "dew_point_2m": [2, 1, 0, 1, 2],
            "weather_code": [0, 0, 0, 0, 0],
            "soil_temperature_0_to_7cm": [12, 8, 2, 3, 11],
        }
        window = extract_night_window(hourly, "2023-01-16", "soil_temperature_0_to_7cm")
        self.assertEqual(len(window), 3)
        self.assertEqual(window[0]["time"], "2023-01-16T18:00")
        self.assertEqual(window[-1]["time"], "2023-01-17T08:00")


if __name__ == "__main__":
    unittest.main()
