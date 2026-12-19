"""Local development server mirroring API Gateway + Step Functions waitForTaskToken locally.

Run with: py backend/local_server.py
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

# Use in-memory repository by default for local runs unless explicitly disabled.
os.environ.setdefault("PALA_LOCAL_MODE", "1")

from common.db import get_repository  # noqa: E402
from common.http_utils import json_response  # noqa: E402
from common.security import (  # noqa: E402
    admin_key_required,
    is_admin_authenticated,
    sanitize_alert,
    sanitize_report,
)
from common.seed_data import SEED_FARMERS  # noqa: E402
from lambdas.call_callback.handler import handle_dtmf, handle_twiml  # noqa: E402
from lambdas.dashboard_api.handler import (  # noqa: E402
    build_dashboard_payload,
    build_simulator_inbox,
    lambda_handler as dashboard_handler,
)
from lambdas.frost_score.handler import run_scoring  # noqa: E402
from lambdas.mark_unreached.handler import handle_mark_unreached  # noqa: E402
from lambdas.morning_checkin.handler import run_morning_checkin  # noqa: E402
from lambdas.place_call.handler import handle_place_call  # noqa: E402

REPO = get_repository()
REPO.seed_farmers(SEED_FARMERS)

# Tracks active local Step Functions tokens -> threading.Event so Press 1 cancels escalation instantly.
_TOKEN_LOCK = threading.Lock()
_ACTIVE_EVENTS: dict[str, threading.Event] = {}
_ALERT_GENERATIONS: dict[str, int] = {}

ESCALATION_STAGES = [
    ("farmer_attempt_1", 1, "farmerName", "farmerPhone"),
    ("farmer_attempt_2", 2, "farmerName", "farmerPhone"),
    ("family_member", 3, "familyName", "familyPhone"),
    ("loudspeaker_relay", 4, "relayName", "relayPhone"),
]


def _complete_local_task(task_token: str, _output: dict[str, Any]) -> bool:
    with _TOKEN_LOCK:
        ev = _ACTIVE_EVENTS.pop(task_token, None)
    if ev:
        ev.set()
        return True
    return False


def _run_local_state_machine(payload: dict[str, Any], generation: int) -> None:
    alert_id = payload["alertId"]
    wait_seconds = max(5, int(payload.get("waitSeconds", 15)))

    for stage, attempt, name_key, phone_key in ESCALATION_STAGES:
        with _TOKEN_LOCK:
            if _ALERT_GENERATIONS.get(alert_id) != generation:
                return
        current = REPO.get_alert(alert_id)
        if not current or current.get("status") == "CONFIRMED":
            return

        token = f"local-token:{alert_id}:{stage}:{generation}"
        ev = threading.Event()
        with _TOKEN_LOCK:
            _ACTIVE_EVENTS[token] = ev

        call_event = {
            "taskToken": token,
            "stage": stage,
            "attemptNumber": attempt,
            "alertId": alert_id,
            "date": payload["date"],
            "farmerId": payload["farmerId"],
            "farmerName": payload["farmerName"],
            "targetName": payload.get(name_key, payload["farmerName"]),
            "targetPhone": payload.get(phone_key, payload["farmerPhone"]),
            "relayType": payload.get("relayType", ""),
            "village": payload["village"],
            "district": payload["district"],
            "crop": payload["crop"],
            "language": payload["language"],
            "groundMinC": payload["groundMinC"],
            "tminAirC": payload["tminAirC"],
            "riskLevel": payload["riskLevel"],
        }
        handle_place_call(call_event, repo=REPO)

        # Wait up to waitSeconds for Press 1 (waitForTaskToken + TimeoutSecondsPath).
        confirmed = ev.wait(timeout=wait_seconds)
        with _TOKEN_LOCK:
            _ACTIVE_EVENTS.pop(token, None)
            if _ALERT_GENERATIONS.get(alert_id) != generation:
                return
        if confirmed:
            return
        check = REPO.get_alert(alert_id)
        if check and check.get("status") == "CONFIRMED":
            return

    # All 4 escalation steps timed out -> MarkUnreached.
    handle_mark_unreached({"alertId": alert_id}, repo=REPO)


def _start_local_escalation(_arn: str, exec_name: str, payload: dict[str, Any]) -> str:
    alert_id = payload["alertId"]
    with _TOKEN_LOCK:
        gen = _ALERT_GENERATIONS.get(alert_id, 0) + 1
        _ALERT_GENERATIONS[alert_id] = gen
    thread = threading.Thread(
        target=_run_local_state_machine,
        args=(payload, gen),
        daemon=True,
    )
    thread.start()
    return f"local-sfn:{exec_name}"


class LocalApiHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[pala-local] {self.address_string()} - {fmt % args}")

    def _send_lambda_response(self, resp: dict[str, Any]) -> None:
        status = int(resp.get("statusCode", 200))
        headers = resp.get("headers") or {}
        body = resp.get("body", "")
        raw = body.encode("utf-8") if isinstance(body, str) else body

        self.send_response(status)
        for key, val in headers.items():
            self.send_header(key, val)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self) -> str:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return ""
        return self.rfile.read(length).decode("utf-8", errors="replace")

    def _query_dict(self, parsed_url: Any) -> dict[str, str]:
        qs = parse_qs(parsed_url.query, keep_blank_values=True)
        return {k: v[0] if v else "" for k, v in qs.items()}

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type,Authorization,X-Admin-Key")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,PUT,DELETE,OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = self._query_dict(parsed)


        if path.endswith("/api/calls/twiml"):
            self._send_lambda_response(handle_twiml(query, repo=REPO))
            return

        if path.endswith("/api/dashboard"):
            include_pii = is_admin_authenticated(dict(self.headers))
            payload = build_dashboard_payload(
                date_str=query.get("date") or None,
                repo=REPO,
                include_pii=include_pii,
            )
            self._send_lambda_response(json_response(200, payload))
            return

        if path.endswith("/api/simulator/inbox"):
            include_pii = is_admin_authenticated(dict(self.headers))
            payload = build_simulator_inbox(repo=REPO, include_pii=include_pii)
            self._send_lambda_response(json_response(200, payload))
            return

        event = {
            "rawPath": path,
            "queryStringParameters": query,
            "requestContext": {"http": {"method": "GET"}},
            "headers": dict(self.headers),
        }
        self._send_lambda_response(dashboard_handler(event, None))

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = self._query_dict(parsed)
        raw_body = self._read_body()
        content_type = (self.headers.get("Content-Type") or "").lower()

        headers_dict = dict(self.headers)
        if path.endswith("/api/run-scoring"):
            if not is_admin_authenticated(headers_dict):
                self._send_lambda_response(json_response(401, {"error": "Admin API key required"}))
                return
            body = json.loads(raw_body) if raw_body.strip() else {}
            res = run_scoring(
                mode=body.get("mode", "replay"),
                target_date=body.get("targetDate"),
                wait_seconds=body.get("waitSeconds", 15),
                force=bool(body.get("force", True)),
                include_medium=bool(body.get("includeMedium", False)),
                farmer_ids=body.get("farmerIds"),
                repo=REPO,
                starter=_start_local_escalation,
            )
            include_pii = is_admin_authenticated(headers_dict)
            res["alerts"] = [sanitize_alert(a, include_pii=include_pii) for a in res["alerts"]]
            self._send_lambda_response(json_response(200, res))
            return

        if path.endswith("/api/run-checkin"):
            if not is_admin_authenticated(headers_dict):
                self._send_lambda_response(json_response(401, {"error": "Admin API key required"}))
                return
            body = json.loads(raw_body) if raw_body.strip() else {}
            res = run_morning_checkin(target_date=body.get("targetDate"), repo=REPO)
            include_pii = is_admin_authenticated(headers_dict)
            res["reports"] = [sanitize_report(r, include_pii=include_pii) for r in res["reports"]]
            self._send_lambda_response(json_response(200, res))
            return

        if path.endswith("/api/calls/twiml"):
            self._send_lambda_response(handle_twiml(query, repo=REPO))
            return

        if path.endswith("/api/calls/dtmf"):
            is_form = "application/x-www-form-urlencoded" in content_type or (
                "=" in raw_body and not raw_body.strip().startswith("{")
            )
            if is_form:
                parsed_form = parse_qs(raw_body, keep_blank_values=True)
                body = {k: v[0] if len(v) == 1 else v for k, v in parsed_form.items()}
            else:
                body = json.loads(raw_body) if raw_body.strip() else {}
            event = {
                "rawPath": path,
                "rawQueryString": parsed.query,
                "queryStringParameters": query,
                "headers": headers_dict,
                "requestContext": {"http": {"method": "POST"}},
            }
            resp = handle_dtmf(
                body=body,
                query=query,
                is_twilio_form=is_form,
                repo=REPO,
                task_completer=_complete_local_task,
                event=event,
            )
            self._send_lambda_response(resp)
            return

        event = {
            "rawPath": path,
            "queryStringParameters": query,
            "body": raw_body,
            "requestContext": {"http": {"method": "POST"}},
            "headers": dict(self.headers),
        }
        self._send_lambda_response(dashboard_handler(event, None))

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        raw_body = self._read_body()
        event = {
            "rawPath": parsed.path,
            "queryStringParameters": self._query_dict(parsed),
            "body": raw_body,
            "requestContext": {"http": {"method": "PUT"}},
            "headers": dict(self.headers),
        }
        self._send_lambda_response(dashboard_handler(event, None))


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    # Listen on this machine only, so nobody else on shared Wi-Fi can reach the dev server.
    host = os.environ.get("HOST", "127.0.0.1")
    server = ThreadingHTTPServer((host, port), LocalApiHandler)
    print(f"Pala Alert local API running on http://localhost:{port}")
    print(f"Seeded {len(REPO.list_farmers())} farmers across Jalandhar, Bharatpur, Hanumangarh")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down local API.")


if __name__ == "__main__":
    main()
