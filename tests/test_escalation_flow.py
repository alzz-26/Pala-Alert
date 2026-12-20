"""Unit tests for idempotent alert creation, escalation ladder, Press 1 callbacks, and 7 AM reports."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest

os.environ["PALA_LOCAL_MODE"] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from common.db import InMemoryRepository, make_alert_id  # noqa: E402
from common.seed_data import SEED_FARMERS  # noqa: E402
from common.voice import render_script  # noqa: E402
from lambdas.call_callback.handler import handle_dtmf, handle_twiml  # noqa: E402
from lambdas.mark_unreached.handler import handle_mark_unreached  # noqa: E402
from lambdas.place_call.handler import handle_place_call  # noqa: E402


class TestEscalationFlow(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = InMemoryRepository()
        self.repo.seed_farmers(SEED_FARMERS[:3])
        self.farmer = self.repo.get_farmer("F001")
        self.alert_id = make_alert_id("F001", "2023-01-16")
        self.repo.create_alert(
            {
                "alertId": self.alert_id,
                "date": "2023-01-16",
                "farmerId": "F001",
                "farmerName": self.farmer["name"],
                "farmerPhone": self.farmer["phone"],
                "village": self.farmer["village"],
                "district": self.farmer["district"],
                "crop": "potato",
                "language": "hindi",
                "riskLevel": "HIGH",
                "tminAirC": 0.4,
                "groundMinC": -1.96,
                "status": "PENDING_CALL",
                "currentStage": "queued",
                "attempts": 0,
                "history": [],
            }
        )

    def test_idempotent_alert_creation_prevents_duplicates(self) -> None:
        dup_created = self.repo.create_alert({"alertId": self.alert_id, "date": "2023-01-16"}, force=False)
        self.assertFalse(dup_created)

    def test_place_call_and_press_1_completes_step_function_token(self) -> None:
        handle_place_call(
            {
                "alertId": self.alert_id,
                "taskToken": "tok-abc-123",
                "stage": "farmer_attempt_1",
                "attemptNumber": 1,
                "farmerId": "F001",
                "farmerName": self.farmer["name"],
                "targetName": self.farmer["name"],
                "targetPhone": self.farmer["phone"],
                "village": self.farmer["village"],
                "crop": "potato",
                "language": "hindi",
                "groundMinC": -1.96,
                "date": "2023-01-16",
            },
            repo=self.repo,
        )

        # Verify TwiML includes explicit DTMF Gather and village fallback
        twiml_resp = handle_twiml({"alertId": self.alert_id, "stage": "farmer_attempt_1"}, repo=self.repo)
        self.assertEqual(twiml_resp["statusCode"], 200)
        self.assertIn('input="dtmf" numDigits="1"', twiml_resp["body"])
        self.assertIn("Kartarpur", twiml_resp["body"])

        # Simulate Twilio DTMF webhook pressing 1
        completed: list[tuple[str, dict]] = []
        dtmf_resp = handle_dtmf(
            body={"Digits": "1"},
            query={"alertId": self.alert_id, "stage": "farmer_attempt_1", "callType": "frost"},
            is_twilio_form=True,
            repo=self.repo,
            task_completer=lambda tok, out: completed.append((tok, out)),
        )
        self.assertEqual(dtmf_resp["statusCode"], 200)
        self.assertIn("<Response>", dtmf_resp["body"])
        self.assertEqual(len(completed), 1)
        self.assertEqual(completed[0][0], "tok-abc-123")
        self.assertTrue(completed[0][1]["confirmed"])

        alert = self.repo.get_alert(self.alert_id)
        self.assertEqual(alert["status"], "CONFIRMED")
        self.assertEqual(alert["confirmedStage"], "farmer_attempt_1")

    def test_unanswered_escalation_marks_unreached(self) -> None:
        res = handle_mark_unreached({"alertId": self.alert_id}, repo=self.repo)
        self.assertEqual(res["status"], "UNREACHED")
        self.assertEqual(self.repo.get_alert(self.alert_id)["status"], "UNREACHED")

    def test_morning_checkin_reports_do_not_overwrite_same_village(self) -> None:
        handle_dtmf(
            body={"digit": "1", "callType": "checkin", "farmerId": "F001", "village": "Kartarpur", "date": "2023-01-16"},
            query={},
            is_twilio_form=False,
            repo=self.repo,
        )
        handle_dtmf(
            body={"digit": "2", "callType": "checkin", "farmerId": "F002", "village": "Kartarpur", "date": "2023-01-16"},
            query={},
            is_twilio_form=False,
            repo=self.repo,
        )
        reports = self.repo.list_reports(date_str="2023-01-16")
        self.assertEqual(len(reports), 2)
        by_farmer = {r["farmerId"]: r["frostObserved"] for r in reports}
        self.assertTrue(by_farmer["F001"])
        self.assertFalse(by_farmer["F002"])

    def test_hindi_family_script_uses_hindi_crop_names(self) -> None:
        _, potato_script = render_script("hindi", "family_member", "potato", "Gurpreet Singh", "Harjinder Kaur", "Kartarpur")
        self.assertIn("आलू", potato_script)
        self.assertNotIn("potato", potato_script.lower())

        _, mustard_script = render_script("hindi", "family_member", "mustard", "Rameshwar Jat", "Savitri Devi", "Kumher")
        self.assertIn("सरसों", mustard_script)
        self.assertNotIn("mustard", mustard_script.lower())

    def test_asl_state_machine_is_valid_json(self) -> None:
        asl_path = ROOT / "statemachine" / "escalation.asl.json"
        asl = json.loads(asl_path.read_text(encoding="utf-8"))
        self.assertEqual(asl["StartAt"], "CallFarmerAttempt1")
        for state in ("CallFarmerAttempt1", "CallFarmerAttempt2", "CallFamilyMember", "CallLoudspeakerRelay"):
            self.assertIn(state, asl["States"])
            self.assertEqual(asl["States"][state]["TimeoutSecondsPath"], "$.waitSeconds")


if __name__ == "__main__":
    unittest.main()
