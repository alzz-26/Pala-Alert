"""MarkUnreached Lambda: terminal Step Functions state when every escalation step expires."""

from __future__ import annotations

from typing import Any

from common.db import get_repository


def handle_mark_unreached(event: dict[str, Any], repo: Any = None) -> dict[str, Any]:
    repository = repo or get_repository()
    alert_id = event["alertId"]
    updated = repository.mark_unreached(alert_id)
    return {
        "alertId": alert_id,
        "status": (updated or {}).get("status", "UNREACHED"),
    }


def lambda_handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    return handle_mark_unreached(event)
