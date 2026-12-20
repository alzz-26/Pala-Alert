"""Security helpers: admin API key auth, PII phone masking, Twilio HMAC-SHA1 & allowlist."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import json
import logging
import secrets
from typing import Any

logger = logging.getLogger(__name__)
_twilio_ssm_cache: dict[str, str] | None = None
_api_base_url_cache: str | None = None


def get_admin_api_key() -> str:
    return os.environ.get("ADMIN_API_KEY", "").strip()


def _get_header(headers: dict[str, Any] | None, name: str) -> str:
    if not headers:
        return ""
    target = name.lower()
    for key, val in headers.items():
        if key.lower() == target:
            return str(val or "").strip()
    return ""


def _is_local_mode() -> bool:
    return os.environ.get("PALA_LOCAL_MODE") == "1"


def is_admin_authenticated(headers: dict[str, Any] | None) -> bool:
    """Return True when the X-Admin-Key header matches ADMIN_API_KEY (constant-time compare).

    Fails closed: on AWS with no ADMIN_API_KEY configured, nobody is an admin, so a deploy
    that forgets the key is read-only instead of open. Only local mode allows keyless access.
    """
    expected = get_admin_api_key()
    if not expected:
        return _is_local_mode()
    provided = _get_header(headers, "x-admin-key")
    if not provided:
        auth = _get_header(headers, "authorization")
        if auth.lower().startswith("bearer "):
            provided = auth[7:].strip()
    return bool(provided) and secrets.compare_digest(provided, expected)


def admin_key_required() -> bool:
    """An admin key is required everywhere except keyless local development."""
    return bool(get_admin_api_key()) or not _is_local_mode()


def mask_phone(phone: str | None) -> str:
    """Mask phone numbers in public API responses while keeping country code and last 4 digits."""
    if not phone:
        return ""
    cleaned = str(phone).strip()
    if len(cleaned) <= 4:
        return "••••"
    prefix = cleaned[:3] if cleaned.startswith("+") else ""
    last4 = cleaned[-4:]
    hidden_count = max(4, len(cleaned) - len(prefix) - 4)
    return f"{prefix}{'•' * min(hidden_count, 6)}{last4}"


def sanitize_farmer(farmer: dict[str, Any], include_pii: bool) -> dict[str, Any]:
    out = dict(farmer)
    if not include_pii:
        for field in ("phone", "familyPhone", "relayPhone"):
            if field in out:
                out[field] = mask_phone(out.get(field))
    return out


def sanitize_alert(alert: dict[str, Any], include_pii: bool) -> dict[str, Any]:
    out = dict(alert)
    # Never expose Step Functions task tokens over any public or dashboard GET endpoint.
    out.pop("activeTaskToken", None)
    if not include_pii:
        for field in ("farmerPhone", "familyPhone", "relayPhone", "activeTargetPhone"):
            if field in out:
                out[field] = mask_phone(out.get(field))
        if isinstance(out.get("history"), list):
            safe_hist = []
            for entry in out["history"]:
                item = dict(entry)
                if "targetPhone" in item:
                    item["targetPhone"] = mask_phone(item.get("targetPhone"))
                safe_hist.append(item)
            out["history"] = safe_hist
    return out


def sanitize_report(report: dict[str, Any], include_pii: bool) -> dict[str, Any]:
    out = dict(report)
    if not include_pii and "phone" in out:
        out["phone"] = mask_phone(out.get("phone"))
    return out


def sanitize_inbox_call(call: dict[str, Any], include_pii: bool) -> dict[str, Any]:
    out = dict(call)
    if not include_pii and "targetPhone" in out:
        out["targetPhone"] = mask_phone(out.get("targetPhone"))
    return out


def normalize_e164(phone: str) -> str:
    raw = str(phone or "").strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    if not digits:
        return ""
    return f"+{digits}"


def is_number_allowed_for_twilio(to_phone: str) -> bool:
    """Enforce optional TWILIO_ALLOWED_NUMBERS comma-separated allowlist for outbound calls."""
    allowlist_raw = os.environ.get("TWILIO_ALLOWED_NUMBERS", "").strip()
    if not allowlist_raw:
        return True
    allowed = {normalize_e164(item) for item in allowlist_raw.split(",") if item.strip()}
    return normalize_e164(to_phone) in allowed


def verify_twilio_signature(
    auth_token: str,
    full_url: str,
    post_params: dict[str, Any],
    signature: str | None,
) -> bool:
    """Validate Twilio X-Twilio-Signature using HMAC-SHA1 and constant-time comparison."""
    if not auth_token or not signature or not full_url:
        return False
    concat = full_url + "".join(
        f"{k}{post_params[k]}" for k in sorted(post_params.keys())
    )
    digest = hmac.new(auth_token.encode("utf-8"), concat.encode("utf-8"), hashlib.sha1).digest()
    expected = base64.b64encode(digest).decode("ascii")
    return hmac.compare_digest(expected, signature.strip())


def sign_call_token(auth_token: str, farmer_id: str, date_str: str, stage: str, call_type: str) -> str:
    """Create a per-call HMAC-SHA256 webhook capability token for Twilio trial sandboxes."""
    if not auth_token:
        return ""
    msg = f"{farmer_id}|{date_str}|{stage}|{call_type}".encode("utf-8")
    return hmac.new(auth_token.encode("utf-8"), msg, hashlib.sha256).hexdigest()[:24]


def verify_call_token(
    auth_token: str,
    farmer_id: str,
    date_str: str,
    stage: str,
    call_type: str,
    provided_token: str | None,
) -> bool:
    """Constant-time verification of the per-call HMAC-SHA256 webhook capability token."""
    if not auth_token or not provided_token:
        return False
    expected = sign_call_token(auth_token, farmer_id, date_str, stage, call_type)
    return hmac.compare_digest(expected, provided_token.strip())


def reconstruct_request_url(event: dict[str, Any]) -> str:
    """Reconstruct exact public HTTPS URL requested by Twilio on API Gateway HTTP API v2."""
    headers = event.get("headers") or {}
    proto = _get_header(headers, "x-forwarded-proto") or "https"
    host = _get_header(headers, "host") or event.get("requestContext", {}).get("domainName", "")
    raw_path = event.get("rawPath") or event.get("path") or ""
    raw_query = event.get("rawQueryString") or ""

    if host:
        base = f"{proto}://{host}{raw_path}"
        return f"{base}?{raw_query}" if raw_query else base

    # Fallback to configured PUBLIC_API_BASE_URL when invoked outside API Gateway.
    public_base = os.environ.get("PUBLIC_API_BASE_URL", "").rstrip("/")
    if not public_base:
        return ""
    # Avoid duplicating stage prefix if raw_path starts with /prod/api/...
    if "/api/" in raw_path:
        suffix = raw_path[raw_path.index("/api/") :]
    else:
        suffix = raw_path
    full = f"{public_base}{suffix}"
    return f"{full}?{raw_query}" if raw_query else full


def get_twilio_credentials() -> dict[str, str]:
    """Return Twilio accountSid / authToken / fromNumber.

    On AWS with VOICE_PROVIDER=twilio they are read once per cold start from the encrypted
    SSM SecureString named by TWILIO_SSM_PARAMETER (JSON: accountSid, authToken, fromNumber),
    so the auth token never sits in plain Lambda environment variables. Locally they come
    from .env (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER). If SSM can't be
    read, all three are empty: no calls are placed and Twilio webhooks are refused.
    """
    global _twilio_ssm_cache
    param_name = os.environ.get("TWILIO_SSM_PARAMETER", "").strip()
    use_ssm = (
        bool(param_name)
        and not _is_local_mode()
        and os.environ.get("VOICE_PROVIDER", "simulator").lower() == "twilio"
    )
    if not use_ssm:
        return {
            "accountSid": os.environ.get("TWILIO_ACCOUNT_SID", "").strip(),
            "authToken": os.environ.get("TWILIO_AUTH_TOKEN", "").strip(),
            "fromNumber": os.environ.get("TWILIO_FROM_NUMBER", "").strip(),
        }
    if _twilio_ssm_cache is None:
        try:
            import boto3

            resp = boto3.client("ssm").get_parameter(Name=param_name, WithDecryption=True)
            data = json.loads(resp["Parameter"]["Value"])
            _twilio_ssm_cache = {
                key: str(data.get(key, "")).strip() for key in ("accountSid", "authToken", "fromNumber")
            }
        except Exception:  # noqa: BLE001 - fail closed on any SSM/JSON error
            logger.exception("Could not load Twilio credentials from SSM parameter %s", param_name)
            return {"accountSid": "", "authToken": "", "fromNumber": ""}
    return dict(_twilio_ssm_cache)


def get_api_base_url() -> str:
    """Return the public API Gateway base URL from env or SSM String parameter (cached)."""
    global _api_base_url_cache
    direct = os.environ.get("PUBLIC_API_BASE_URL", "").strip().rstrip("/")
    if direct:
        return direct
    if _api_base_url_cache is not None:
        return _api_base_url_cache
    param_name = os.environ.get("API_BASE_URL_SSM_PARAM", "").strip()
    if not param_name or _is_local_mode():
        return ""
    try:
        import boto3

        resp = boto3.client("ssm").get_parameter(Name=param_name, WithDecryption=False)
        _api_base_url_cache = str(resp["Parameter"]["Value"]).strip().rstrip("/")
        return _api_base_url_cache
    except Exception:  # noqa: BLE001
        logger.exception("Could not load API base URL from SSM parameter %s", param_name)
        return ""
