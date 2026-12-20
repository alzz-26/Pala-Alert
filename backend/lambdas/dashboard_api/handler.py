"""DashboardApi Lambda: serves risk map, farmers CRUD (admin-gated), inbox, and validation."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from common.db import get_repository
from common.http_utils import json_response, parse_json_body
from common.security import (
    admin_key_required,
    is_admin_authenticated,
    sanitize_alert,
    sanitize_farmer,
    sanitize_inbox_call,
    sanitize_report,
)
from common.seed_data import SEED_FARMERS

VALIDATION_PATH = Path(__file__).resolve().parents[2] / "common" / "validation_jan2023.json"


def build_dashboard_payload(
    date_str: str | None = None,
    repo: Any = None,
    include_pii: bool = False,
) -> dict[str, Any]:
    repository = repo or get_repository()
    farmers = repository.list_farmers()
    if not farmers:
        repository.seed_farmers(SEED_FARMERS)
        farmers = repository.list_farmers()

    all_alerts = repository.list_alerts()
    all_reports = repository.list_reports()
    available_dates = sorted(
        {a.get("date", "") for a in all_alerts if a.get("date")}
        | {r.get("date", "") for r in all_reports if r.get("date")},
        reverse=True,
    )
    active_date = date_str or (available_dates[0] if available_dates else "")

    alerts = [a for a in all_alerts if a.get("date") == active_date] if active_date else []
    reports = [r for r in all_reports if r.get("date") == active_date] if active_date else all_reports

    summary = {
        "totalFarmers": len(farmers),
        "activeDate": active_date,
        "availableDates": available_dates,
        "highRisk": sum(1 for a in alerts if a.get("riskLevel") == "HIGH"),
        "mediumRisk": sum(1 for a in alerts if a.get("riskLevel") == "MEDIUM"),
        "confirmed": sum(1 for a in alerts if a.get("status") == "CONFIRMED"),
        "escalating": sum(1 for a in alerts if a.get("status") in ("CALLING", "ESCALATING", "PENDING_CALL")),
        "unreached": sum(1 for a in alerts if a.get("status") == "UNREACHED"),
        "morningFrostYes": sum(1 for r in reports if r.get("frostObserved") is True),
        "morningFrostNo": sum(1 for r in reports if r.get("frostObserved") is False),
        "morningPending": sum(1 for r in reports if r.get("status") == "CALLING_CHECKIN"),
    }

    return {
        "auth": {
            "adminRequired": admin_key_required(),
            "adminAuthenticated": include_pii,
            "voiceProvider": os.environ.get("VOICE_PROVIDER", "simulator").lower(),
        },
        "summary": summary,
        "farmers": [sanitize_farmer(f, include_pii=include_pii) for f in farmers],
        "alerts": [sanitize_alert(a, include_pii=include_pii) for a in alerts],
        "reports": [sanitize_report(r, include_pii=include_pii) for r in reports],
    }


def build_simulator_inbox(repo: Any = None, include_pii: bool = False) -> dict[str, Any]:
    repository = repo or get_repository()
    alerts = repository.list_alerts()
    reports = repository.list_reports()

    ringing_frost = [
        sanitize_inbox_call(
            {
                "callType": "frost",
                "alertId": a["alertId"],
                "farmerId": a["farmerId"],
                "farmerName": a["farmerName"],
                "targetName": a.get("activeTargetName") or a["farmerName"],
                "targetPhone": a.get("activeTargetPhone") or a.get("farmerPhone", ""),
                "stage": a.get("currentStage", "farmer_attempt_1"),
                "attemptNumber": a.get("attempts", 1),
                "village": a["village"],
                "district": a["district"],
                "crop": a["crop"],
                "language": a.get("language", "hindi"),
                "groundMinC": a.get("groundMinC", 0.0),
                "tminAirC": a.get("tminAirC", 0.0),
                "audioUrl": a.get("activeAudioUrl", ""),
                "transcript": a.get("activeTranscript", ""),
                "provider": a.get("activeProvider", "simulator"),
                "clipSource": a.get("activeClipSource", ""),
                "lastAttemptAt": a.get("lastAttemptAt", ""),
            },
            include_pii=include_pii,
        )
        for a in alerts
        if a.get("status") in ("CALLING", "ESCALATING")
    ]

    ringing_checkin = [
        sanitize_inbox_call(
            {
                "callType": "checkin",
                "alertId": f"{r['farmerId']}#{r['date']}",
                "farmerId": r["farmerId"],
                "farmerName": r["farmerName"],
                "targetName": r["farmerName"],
                "targetPhone": r.get("phone", ""),
                "stage": "morning_checkin",
                "village": r["village"],
                "district": r.get("district", ""),
                "date": r["date"],
                "language": r.get("language", "hindi"),
                "audioUrl": r.get("audioUrl", ""),
                "transcript": r.get("transcript", ""),
            },
            include_pii=include_pii,
        )
        for r in reports
        if r.get("status") == "CALLING_CHECKIN"
    ]

    return {"calls": ringing_frost + ringing_checkin}


def lambda_handler(event: dict[str, Any], _context: Any, repo_override: Any = None) -> dict[str, Any]:
    method = (event.get("requestContext", {}).get("http", {}).get("method") or "GET").upper()
    path = event.get("rawPath") or event.get("path") or ""
    query = event.get("queryStringParameters") or {}
    path_params = event.get("pathParameters") or {}
    headers = event.get("headers") or {}
    is_admin = is_admin_authenticated(headers)
    # Only expose raw phone numbers when admin key is verified (or in keyless local mode).
    include_pii = is_admin and (not admin_key_required() or bool(headers))
    if admin_key_required():
        include_pii = is_admin
    else:
        # Even without an admin key configured on a public deploy, mask phones in AWS mode.
        include_pii = os.environ.get("PALA_LOCAL_MODE") == "1"

    repo = repo_override or get_repository()

    if path.endswith("/api/dashboard") and method == "GET":
        return json_response(
            200,
            build_dashboard_payload(date_str=query.get("date"), repo=repo, include_pii=include_pii),
        )

    if path.endswith("/api/farmers") and method == "GET":
        farmers = [sanitize_farmer(f, include_pii=include_pii) for f in repo.list_farmers()]
        return json_response(200, {"farmers": farmers, "masked": not include_pii})

    if path.endswith("/api/farmers") and method == "POST":
        if not is_admin:
            return json_response(401, {"error": "Admin API key required to add farmers"})
        body = parse_json_body(event)
        existing = repo.list_farmers()
        next_num = len(existing) + 1
        farmer_id = body.get("farmerId") or f"F{next_num:03d}"
        farmer = {
            "farmerId": farmer_id,
            "name": body.get("name", "New Farmer"),
            "phone": body.get("phone", "+919800000999"),
            "language": body.get("language", "hindi"),
            "village": body.get("village", "Kartarpur"),
            "district": body.get("district", "Jalandhar"),
            "state": body.get("state", "Punjab"),
            "crop": body.get("crop", "potato"),
            "lat": float(body.get("lat", 31.4414)),
            "lon": float(body.get("lon", 75.4981)),
            "familyName": body.get("familyName", "Family Contact"),
            "familyPhone": body.get("familyPhone", body.get("phone", "+919800000999")),
            "relayType": body.get("relayType", "Gurdwara Granthi"),
            "relayName": body.get("relayName", "Village Loudspeaker Contact"),
            "relayPhone": body.get("relayPhone", body.get("phone", "+919800000999")),
        }
        repo.put_farmer(farmer)
        return json_response(201, {"farmer": sanitize_farmer(farmer, include_pii=include_pii)})

    if "/api/farmers/" in path and method == "PUT":
        if not is_admin:
            return json_response(401, {"error": "Admin API key required to edit farmer phones"})
        farmer_id = path_params.get("farmerId") or path.rstrip("/").split("/")[-1]
        current = repo.get_farmer(farmer_id)
        if not current:
            return json_response(404, {"error": f"Farmer {farmer_id} not found"})
        updates = parse_json_body(event)
        for field in (
            "name",
            "phone",
            "language",
            "village",
            "district",
            "crop",
            "familyName",
            "familyPhone",
            "relayType",
            "relayName",
            "relayPhone",
        ):
            if field in updates and updates[field] is not None:
                current[field] = updates[field]
        if "lat" in updates:
            current["lat"] = float(updates["lat"])
        if "lon" in updates:
            current["lon"] = float(updates["lon"])
        repo.put_farmer(current)
        return json_response(200, {"farmer": sanitize_farmer(current, include_pii=include_pii)})

    if path.endswith("/api/validation") and method == "GET":
        if VALIDATION_PATH.exists():
            return json_response(200, json.loads(VALIDATION_PATH.read_text(encoding="utf-8")))
        return json_response(404, {"error": "Validation file not generated yet"})

    if path.endswith("/api/simulator/inbox") and method == "GET":
        return json_response(200, build_simulator_inbox(repo=repo, include_pii=include_pii))

    if path.endswith("/api/seed") and method == "POST":
        if not is_admin:
            return json_response(401, {"error": "Admin API key required to seed database"})
        count = repo.seed_farmers(SEED_FARMERS)
        return json_response(200, {"seeded": count})

    if path.endswith("/api/reset") and method == "POST":
        if not is_admin:
            return json_response(401, {"error": "Admin API key required to reset demo state"})
        stopped = 0
        sfn_arn = os.environ.get("STATE_MACHINE_ARN", "")
        if sfn_arn and os.environ.get("PALA_LOCAL_MODE") != "1":
            try:
                import boto3

                sfn = boto3.client("stepfunctions", region_name=os.environ.get("AWS_REGION", "ap-south-1"))
                running = sfn.list_executions(stateMachineArn=sfn_arn, statusFilter="RUNNING", maxResults=50)
                for exe in running.get("executions", []):
                    sfn.stop_execution(executionArn=exe["executionArn"], cause="Demo reset by admin")
                    stopped += 1
            except Exception:  # noqa: BLE001
                pass
        cleared = repo.clear_alerts_and_reports()
        return json_response(200, {"status": "RESET", "stoppedExecutions": stopped, **cleared})

    return json_response(404, {"error": f"Route not found: {method} {path}"})
