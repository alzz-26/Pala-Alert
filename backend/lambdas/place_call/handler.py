"""PlaceCall Lambda: invoked by Step Functions waitForTaskToken for each escalation step."""

from __future__ import annotations

from typing import Any

from common.db import get_repository
from common.voice import place_outbound_call


def handle_place_call(event: dict[str, Any], repo: Any = None) -> dict[str, Any]:
    repository = repo or get_repository()

    alert_id = event["alertId"]
    task_token = event.get("taskToken", "")
    stage = event.get("stage", "farmer_attempt_1")
    attempt_number = int(event.get("attemptNumber", 1))
    target_name = event.get("targetName") or event.get("farmerName", "Farmer")
    target_phone = event.get("targetPhone", "")
    language = event.get("language", "hindi")
    crop = event.get("crop", "potato")
    village = event.get("village", "")
    farmer_name = event.get("farmerName", "Farmer")
    ground_min_c = float(event.get("groundMinC", 0.0))

    call_result = place_outbound_call(
        to_phone=target_phone,
        alert_id=alert_id,
        stage=stage,
        language=language,
        crop=crop,
        village=village,
        farmer_name=farmer_name,
        target_name=target_name,
        ground_min_c=ground_min_c,
        call_type="frost",
        farmer_id=event.get("farmerId", ""),
        date_str=event.get("date", ""),
    )

    repository.record_call_attempt(
        alert_id=alert_id,
        stage=stage,
        attempt_number=attempt_number,
        target_name=target_name,
        target_phone=target_phone,
        task_token=task_token,
        call_sid=call_result["callSid"],
        audio_url=call_result.get("audioUrl"),
        transcript=call_result["transcript"],
        provider=call_result["provider"],
        clip_source=call_result["clipSource"],
    )

    return {
        "alertId": alert_id,
        "stage": stage,
        "attemptNumber": attempt_number,
        "provider": call_result["provider"],
        "callSid": call_result["callSid"],
        "clipSource": call_result["clipSource"],
    }


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    return handle_place_call(event)
