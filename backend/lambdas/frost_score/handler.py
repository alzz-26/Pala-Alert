"""FrostScore Lambda: evaluates Open-Meteo frost risk and launches Step Functions escalations."""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
import os
import re
from typing import Any

from common.db import get_repository, make_alert_id, utc_now_iso
from common.frost_model import assess_location
from common.http_utils import json_response, parse_json_body
from common.security import is_admin_authenticated, sanitize_alert
from common.seed_data import SEED_FARMERS


def _safe_exec_name(prefix: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "-", prefix)
    return cleaned[:78]


def _start_escalation(state_machine_arn: str, execution_name: str, payload: dict[str, Any]) -> str | None:
    if not state_machine_arn or os.environ.get("PALA_LOCAL_MODE") == "1":
        return f"local-exec:{execution_name}"

    import boto3
    from botocore.exceptions import ClientError

    sfn = boto3.client("stepfunctions", region_name=os.environ.get("AWS_REGION", "ap-south-1"))
    try:
        resp = sfn.start_execution(
            stateMachineArn=state_machine_arn,
            name=_safe_exec_name(execution_name),
            input=json.dumps(payload),
        )
        return resp.get("executionArn")
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ExecutionAlreadyExists":
            return f"already-running:{execution_name}"
        raise


def run_scoring(
    mode: str = "live",
    target_date: str | None = None,
    wait_seconds: int | None = None,
    force: bool = False,
    include_medium: bool = False,
    farmer_ids: list[str] | None = None,
    repo: Any = None,
    starter: Any = None,
) -> dict[str, Any]:
    """Score every farm, persist alerts, and launch Step Functions for at-risk farmers."""
    repository = repo or get_repository()
    farmers = repository.list_farmers()
    if not farmers:
        repository.seed_farmers(SEED_FARMERS)
        farmers = repository.list_farmers()

    if farmer_ids:
        id_set = set(farmer_ids)
        farmers = [f for f in farmers if f["farmerId"] in id_set]

    historical = mode == "replay"
    if historical:
        resolved_date = target_date or "2023-01-16"
    else:
        resolved_date = target_date or date.today().isoformat()

    resolved_wait = int(wait_seconds or os.environ.get("DEFAULT_WAIT_SECONDS", "900"))
    resolved_wait = max(10, resolved_wait)
    state_machine_arn = os.environ.get("STATE_MACHINE_ARN", "")

    # Cache Open-Meteo lookups by rounded coordinate + crop to keep scoring fast.
    forecast_cache: dict[tuple[float, float, str], Any] = {}
    evaluated: list[dict[str, Any]] = []
    escalations_started = 0
    ts_suffix = datetime.now(timezone.utc).strftime("%H%M%S")

    for farmer in farmers:
        lat = float(farmer["lat"])
        lon = float(farmer["lon"])
        crop = farmer.get("crop", "potato")
        cache_key = (round(lat, 2), round(lon, 2), crop)

        if cache_key not in forecast_cache:
            forecast_cache[cache_key] = assess_location(
                lat=lat,
                lon=lon,
                crop=crop,
                target_date=resolved_date,
                historical=historical,
            )
        assessment = forecast_cache[cache_key]

        alert_id = make_alert_id(farmer["farmerId"], resolved_date)
        should_escalate = assessment.risk_level == "HIGH" or (
            include_medium and assessment.risk_level == "MEDIUM"
        )
        initial_status = "PENDING_CALL" if should_escalate else "SAFE"

        alert_record = {
            "alertId": alert_id,
            "date": resolved_date,
            "mode": mode,
            "farmerId": farmer["farmerId"],
            "farmerName": farmer["name"],
            "farmerPhone": farmer["phone"],
            "familyName": farmer.get("familyName", "Family Member"),
            "familyPhone": farmer.get("familyPhone", farmer["phone"]),
            "relayType": farmer.get("relayType", "Gurdwara Granthi"),
            "relayName": farmer.get("relayName", "Village Loudspeaker Contact"),
            "relayPhone": farmer.get("relayPhone", farmer["phone"]),
            "village": farmer["village"],
            "district": farmer["district"],
            "state": farmer.get("state", ""),
            "crop": crop,
            "language": farmer.get("language", "hindi"),
            "lat": lat,
            "lon": lon,
            "riskLevel": assessment.risk_level,
            "tminAirC": assessment.tmin_air_c,
            "groundMinC": assessment.ground_min_c,
            "cloudCoverPct": assessment.cloud_cover_pct,
            "windSpeedKmh": assessment.wind_speed_kmh,
            "dewPointC": assessment.dew_point_c,
            "soilTempC": assessment.soil_temp_c,
            "radiativeDropC": assessment.radiative_drop_c,
            "would4cTrigger": assessment.would_4c_rule_trigger,
            "caughtOnlyByPala": assessment.caught_only_by_pala_alert,
            "summary": assessment.summary,
            "status": initial_status,
            "currentStage": "queued" if should_escalate else "none",
            "attempts": 0,
            "waitSeconds": resolved_wait,
            "createdAt": utc_now_iso(),
            "history": [
                {
                    "timestamp": utc_now_iso(),
                    "event": "SCORED",
                    "riskLevel": assessment.risk_level,
                    "groundMinC": assessment.ground_min_c,
                    "tminAirC": assessment.tmin_air_c,
                    "summary": assessment.summary,
                }
            ],
        }

        created = repository.create_alert(alert_record, force=force)
        exec_arn = None
        if should_escalate and (created or force):
            sfn_input = {
                "alertId": alert_id,
                "date": resolved_date,
                "farmerId": farmer["farmerId"],
                "farmerName": farmer["name"],
                "farmerPhone": farmer["phone"],
                "familyName": alert_record["familyName"],
                "familyPhone": alert_record["familyPhone"],
                "relayType": alert_record["relayType"],
                "relayName": alert_record["relayName"],
                "relayPhone": alert_record["relayPhone"],
                "village": farmer["village"],
                "district": farmer["district"],
                "crop": crop,
                "language": alert_record["language"],
                "groundMinC": assessment.ground_min_c,
                "tminAirC": assessment.tmin_air_c,
                "riskLevel": assessment.risk_level,
                "waitSeconds": resolved_wait,
            }
            exec_name = f"pala-{farmer['farmerId']}-{resolved_date}" + (f"-{ts_suffix}" if force else "")
            if starter:
                exec_arn = starter(state_machine_arn, exec_name, sfn_input)
            else:
                exec_arn = _start_escalation(state_machine_arn, exec_name, sfn_input)
            escalations_started += 1

        alert_record["executionArn"] = exec_arn
        evaluated.append(alert_record)

    high_count = sum(1 for a in evaluated if a["riskLevel"] == "HIGH")
    med_count = sum(1 for a in evaluated if a["riskLevel"] == "MEDIUM")
    return {
        "date": resolved_date,
        "mode": mode,
        "waitSeconds": resolved_wait,
        "farmersScored": len(evaluated),
        "highRiskCount": high_count,
        "mediumRiskCount": med_count,
        "escalationsStarted": escalations_started,
        "alerts": evaluated,
    }


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    is_http = "requestContext" in event and "http" in event.get("requestContext", {})
    if is_http and not is_admin_authenticated(event.get("headers")):
        return json_response(401, {"error": "Admin API key required to trigger frost scoring"})
    body = parse_json_body(event) if is_http else (event if isinstance(event, dict) else {})

    result = run_scoring(
        mode=body.get("mode", "live"),
        target_date=body.get("targetDate"),
        wait_seconds=body.get("waitSeconds"),
        force=bool(body.get("force", is_http)),
        include_medium=bool(body.get("includeMedium", False)),
        farmer_ids=body.get("farmerIds"),
    )
    if is_http:
        include_pii = is_admin_authenticated(event.get("headers"))
        result["alerts"] = [sanitize_alert(a, include_pii=include_pii) for a in result["alerts"]]
        return json_response(200, result)
    return result
