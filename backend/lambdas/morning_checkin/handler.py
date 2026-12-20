"""MorningCheckin Lambda: 7 AM ground-truth frost call ('Press 1 for yes, 2 for no')."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from common.db import get_repository
from common.http_utils import json_response, parse_json_body
from common.security import is_admin_authenticated, sanitize_report
from common.voice import place_outbound_call


def run_morning_checkin(target_date: str | None = None, repo: Any = None) -> dict[str, Any]:
    repository = repo or get_repository()
    resolved_date = target_date or (date.today() - timedelta(days=1)).isoformat()

    alerts = repository.list_alerts(date_str=resolved_date)
    at_risk_alerts = [a for a in alerts if a.get("riskLevel") in ("HIGH", "MEDIUM")]

    # Fall back to all alerts for that date, or seeded farmers if triggered standalone.
    targets: list[dict[str, Any]] = []
    if at_risk_alerts:
        targets = at_risk_alerts
    elif alerts:
        targets = alerts
    else:
        for farmer in repository.list_farmers()[:5]:
            targets.append(
                {
                    "alertId": f"{farmer['farmerId']}#{resolved_date}",
                    "farmerId": farmer["farmerId"],
                    "farmerName": farmer["name"],
                    "farmerPhone": farmer["phone"],
                    "village": farmer["village"],
                    "district": farmer["district"],
                    "crop": farmer["crop"],
                    "language": farmer["language"],
                    "lat": farmer["lat"],
                    "lon": farmer["lon"],
                    "groundMinC": 0.0,
                }
            )

    dispatched: list[dict[str, Any]] = []
    for item in targets:
        call_result = place_outbound_call(
            to_phone=item.get("farmerPhone", ""),
            alert_id=item["alertId"],
            stage="morning_checkin",
            language=item.get("language", "hindi"),
            crop=item.get("crop", "potato"),
            village=item.get("village", ""),
            farmer_name=item.get("farmerName", ""),
            target_name=item.get("farmerName", ""),
            ground_min_c=float(item.get("groundMinC", 0.0)),
            call_type="checkin",
            farmer_id=item["farmerId"],
            date_str=resolved_date,
        )
        pending = repository.save_morning_report(
            village=item.get("village", ""),
            district=item.get("district", ""),
            date_str=resolved_date,
            farmer_id=item["farmerId"],
            farmer_name=item.get("farmerName", ""),
            frost_observed=None,
            lat=float(item.get("lat", 0.0)),
            lon=float(item.get("lon", 0.0)),
            status="CALLING_CHECKIN",
            transcript=call_result["transcript"],
            audio_url=call_result.get("audioUrl"),
            phone=item.get("farmerPhone", ""),
            language=item.get("language", "hindi"),
        )
        dispatched.append({**pending, "provider": call_result["provider"], "callSid": call_result["callSid"]})

    return {
        "date": resolved_date,
        "checkinCallsPlaced": len(dispatched),
        "reports": dispatched,
    }


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    is_http = "requestContext" in event and "http" in event.get("requestContext", {})
    if is_http and not is_admin_authenticated(event.get("headers")):
        return json_response(401, {"error": "Admin API key required to trigger morning check-in"})
    body = parse_json_body(event) if is_http else (event if isinstance(event, dict) else {})
    result = run_morning_checkin(target_date=body.get("targetDate"))
    if is_http:
        include_pii = is_admin_authenticated(event.get("headers"))
        result["reports"] = [sanitize_report(r, include_pii=include_pii) for r in result["reports"]]
        return json_response(200, result)
    return result
