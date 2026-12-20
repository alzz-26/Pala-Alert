"""Security, offline replay, and honest voice-clip tests for Pala Alert."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from common import frost_model, security, voice  # noqa: E402
from common.db import InMemoryRepository, make_alert_id  # noqa: E402
from common.seed_data import SEED_FARMERS  # noqa: E402
from lambdas.call_callback.handler import handle_dtmf  # noqa: E402
from lambdas.call_callback.handler import lambda_handler as callback_handler  # noqa: E402
from lambdas.dashboard_api.handler import lambda_handler as dashboard_handler  # noqa: E402
from lambdas.frost_score.handler import lambda_handler as frost_score_handler  # noqa: E402
from lambdas.morning_checkin.handler import lambda_handler as checkin_handler  # noqa: E402


def _sign_twilio(auth_token: str, url: str, params: dict[str, str]) -> str:
    concat = url + "".join(f"{k}{params[k]}" for k in sorted(params.keys()))
    digest = hmac.new(auth_token.encode("utf-8"), concat.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode("ascii")


class TestSecurityAndHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = InMemoryRepository()
        self.repo.seed_farmers(SEED_FARMERS[:2])
        self.alert_id = make_alert_id("F001", "2023-01-16")
        self.repo.create_alert(
            {
                "alertId": self.alert_id,
                "date": "2023-01-16",
                "farmerId": "F001",
                "farmerName": "Gurpreet Singh",
                "farmerPhone": "+919876543210",
                "activeTargetName": "Gurpreet Singh",
                "activeTargetPhone": "+919876543210",
                "activeTaskToken": "secret-sfn-token",
                "village": "Kartarpur",
                "district": "Jalandhar",
                "crop": "potato",
                "language": "punjabi",
                "riskLevel": "HIGH",
                "status": "CALLING",
                "currentStage": "farmer_attempt_1",
                "attempts": 1,
                "history": [{"event": "CALL_PLACED", "targetPhone": "+919876543210"}],
            }
        )

    def test_admin_key_gates_mutating_endpoints_and_masks_public_phones(self) -> None:
        with patch.dict(os.environ, {"ADMIN_API_KEY": "super-secret-key", "PALA_LOCAL_MODE": "1"}):
            # 1. Public GET /api/dashboard masks phone numbers & strips task token
            pub_event = {
                "rawPath": "/api/dashboard",
                "headers": {},
                "requestContext": {"http": {"method": "GET"}},
            }
            resp = dashboard_handler(pub_event, None, repo_override=self.repo)
            self.assertEqual(resp["statusCode"], 200)
            data = json.loads(resp["body"])
            self.assertTrue(data["auth"]["adminRequired"])
            self.assertFalse(data["auth"]["adminAuthenticated"])
            self.assertIn("••••", data["farmers"][0]["phone"])
            self.assertIn("••••", data["alerts"][0]["farmerPhone"])
            self.assertNotIn("activeTaskToken", data["alerts"][0])

            # 2. Unauthenticated POST /api/farmers is rejected with 401
            add_event = {
                "rawPath": "/api/farmers",
                "headers": {},
                "body": json.dumps({"name": "Stranger", "phone": "+919999999999"}),
                "requestContext": {"http": {"method": "POST"}},
            }
            add_resp = dashboard_handler(add_event, None, repo_override=self.repo)
            self.assertEqual(add_resp["statusCode"], 401)

            # 3. Unauthenticated POST /api/run-scoring and /api/run-checkin are rejected with 401
            run_event = {
                "rawPath": "/api/run-scoring",
                "headers": {},
                "body": json.dumps({"mode": "replay"}),
                "requestContext": {"http": {"method": "POST"}},
            }
            self.assertEqual(frost_score_handler(run_event, None)["statusCode"], 401)
            self.assertEqual(checkin_handler(run_event, None)["statusCode"], 401)

            # 4. Authenticated admin request succeeds and returns unmasked phones
            authed_get = {
                "rawPath": "/api/farmers",
                "headers": {"X-Admin-Key": "super-secret-key"},
                "requestContext": {"http": {"method": "GET"}},
            }
            authed_resp = dashboard_handler(authed_get, None, repo_override=self.repo)
            self.assertEqual(authed_resp["statusCode"], 200)
            authed_data = json.loads(authed_resp["body"])
            self.assertFalse(authed_data["masked"])
            self.assertEqual(authed_data["farmers"][0]["phone"], SEED_FARMERS[0]["phone"])

            authed_add = {**add_event, "headers": {"X-Admin-Key": "super-secret-key"}}
            self.assertEqual(dashboard_handler(authed_add, None, repo_override=self.repo)["statusCode"], 201)

    def test_twilio_hmac_signature_accepts_valid_and_rejects_forged(self) -> None:
        auth_token = "test-twilio-auth-token-123"
        raw_path = "/prod/api/calls/dtmf"
        raw_query = f"alertId={self.alert_id}&stage=farmer_attempt_1&callType=frost"
        url = f"https://example.execute-api.ap-south-1.amazonaws.com{raw_path}?{raw_query}"
        form_params = {"Digits": "1", "CallSid": "CA123456"}
        valid_sig = _sign_twilio(auth_token, url, form_params)

        with patch.dict(os.environ, {"TWILIO_AUTH_TOKEN": auth_token, "PALA_LOCAL_MODE": "0"}):
            # Forged signature -> 403 Forbidden
            forged_event = {
                "rawPath": raw_path,
                "rawQueryString": raw_query,
                "headers": {
                    "host": "example.execute-api.ap-south-1.amazonaws.com",
                    "x-forwarded-proto": "https",
                    "x-twilio-signature": "forged-signature==",
                },
            }
            forged_resp = handle_dtmf(
                body=form_params,
                query={"alertId": self.alert_id, "stage": "farmer_attempt_1", "callType": "frost"},
                is_twilio_form=True,
                repo=self.repo,
                event=forged_event,
            )
            self.assertEqual(forged_resp["statusCode"], 403)
            self.assertEqual(self.repo.get_alert(self.alert_id)["status"], "CALLING")

            # Valid Twilio HMAC-SHA1 signature -> 200 & completes task token
            completed = []
            valid_event = {
                **forged_event,
                "headers": {
                    **forged_event["headers"],
                    "x-twilio-signature": valid_sig,
                },
            }
            ok_resp = handle_dtmf(
                body=form_params,
                query={"alertId": self.alert_id, "stage": "farmer_attempt_1", "callType": "frost"},
                is_twilio_form=True,
                repo=self.repo,
                task_completer=lambda tok, out: completed.append((tok, out)),
                event=valid_event,
            )
            self.assertEqual(ok_resp["statusCode"], 200)
            self.assertEqual(len(completed), 1)
            self.assertEqual(completed[0][0], "secret-sfn-token")
            self.assertEqual(self.repo.get_alert(self.alert_id)["status"], "CONFIRMED")

    def test_unauthenticated_json_dtmf_spoof_is_rejected_when_admin_key_set(self) -> None:
        with patch.dict(os.environ, {"ADMIN_API_KEY": "secret-123", "PALA_LOCAL_MODE": "1"}):
            resp = handle_dtmf(
                body={"alertId": self.alert_id, "digit": "1", "callType": "frost"},
                query={},
                is_twilio_form=False,
                repo=self.repo,
                event={"headers": {}},
            )
            self.assertEqual(resp["statusCode"], 401)
            self.assertEqual(self.repo.get_alert(self.alert_id)["status"], "CALLING")

    def test_aws_deploy_without_admin_key_is_read_only(self) -> None:
        # A deploy that forgets AdminApiKey must fail closed, not open.
        with patch.dict(os.environ, {"ADMIN_API_KEY": "", "PALA_LOCAL_MODE": "0", "VOICE_PROVIDER": "twilio"}):
            self.assertTrue(security.admin_key_required())
            self.assertFalse(security.is_admin_authenticated({}))
            self.assertFalse(security.is_admin_authenticated({"X-Admin-Key": "anything"}))

            add_event = {
                "rawPath": "/prod/api/farmers",
                "headers": {},
                "body": json.dumps({"name": "Stranger", "phone": "+15550001111"}),
                "requestContext": {"http": {"method": "POST"}},
            }
            self.assertEqual(dashboard_handler(add_event, None, repo_override=self.repo)["statusCode"], 401)

            run_event = {
                "rawPath": "/prod/api/run-scoring",
                "headers": {},
                "body": json.dumps({"mode": "replay"}),
                "requestContext": {"http": {"method": "POST"}},
            }
            self.assertEqual(frost_score_handler(run_event, None)["statusCode"], 401)
            self.assertEqual(checkin_handler(run_event, None)["statusCode"], 401)

            press = handle_dtmf(
                body={"alertId": self.alert_id, "digit": "1", "callType": "frost"},
                query={},
                is_twilio_form=False,
                repo=self.repo,
                event={"headers": {}},
            )
            self.assertEqual(press["statusCode"], 401)
            self.assertEqual(self.repo.get_alert(self.alert_id)["status"], "CALLING")

            pub = dashboard_handler(
                {"rawPath": "/prod/api/farmers", "headers": {}, "requestContext": {"http": {"method": "GET"}}},
                None,
                repo_override=self.repo,
            )
            self.assertTrue(json.loads(pub["body"])["masked"])

    def test_local_mode_without_admin_key_stays_open_for_development(self) -> None:
        with patch.dict(os.environ, {"ADMIN_API_KEY": "", "PALA_LOCAL_MODE": "1"}):
            self.assertFalse(security.admin_key_required())
            self.assertTrue(security.is_admin_authenticated({}))

    def test_unsigned_twiml_request_cannot_read_farmer_details(self) -> None:
        # Guessing an alertId must not reveal a farmer's name, village or audio link.
        with patch.dict(os.environ, {"TWILIO_AUTH_TOKEN": "tok", "PALA_LOCAL_MODE": "0"}):
            for method in ("GET", "POST"):
                resp = callback_handler(
                    {
                        "rawPath": "/prod/api/calls/twiml",
                        "headers": {},
                        "queryStringParameters": {"alertId": self.alert_id},
                        "requestContext": {"http": {"method": method}},
                    },
                    None,
                )
                self.assertEqual(resp["statusCode"], 403)
                self.assertNotIn("Gurpreet", resp["body"])

    def test_twilio_credentials_load_from_ssm_once_and_fail_closed(self) -> None:
        aws_env = {"TWILIO_SSM_PARAMETER": "/pala-alert/twilio", "VOICE_PROVIDER": "twilio", "PALA_LOCAL_MODE": "0"}
        ssm = MagicMock()
        ssm.get_parameter.return_value = {
            "Parameter": {"Value": json.dumps({"accountSid": "AC1", "authToken": "tok", "fromNumber": "+15550001111"})}
        }
        fake_boto3 = MagicMock()
        fake_boto3.client.return_value = ssm
        with patch.dict(os.environ, aws_env), patch.dict(sys.modules, {"boto3": fake_boto3}), patch.object(
            security, "_twilio_ssm_cache", None
        ):
            os.environ.pop("TWILIO_AUTH_TOKEN", None)
            creds = security.get_twilio_credentials()
            self.assertEqual(creds, {"accountSid": "AC1", "authToken": "tok", "fromNumber": "+15550001111"})
            security.get_twilio_credentials()
            ssm.get_parameter.assert_called_once_with(Name="/pala-alert/twilio", WithDecryption=True)

        # SSM unreachable -> empty credentials -> Twilio webhooks refused (fail closed).
        ssm.get_parameter.side_effect = RuntimeError("AccessDenied")
        with patch.dict(os.environ, aws_env), patch.dict(sys.modules, {"boto3": fake_boto3}), patch.object(
            security, "_twilio_ssm_cache", None
        ):
            self.assertEqual(security.get_twilio_credentials()["authToken"], "")
            resp = callback_handler(
                {"rawPath": "/prod/api/calls/dtmf", "headers": {}, "body": "Digits=1",
                 "queryStringParameters": {"alertId": self.alert_id},
                 "requestContext": {"http": {"method": "POST"}}},
                None,
            )
            self.assertIn(resp["statusCode"], (401, 403))
            self.assertEqual(self.repo.get_alert(self.alert_id)["status"], "CALLING")

        # Simulator deploys never touch SSM.
        fake_boto3.reset_mock()
        with patch.dict(os.environ, {**aws_env, "VOICE_PROVIDER": "simulator"}), patch.dict(
            sys.modules, {"boto3": fake_boto3}
        ), patch.object(security, "_twilio_ssm_cache", None):
            security.get_twilio_credentials()
            fake_boto3.client.assert_not_called()

    def test_twilio_allowlist_blocks_unlisted_numbers(self) -> None:
        with patch.dict(os.environ, {"TWILIO_ALLOWED_NUMBERS": "+919876543210, +919811112222"}):
            self.assertTrue(security.is_number_allowed_for_twilio("+919876543210"))
            self.assertTrue(security.is_number_allowed_for_twilio("+91 98111 12222"))
            self.assertFalse(security.is_number_allowed_for_twilio("+919999999999"))

    def test_offline_jan_2023_replay_runs_with_zero_network_calls(self) -> None:
        # Patch urlopen to blow up if any live HTTP request is attempted during Jan 16 2023 replay.
        with patch.object(frost_model, "urlopen", side_effect=AssertionError("Network should not be called!")):
            for farmer in SEED_FARMERS:
                res = frost_model.assess_location(
                    lat=farmer["lat"],
                    lon=farmer["lon"],
                    crop=farmer["crop"],
                    target_date="2023-01-16",
                    historical=True,
                )
                self.assertEqual(res.source, "open-meteo-archive-bundled")
                self.assertIn(res.risk_level, ("HIGH", "MEDIUM", "LOW"))

    def test_hindi_and_english_scripts_never_claim_recorded_voice_locally(self) -> None:
        with patch.dict(os.environ, {"PALA_LOCAL_MODE": "1"}):
            _, hindi = voice.render_script("hindi", "farmer_attempt_1", "potato", "Gurpreet", "Gurpreet", "Kartarpur", 0.5)
            _, english = voice.render_script("english", "farmer_attempt_1", "mustard", "Ravi", "Ravi", "Nadbai", 1.0)
            self.assertIn("पाला", hindi)
            self.assertIn("Pala Alert", english)
            self.assertEqual(voice.normalize_language("punjabi"), "hindi")
            for lang in ("hindi", "english"):
                url, source = voice.resolve_audio_clip(language=lang, clip_key="potato", script_text="x")
                self.assertIsNone(url)
                self.assertEqual(source, f"browser_preview_{lang}")
                self.assertNotIn("recorded", source)

    def test_polly_kajal_neural_synthesizes_and_caches_in_s3(self) -> None:
        class FakeClientError(Exception):
            pass

        s3, polly = MagicMock(), MagicMock()
        s3.head_object.side_effect = FakeClientError("404")
        s3.generate_presigned_url.return_value = "https://s3.example/polly.mp3"
        polly.synthesize_speech.return_value = {"AudioStream": MagicMock(read=lambda: b"mp3")}
        fake_boto3 = MagicMock()
        fake_boto3.client.side_effect = lambda name, **_: {"s3": s3, "polly": polly}[name]
        fake_exc = MagicMock(ClientError=FakeClientError)
        modules = {"boto3": fake_boto3, "botocore": MagicMock(), "botocore.config": MagicMock(), "botocore.exceptions": fake_exc}
        with patch.dict(os.environ, {"PALA_LOCAL_MODE": "0", "VOICE_BUCKET": "clips"}), patch.dict(sys.modules, modules):
            for lang, code in (("hindi", "hi-IN"), ("english", "en-IN")):
                polly.reset_mock()
                url, source = voice.resolve_audio_clip(language=lang, clip_key="potato", script_text="hello")
                self.assertEqual((url, source), ("https://s3.example/polly.mp3", f"polly_{lang}_s3"))
                kwargs = polly.synthesize_speech.call_args.kwargs
                self.assertEqual((kwargs["VoiceId"], kwargs["Engine"], kwargs["LanguageCode"]), ("Kajal", "neural", code))
                self.assertTrue(s3.put_object.call_args.kwargs["Key"].startswith(f"polly/{lang}_potato_"))

    def test_twilio_trial_per_call_hmac_sig_accepts_valid_and_rejects_forged(self) -> None:
        auth_token = "trial-auth-token-999"
        valid_sig = security.sign_call_token(auth_token, "F001", "2023-01-16", "farmer_attempt_1", "frost")
        with patch.dict(os.environ, {"TWILIO_AUTH_TOKEN": auth_token, "PALA_LOCAL_MODE": "0"}):
            bad_resp = callback_handler(
                {
                    "rawPath": "/prod/api/calls/twiml",
                    "headers": {},
                    "body": "CallSid=CA123",
                    "queryStringParameters": {
                        "farmerId": "F001",
                        "date": "2023-01-16",
                        "stage": "farmer_attempt_1",
                        "callType": "frost",
                        "sig": "forged000000",
                    },
                    "requestContext": {"http": {"method": "POST"}},
                },
                None,
            )
            self.assertEqual(bad_resp["statusCode"], 403)

            with patch("lambdas.call_callback.handler.get_repository", return_value=self.repo):
                ok_resp = callback_handler(
                    {
                        "rawPath": "/prod/api/calls/twiml",
                        "headers": {},
                        "body": "CallSid=CA123",
                        "queryStringParameters": {
                            "farmerId": "F001",
                            "date": "2023-01-16",
                            "stage": "farmer_attempt_1",
                            "callType": "frost",
                            "sig": valid_sig,
                        },
                        "requestContext": {"http": {"method": "POST"}},
                    },
                    None,
                )
            self.assertEqual(ok_resp["statusCode"], 200)
            self.assertIn("<Gather", ok_resp["body"])
            self.assertIn(f"sig={valid_sig}", ok_resp["body"])

    def test_reset_endpoint_requires_admin_and_preserves_farmers(self) -> None:
        with patch.dict(os.environ, {"ADMIN_API_KEY": "secret-reset", "PALA_LOCAL_MODE": "1"}):
            unauth = dashboard_handler(
                {"rawPath": "/api/reset", "headers": {}, "requestContext": {"http": {"method": "POST"}}},
                None,
                repo_override=self.repo,
            )
            self.assertEqual(unauth["statusCode"], 401)
            self.assertEqual(len(self.repo.list_alerts()), 1)

            authed = dashboard_handler(
                {
                    "rawPath": "/api/reset",
                    "headers": {"X-Admin-Key": "secret-reset"},
                    "requestContext": {"http": {"method": "POST"}},
                },
                None,
                repo_override=self.repo,
            )
            self.assertEqual(authed["statusCode"], 200)
            self.assertEqual(len(self.repo.list_alerts()), 0)
            self.assertEqual(len(self.repo.list_farmers()), 2)


if __name__ == "__main__":
    unittest.main()
