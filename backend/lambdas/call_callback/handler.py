"""CallCallback Lambda: verifies Twilio HMAC-SHA1 signatures and handles Press-1/Press-2."""

from __future__ import annotations

import json
import logging
import os
from typing import Any
from urllib.parse import urlencode

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

from common.db import get_repository
from common.http_utils import json_response, parse_form_or_json, xml_response
from common.security import (
    admin_key_required,
    get_api_base_url,
    get_twilio_credentials,
    is_admin_authenticated,
    reconstruct_request_url,
    sanitize_alert,
    sanitize_report,
    sign_call_token,
    verify_call_token,
    verify_twilio_signature,
)
from common.voice import (
    build_confirmation_twiml,
    build_twiml_response,
    render_script,
    resolve_audio_clip,
)


def _complete_step_function_task(task_token: str, output: dict[str, Any]) -> bool:
    if not task_token or os.environ.get("PALA_LOCAL_MODE") == "1":
        return True

    import boto3
    from botocore.exceptions import ClientError

    sfn = boto3.client("stepfunctions", region_name=os.environ.get("AWS_REGION", "ap-south-1"))
    try:
        sfn.send_task_success(taskToken=task_token, output=json.dumps(output))
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("TaskTimedOut", "InvalidToken", "TaskDoesNotExist"):
            return False
        raise


def _check_twilio_webhook_signature(event: dict[str, Any], form_params: dict[str, Any]) -> bool:
    """Verify Twilio webhook authenticity via X-Twilio-Signature (HMAC-SHA1) or per-call HMAC-SHA256 sig.

    Twilio's 75-minute shared-number trial sandbox omits the X-Twilio-Signature header.
    When X-Twilio-Signature is present, it MUST validate strictly; when omitted, a valid
    per-call HMAC-SHA256 `sig` token signed with our SSM Twilio Auth Token is required.
    """
    auth_token = get_twilio_credentials()["authToken"]
    if not auth_token:
        print(f"[twilio-sig] empty auth_token local_mode={os.environ.get('PALA_LOCAL_MODE')}")
        return os.environ.get("PALA_LOCAL_MODE") == "1"

    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    sig_header = headers.get("x-twilio-signature", "")
    url = reconstruct_request_url(event)

    if sig_header:
        ok = verify_twilio_signature(
            auth_token=auth_token,
            full_url=url,
            post_params=form_params,
            signature=sig_header,
        )
        print(f"[twilio-sig] mode=header ok={ok} url={url} param_count={len(form_params)}")
        return ok

    query = event.get("queryStringParameters") or {}
    call_sig = query.get("sig", "")
    farmer_id = query.get("farmerId", "")
    date_str = query.get("date", "")
    stage = query.get("stage", "farmer_attempt_1")
    call_type = query.get("callType", "frost")
    ok = verify_call_token(auth_token, farmer_id, date_str, stage, call_type, call_sig)
    print(f"[twilio-sig] mode=call_token ok={ok} farmer={farmer_id} stage={stage} call_sig_present={bool(call_sig)}")
    return ok


def _resolve_alert_id(alert_id: str, farmer_id: str, date_str: str) -> str:
    if alert_id:
        return alert_id
    if farmer_id and date_str:
        return f"{farmer_id}#{date_str}"
    return ""


def handle_twiml(query: dict[str, Any], repo: Any = None) -> dict[str, Any]:
    repository = repo or get_repository()
    farmer_id = query.get("farmerId", "")
    date_str = query.get("date", "")
    alert_id = _resolve_alert_id(query.get("alertId", ""), farmer_id, date_str)
    stage = query.get("stage", "farmer_attempt_1")
    call_type = query.get("callType", "frost")

    alert = repository.get_alert(alert_id) if alert_id else None
    farmer_name = (alert or {}).get("farmerName", "Kisan")
    target_name = (alert or {}).get("activeTargetName") or farmer_name
    village = query.get("village") or (alert or {}).get("village", "")
    crop = query.get("crop") or (alert or {}).get("crop", "potato")
    language = query.get("language") or (alert or {}).get("language", "hindi")
    ground_min_c = float((alert or {}).get("groundMinC", 0.0))

    script_stage = "morning_checkin" if call_type == "checkin" else stage
    clip_key, script_text = render_script(
        language=language,
        stage=script_stage,
        crop=crop,
        farmer_name=farmer_name,
        target_name=target_name,
        village=village,
        ground_min_c=ground_min_c,
    )
    audio_url = (alert or {}).get("activeAudioUrl") or None
    if not audio_url or call_type == "checkin":
        audio_url, _ = resolve_audio_clip(language=language, clip_key=clip_key, script_text=script_text)

    api_base = get_api_base_url()
    resolved_farmer = farmer_id or (alert_id.split("#", 1)[0] if "#" in alert_id else "")
    resolved_date = date_str or (alert_id.split("#", 1)[1] if "#" in alert_id else "")
    auth_token = get_twilio_credentials().get("authToken", "")
    dtmf_sig = sign_call_token(auth_token, resolved_farmer, resolved_date, stage, call_type)
    dtmf_params: dict[str, str] = {
        "farmerId": resolved_farmer,
        "date": resolved_date,
        "stage": stage,
        "callType": call_type,
        "language": language,
        "village": village,
    }
    if dtmf_sig:
        dtmf_params["sig"] = dtmf_sig
    dtmf_url = f"{api_base}/api/calls/dtmf?{urlencode(dtmf_params)}"
    xml_body = build_twiml_response(
        dtmf_action_url=dtmf_url,
        script_text=script_text,
        audio_url=audio_url,
        call_type=call_type,
        language=language,
    )
    return xml_response(200, xml_body)


