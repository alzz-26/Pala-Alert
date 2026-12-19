"""HTTP API Gateway v2 helpers for JSON, base64 Twilio forms, and CORS responses."""

from __future__ import annotations

import base64
import json
from typing import Any
from urllib.parse import parse_qs

CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,Authorization,X-Admin-Key",
    "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
}


def json_response(status_code: int, payload: Any) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {**CORS_HEADERS, "Content-Type": "application/json"},
        "body": json.dumps(payload, default=str),
    }


def xml_response(status_code: int, xml_body: str) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {**CORS_HEADERS, "Content-Type": "application/xml; charset=utf-8"},
        "body": xml_body,
    }


def get_raw_body(event: dict[str, Any]) -> str:
    body = event.get("body") or ""
    if event.get("isBase64Encoded") and isinstance(body, str):
        return base64.b64decode(body).decode("utf-8", errors="replace")
    return body if isinstance(body, str) else json.dumps(body)


def parse_json_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = get_raw_body(event).strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def parse_form_or_json(event: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Return (parsed_dict, is_form_encoded) to support both Twilio webhooks and JSON clients."""
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    content_type = headers.get("content-type", "").lower()
    raw = get_raw_body(event).strip()
    if not raw:
        return {}, "application/x-www-form-urlencoded" in content_type

    if "application/x-www-form-urlencoded" in content_type or ("=" in raw and not raw.startswith("{")):
        parsed_qs = parse_qs(raw, keep_blank_values=True)
        return {k: v[0] if len(v) == 1 else v for k, v in parsed_qs.items()}, True

    try:
        data = json.loads(raw)
        return (data if isinstance(data, dict) else {}), False
    except json.JSONDecodeError:
        return {}, False
