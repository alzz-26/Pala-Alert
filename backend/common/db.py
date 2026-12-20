"""Data access layer for DynamoDB with an identical in-memory adapter for local dev/tests."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import os
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def to_dynamo(value: Any) -> Any:
    """Recursively convert floats to Decimal for DynamoDB serialization."""
    if isinstance(value, float):
        return Decimal(str(round(value, 6)))
    if isinstance(value, dict):
        return {k: to_dynamo(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [to_dynamo(v) for v in value]
    return value


def from_dynamo(value: Any) -> Any:
    """Recursively convert DynamoDB Decimals back to native ints/floats."""
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, dict):
        return {k: from_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [from_dynamo(v) for v in value]
    return value


def make_alert_id(farmer_id: str, date_str: str) -> str:
    return f"{farmer_id}#{date_str}"


def make_village_date(village: str, date_str: str) -> str:
    return f"{village.strip().lower()}#{date_str}"


class DynamoRepository:
    """Production DynamoDB storage for Farmers, Alerts, and morning Reports."""

    def __init__(
        self,
        farmers_table: str | None = None,
        alerts_table: str | None = None,
        reports_table: str | None = None,
        region_name: str | None = None,
    ) -> None:
        import boto3

        region = region_name or os.environ.get("AWS_REGION", "ap-south-1")
        ddb = boto3.resource("dynamodb", region_name=region)
        self.farmers = ddb.Table(farmers_table or os.environ.get("FARMERS_TABLE", "pala-alert-farmers"))
        self.alerts = ddb.Table(alerts_table or os.environ.get("ALERTS_TABLE", "pala-alert-alerts"))
        self.reports = ddb.Table(reports_table or os.environ.get("REPORTS_TABLE", "pala-alert-reports"))

    def list_farmers(self) -> list[dict[str, Any]]:
        resp = self.farmers.scan()
        items = from_dynamo(resp.get("Items", []))
        return sorted(items, key=lambda x: x.get("farmerId", ""))

    def get_farmer(self, farmer_id: str) -> dict[str, Any] | None:
        resp = self.farmers.get_item(Key={"farmerId": farmer_id})
        item = resp.get("Item")
        return from_dynamo(item) if item else None

    def put_farmer(self, farmer: dict[str, Any]) -> dict[str, Any]:
        self.farmers.put_item(Item=to_dynamo(farmer))
        return farmer

    def seed_farmers(self, farmers: list[dict[str, Any]]) -> int:
        count = 0
        for farmer in farmers:
            self.put_farmer(farmer)
            count += 1
        return count

    def create_alert(self, alert: dict[str, Any], force: bool = False) -> bool:
        """Create alert idempotently unless force=True (used for demo replay)."""
        from botocore.exceptions import ClientError

        item = to_dynamo(alert)
        if force:
            self.alerts.put_item(Item=item)
            return True
        try:
            self.alerts.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(alertId)",
            )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def get_alert(self, alert_id: str) -> dict[str, Any] | None:
        resp = self.alerts.get_item(Key={"alertId": alert_id})
        item = resp.get("Item")
        return from_dynamo(item) if item else None

    def list_alerts(self, date_str: str | None = None) -> list[dict[str, Any]]:
        if date_str:
            from boto3.dynamodb.conditions import Key

            resp = self.alerts.query(
                IndexName="date-index",
                KeyConditionExpression=Key("date").eq(date_str),
            )
            items = from_dynamo(resp.get("Items", []))
        else:
            resp = self.alerts.scan()
            items = from_dynamo(resp.get("Items", []))
        return sorted(items, key=lambda x: (x.get("date", ""), x.get("farmerId", "")))

    def record_call_attempt(
        self,
        alert_id: str,
        stage: str,
        attempt_number: int,
        target_name: str,
        target_phone: str,
        task_token: str,
        call_sid: str,
        audio_url: str | None,
        transcript: str,
        provider: str,
        clip_source: str,
    ) -> dict[str, Any] | None:
        alert = self.get_alert(alert_id)
        if not alert:
            return None
        now = utc_now_iso()
        history = list(alert.get("history", []))
        history.append(
            {
                "timestamp": now,
                "event": "CALL_PLACED",
                "stage": stage,
                "attemptNumber": attempt_number,
                "targetName": target_name,
                "targetPhone": target_phone,
                "provider": provider,
                "callSid": call_sid,
                "clipSource": clip_source,
            }
        )
        alert.update(
            {
                "status": "ESCALATING" if attempt_number > 1 else "CALLING",
                "currentStage": stage,
                "attempts": attempt_number,
                "activeTaskToken": task_token,
                "activeTargetName": target_name,
                "activeTargetPhone": target_phone,
                "activeCallSid": call_sid,
                "activeAudioUrl": audio_url or "",
                "activeTranscript": transcript,
                "activeProvider": provider,
                "activeClipSource": clip_source,
                "lastAttemptAt": now,
                "history": history,
            }
        )
        self.alerts.put_item(Item=to_dynamo(alert))
        return alert

    def confirm_alert(
        self,
        alert_id: str,
        stage: str | None = None,
        confirmed_by: str | None = None,
        digit: str = "1",
    ) -> dict[str, Any] | None:
        alert = self.get_alert(alert_id)
        if not alert:
            return None
        now = utc_now_iso()
        resolved_stage = stage or alert.get("currentStage", "farmer_attempt_1")
        resolved_by = confirmed_by or alert.get("activeTargetName") or alert.get("farmerName", "Farmer")
        history = list(alert.get("history", []))
        history.append(
            {
                "timestamp": now,
                "event": "CONFIRMED",
                "stage": resolved_stage,
                "confirmedBy": resolved_by,
                "digit": digit,
            }
        )
        alert.update(
            {
                "status": "CONFIRMED",
                "confirmedAt": now,
                "confirmedStage": resolved_stage,
                "confirmedBy": resolved_by,
                "activeTaskToken": "",
                "history": history,
            }
        )
        self.alerts.put_item(Item=to_dynamo(alert))
        return alert

    def mark_unreached(self, alert_id: str) -> dict[str, Any] | None:
        alert = self.get_alert(alert_id)
        if not alert:
            return None
        if alert.get("status") == "CONFIRMED":
            return alert
        now = utc_now_iso()
        history = list(alert.get("history", []))
        history.append({"timestamp": now, "event": "UNREACHED", "stage": "exhausted"})
        alert.update(
            {
                "status": "UNREACHED",
                "currentStage": "unreached",
                "activeTaskToken": "",
                "unreachedAt": now,
                "history": history,
            }
        )
        self.alerts.put_item(Item=to_dynamo(alert))
        return alert

    def save_morning_report(
        self,
        village: str,
        district: str,
        date_str: str,
        farmer_id: str,
        farmer_name: str,
        frost_observed: bool | None,
        lat: float,
        lon: float,
        status: str = "REPORTED",
        transcript: str = "",
        audio_url: str | None = None,
        phone: str = "",
        language: str = "hindi",
    ) -> dict[str, Any]:
        item = {
            "villageDate": make_village_date(village, date_str),
            "farmerId": farmer_id,
            "date": date_str,
            "village": village,
            "district": district,
            "farmerName": farmer_name,
            "phone": phone,
            "language": language,
            "lat": lat,
            "lon": lon,
            "frostObserved": frost_observed,
            "status": status,
            "transcript": transcript,
            "audioUrl": audio_url or "",
            "updatedAt": utc_now_iso(),
        }
        self.reports.put_item(Item=to_dynamo(item))
        return item

    def list_reports(self, date_str: str | None = None) -> list[dict[str, Any]]:
        resp = self.reports.scan()
        items = from_dynamo(resp.get("Items", []))
        for item in items:
            if "frostObserved" not in item:
                item["frostObserved"] = None
        if date_str:
            items = [item for item in items if item.get("date") == date_str]
        return sorted(items, key=lambda x: (x.get("village", ""), x.get("farmerId", "")))

    def clear_alerts_and_reports(self) -> dict[str, int]:
        """Delete all alerts and morning reports for a clean demo reset (keeps Farmers intact)."""
        deleted_alerts = 0
        for item in self.list_alerts():
            self.alerts.delete_item(Key={"alertId": item["alertId"]})
            deleted_alerts += 1
        deleted_reports = 0
        for item in self.list_reports():
            self.reports.delete_item(Key={"villageDate": item["villageDate"], "farmerId": item["farmerId"]})
            deleted_reports += 1
        return {"deletedAlerts": deleted_alerts, "deletedReports": deleted_reports}


class InMemoryRepository:
    """In-memory drop-in repository mirroring DynamoRepository for local dev and unit tests."""

    def __init__(self) -> None:
        self._farmers: dict[str, dict[str, Any]] = {}
        self._alerts: dict[str, dict[str, Any]] = {}
        self._reports: dict[tuple[str, str], dict[str, Any]] = {}

    def list_farmers(self) -> list[dict[str, Any]]:
        return sorted([dict(f) for f in self._farmers.values()], key=lambda x: x.get("farmerId", ""))

    def get_farmer(self, farmer_id: str) -> dict[str, Any] | None:
        item = self._farmers.get(farmer_id)
        return dict(item) if item else None

    def put_farmer(self, farmer: dict[str, Any]) -> dict[str, Any]:
        self._farmers[farmer["farmerId"]] = dict(farmer)
        return dict(farmer)

    def seed_farmers(self, farmers: list[dict[str, Any]]) -> int:
        for farmer in farmers:
            self.put_farmer(farmer)
        return len(farmers)

    def create_alert(self, alert: dict[str, Any], force: bool = False) -> bool:
        alert_id = alert["alertId"]
        if not force and alert_id in self._alerts:
            return False
        self._alerts[alert_id] = dict(alert)
        return True

    def get_alert(self, alert_id: str) -> dict[str, Any] | None:
        item = self._alerts.get(alert_id)
        return dict(item) if item else None

    def list_alerts(self, date_str: str | None = None) -> list[dict[str, Any]]:
        items = [dict(a) for a in self._alerts.values()]
        if date_str:
            items = [a for a in items if a.get("date") == date_str]
        return sorted(items, key=lambda x: (x.get("date", ""), x.get("farmerId", "")))

    def record_call_attempt(
        self,
        alert_id: str,
        stage: str,
        attempt_number: int,
        target_name: str,
        target_phone: str,
        task_token: str,
        call_sid: str,
        audio_url: str | None,
        transcript: str,
        provider: str,
        clip_source: str,
    ) -> dict[str, Any] | None:
        alert = self._alerts.get(alert_id)
        if not alert:
            return None
        now = utc_now_iso()
        history = list(alert.get("history", []))
        history.append(
            {
                "timestamp": now,
                "event": "CALL_PLACED",
                "stage": stage,
                "attemptNumber": attempt_number,
                "targetName": target_name,
                "targetPhone": target_phone,
                "provider": provider,
                "callSid": call_sid,
                "clipSource": clip_source,
            }
        )
        alert.update(
            {
                "status": "ESCALATING" if attempt_number > 1 else "CALLING",
                "currentStage": stage,
                "attempts": attempt_number,
                "activeTaskToken": task_token,
                "activeTargetName": target_name,
                "activeTargetPhone": target_phone,
                "activeCallSid": call_sid,
                "activeAudioUrl": audio_url or "",
                "activeTranscript": transcript,
                "activeProvider": provider,
                "activeClipSource": clip_source,
                "lastAttemptAt": now,
                "history": history,
            }
        )
        return dict(alert)

    def confirm_alert(
        self,
        alert_id: str,
        stage: str | None = None,
        confirmed_by: str | None = None,
        digit: str = "1",
    ) -> dict[str, Any] | None:
        alert = self._alerts.get(alert_id)
        if not alert:
            return None
        now = utc_now_iso()
        resolved_stage = stage or alert.get("currentStage", "farmer_attempt_1")
        resolved_by = confirmed_by or alert.get("activeTargetName") or alert.get("farmerName", "Farmer")
        history = list(alert.get("history", []))
        history.append(
            {
                "timestamp": now,
                "event": "CONFIRMED",
                "stage": resolved_stage,
                "confirmedBy": resolved_by,
                "digit": digit,
            }
        )
        alert.update(
            {
                "status": "CONFIRMED",
                "confirmedAt": now,
                "confirmedStage": resolved_stage,
                "confirmedBy": resolved_by,
                "activeTaskToken": "",
                "history": history,
            }
        )
        return dict(alert)

    def mark_unreached(self, alert_id: str) -> dict[str, Any] | None:
        alert = self._alerts.get(alert_id)
        if not alert:
            return None
        if alert.get("status") == "CONFIRMED":
            return dict(alert)
        now = utc_now_iso()
        history = list(alert.get("history", []))
        history.append({"timestamp": now, "event": "UNREACHED", "stage": "exhausted"})
        alert.update(
            {
                "status": "UNREACHED",
                "currentStage": "unreached",
                "activeTaskToken": "",
                "unreachedAt": now,
                "history": history,
            }
        )
        return dict(alert)

    def save_morning_report(
        self,
        village: str,
        district: str,
        date_str: str,
        farmer_id: str,
        farmer_name: str,
        frost_observed: bool | None,
        lat: float,
        lon: float,
        status: str = "REPORTED",
        transcript: str = "",
        audio_url: str | None = None,
        phone: str = "",
        language: str = "hindi",
    ) -> dict[str, Any]:
        vd = make_village_date(village, date_str)
        item = {
            "villageDate": vd,
            "farmerId": farmer_id,
            "date": date_str,
            "village": village,
            "district": district,
            "farmerName": farmer_name,
            "phone": phone,
            "language": language,
            "lat": lat,
            "lon": lon,
            "frostObserved": frost_observed,
            "status": status,
            "transcript": transcript,
            "audioUrl": audio_url or "",
            "updatedAt": utc_now_iso(),
        }
        self._reports[(vd, farmer_id)] = item
        return dict(item)

    def list_reports(self, date_str: str | None = None) -> list[dict[str, Any]]:
        items = [dict(r) for r in self._reports.values()]
        if date_str:
            items = [r for r in items if r.get("date") == date_str]
        return sorted(items, key=lambda x: (x.get("village", ""), x.get("farmerId", "")))

    def clear_alerts_and_reports(self) -> dict[str, int]:
        deleted_alerts = len(self._alerts)
        deleted_reports = len(self._reports)
        self._alerts.clear()
        self._reports.clear()
        return {"deletedAlerts": deleted_alerts, "deletedReports": deleted_reports}


_DEFAULT_LOCAL_REPO = InMemoryRepository()


def get_repository() -> DynamoRepository | InMemoryRepository:
    """Return InMemoryRepository when PALA_LOCAL_MODE=1, else DynamoRepository."""
    if os.environ.get("PALA_LOCAL_MODE") == "1":
        return _DEFAULT_LOCAL_REPO
    return DynamoRepository()