def handle_dtmf(
    body: dict[str, Any],
    query: dict[str, Any],
    is_twilio_form: bool,
    repo: Any = None,
    task_completer: Any = None,
    event: dict[str, Any] | None = None,
) -> dict[str, Any]:
    # Twilio webhooks must carry a valid X-Twilio-Signature; browser/simulator JSON
    # presses must carry X-Admin-Key whenever an admin key is required.
    if event is not None:
        if is_twilio_form:
            if not _check_twilio_webhook_signature(event, body):
                return xml_response(403, '<?xml version="1.0" encoding="UTF-8"?><Response/>')
        elif admin_key_required() and not is_admin_authenticated(event.get("headers")):
            return json_response(401, {"error": "Admin API key required to submit DTMF confirmation"})
    include_pii = is_admin_authenticated(event.get("headers")) if event is not None else True

    repository = repo or get_repository()
    digit = str(body.get("Digits") or body.get("digit") or "").strip()
    farmer_id_q = str(body.get("farmerId") or query.get("farmerId") or "").strip()
    date_str_q = str(body.get("date") or query.get("date") or "").strip()
    alert_id = _resolve_alert_id(
        str(body.get("alertId") or query.get("alertId") or "").strip(),
        farmer_id_q,
        date_str_q,
    )
    call_type = str(body.get("callType") or query.get("callType") or "frost").strip()
    stage = str(body.get("stage") or query.get("stage") or "").strip()
    language = str(body.get("language") or query.get("language") or "hindi").strip()

    if call_type == "checkin":
        farmer_id = str(body.get("farmerId") or query.get("farmerId") or "")
        village = str(body.get("village") or query.get("village") or "")
        date_str = str(body.get("date") or query.get("date") or "")
        farmer = repository.get_farmer(farmer_id) if farmer_id else None
        lang = (farmer or {}).get("language", language)
        frost_observed = digit == "1"
        report = repository.save_morning_report(
            village=village or (farmer or {}).get("village", "Unknown"),
            district=(farmer or {}).get("district", ""),
            date_str=date_str,
            farmer_id=farmer_id,
            farmer_name=(farmer or {}).get("name", farmer_id),
            frost_observed=frost_observed,
            lat=float((farmer or {}).get("lat", 0.0)),
            lon=float((farmer or {}).get("lon", 0.0)),
            status="REPORTED",
            phone=(farmer or {}).get("phone", ""),
            language=lang,
        )
        if is_twilio_form:
            return xml_response(200, build_confirmation_twiml(digit, call_type="checkin", language=lang))
        return json_response(
            200,
            {
                "status": "REPORTED",
                "frostObserved": frost_observed,
                "report": sanitize_report(report, include_pii=include_pii),
            },
        )

    alert = repository.get_alert(alert_id) if alert_id else None
    lang = (alert or {}).get("language", language)
    if not alert:
        if is_twilio_form:
            return xml_response(200, build_confirmation_twiml(digit, call_type="frost", language=lang))
        return json_response(404, {"error": f"Alert {alert_id} not found"})

    if digit != "1":
        if is_twilio_form:
            return xml_response(200, build_confirmation_twiml(digit, call_type="frost", language=lang))
        return json_response(200, {"status": alert.get("status"), "message": "Press 1 to confirm"})

    task_token = alert.get("activeTaskToken", "")
    confirmed_by = body.get("responderName") or alert.get("activeTargetName") or alert.get("farmerName")
    updated = repository.confirm_alert(
        alert_id=alert_id,
        stage=stage or alert.get("currentStage"),
        confirmed_by=confirmed_by,
        digit=digit,
    )

    sfn_output = {
        "alertId": alert_id,
        "confirmed": True,
        "confirmedBy": confirmed_by,
        "stage": (updated or {}).get("confirmedStage"),
        "digit": digit,
    }
    if task_completer:
        task_completer(task_token, sfn_output)
    else:
        _complete_step_function_task(task_token, sfn_output)

    if is_twilio_form:
        return xml_response(200, build_confirmation_twiml(digit, call_type="frost", language=lang))
    return json_response(
        200,
        {"status": "CONFIRMED", "alert": sanitize_alert(updated, include_pii=include_pii) if updated else None},
    )


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    path = event.get("rawPath") or event.get("path") or ""
    query = event.get("queryStringParameters") or {}

    if path.endswith("/twiml"):
        # Twilio receives inline TwiML from voice.py; this fallback route must be signed,
        # otherwise guessing an alertId would reveal a farmer's name, village and audio link.
        body, _ = parse_form_or_json(event)
        if not _check_twilio_webhook_signature(event, body):
            return xml_response(403, '<?xml version="1.0" encoding="UTF-8"?><Response/>')
        return handle_twiml(query)

    body, is_form = parse_form_or_json(event)
    return handle_dtmf(body=body, query=query, is_twilio_form=is_form, event=event)
