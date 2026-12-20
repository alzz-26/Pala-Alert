"""Voice synthesis (Amazon Polly Hindi & Indian English cached in S3) and Twilio outbound calls."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

from common.security import (
    get_api_base_url,
    get_twilio_credentials,
    is_number_allowed_for_twilio,
    sign_call_token,
)

logger = logging.getLogger(__name__)

# Native Amazon Polly India voice scripts:
#   - hindi   -> Amazon Polly Kajal (Neural, hi-IN) with Aditi standard fallback
#   - english -> Amazon Polly Kajal (Neural, en-IN) with Aditi standard fallback
POLLY_SCRIPTS: dict[str, dict[str, str]] = {
    "hindi": {
        "potato": (
            "नमस्कार {farmer_name} जी। यह पाला अलर्ट चेतावनी है। "
            "आज रात {village} में आलू की फसल पर पाला पड़ने का खतरा है, "
            "जमीन का तापमान {ground_min} डिग्री तक गिर सकता है। "
            "कृपया शाम को खेत में हल्की सिंचाई करें और नर्सरी ढक दें। "
            "यदि आपने सुन लिया है तो 1 दबाएं।"
        ),
        "mustard": (
            "नमस्कार {farmer_name} जी। यह पाला अलर्ट चेतावनी है। "
            "आज रात {village} में सरसों की फसल पर पाला पड़ने का खतरा है, "
            "जमीन का तापमान {ground_min} डिग्री तक गिर सकता है। "
            "कृपया शाम को खेत में हल्की सिंचाई करें। "
            "यदि आपने सुन लिया है तो 1 दबाएं।"
        ),
        "family_member": (
            "नमस्कार {target_name} जी। हमने {farmer_name} जी को दो बार कॉल किया पर संपर्क नहीं हो सका। "
            "आज रात {village} में {crop} की फसल पर पाला पड़ने का खतरा है। "
            "कृपया उन्हें तुरंत बता दें कि शाम को हल्की सिंचाई कर लें। "
            "पुष्टि के लिए 1 दबाएं।"
        ),
        "loudspeaker_relay": (
            "नमस्कार {target_name} जी। यह पाला अलर्ट गांव चेतावनी है। "
            "आज रात {village} में फसलों पर पाला पड़ने का खतरा है। "
            "कृपया लाउडस्पीकर से ऐलान कर दें कि किसान भाई शाम को हल्की सिंचाई कर लें। "
            "पुष्टि के लिए 1 दबाएं।"
        ),
        "morning_checkin": (
            "नमस्कार {farmer_name} जी। पाला अलर्ट सुबह की जांच कॉल है। "
            "क्या कल रात {village} में आपके खेत पर पाला पड़ा था? "
            "हां के लिए 1 दबाएं, नहीं के लिए 2 दबाएं।"
        ),
    },
    "english": {
        "potato": (
            "Hello {farmer_name}. This is a Pala Alert frost warning. "
            "Ground frost is expected tonight on your potato field in {village}, "
            "with leaf temperature dropping near {ground_min} degrees Celsius. "
            "Please do a light evening irrigation and cover young nurseries. "
            "Press 1 to confirm you heard this alert."
        ),
        "mustard": (
            "Hello {farmer_name}. This is a Pala Alert frost warning. "
            "Ground frost is expected tonight on your mustard field in {village}, "
            "with leaf temperature dropping near {ground_min} degrees Celsius. "
            "Please do a light evening irrigation before dusk. "
            "Press 1 to confirm you heard this alert."
        ),
        "family_member": (
            "Hello {target_name}. We tried calling {farmer_name} twice without an answer. "
            "Ground frost is expected tonight on the {crop} field in {village}. "
            "Please let them know right away to run light irrigation this evening. "
            "Press 1 to confirm."
        ),
        "loudspeaker_relay": (
            "Hello {target_name}. This is a Pala Alert village broadcast request. "
            "Ground frost is expected tonight across {village}. "
            "Please announce on the village loudspeaker advising farmers to run light evening irrigation. "
            "Press 1 to confirm."
        ),
        "morning_checkin": (
            "Good morning {farmer_name}. This is the Pala Alert morning check-in call. "
            "Was there ground frost on your field in {village} last night? "
            "Press 1 for yes, or press 2 for no."
        ),
    },
}

POLLY_LANGUAGE_CODES = {
    "hindi": "hi-IN",
    "english": "en-IN",
}

CROP_LABELS: dict[str, dict[str, str]] = {
    "hindi": {
        "potato": "आलू",
        "mustard": "सरसों",
    },
    "english": {
        "potato": "potato",
        "mustard": "mustard",
    },
}


def normalize_language(language: str | None) -> str:
    lang = (language or "hindi").strip().lower()
    if lang in ("english", "en", "en-in"):
        return "english"
    return "hindi"


def render_script(
    language: str,
    stage: str,
    crop: str,
    farmer_name: str,
    target_name: str,
    village: str,
    ground_min_c: float = 0.0,
) -> tuple[str, str]:
    """Return (clip_key, script_text) in Hindi (hi-IN) or Indian English (en-IN)."""
    lang = normalize_language(language)
    if stage in ("family_member", "loudspeaker_relay", "morning_checkin"):
        clip_key = stage
    else:
        clip_key = crop.lower() if crop.lower() in ("potato", "mustard") else "potato"

    crop_key = (crop or "potato").strip().lower()
    localized_crop = CROP_LABELS.get(lang, {}).get(crop_key, crop)

    template = POLLY_SCRIPTS[lang][clip_key]
    transcript = template.format(
        farmer_name=farmer_name,
        target_name=target_name,
        village=village,
        crop=localized_crop,
        ground_min=f"{ground_min_c:.1f}",
    )
    return clip_key, transcript


def _synthesize_polly(polly_client: Any, text: str, language_code: str) -> bytes:
    """Use Amazon Polly Kajal (Neural, hi-IN/en-IN) with Aditi standard fallback."""
    try:
        resp = polly_client.synthesize_speech(
            Text=text,
            OutputFormat="mp3",
            VoiceId="Kajal",
            Engine="neural",
            LanguageCode=language_code,
        )
        return resp["AudioStream"].read()
    except Exception:
        resp = polly_client.synthesize_speech(
            Text=text,
            OutputFormat="mp3",
            VoiceId="Aditi",
            LanguageCode=language_code,
        )
        return resp["AudioStream"].read()


def resolve_audio_clip(
    language: str,
    clip_key: str,
    script_text: str,
    bucket_name: str | None = None,
    region_name: str | None = None,
) -> tuple[str | None, str]:
    """Synthesize Hindi / Indian English via Amazon Polly (cached in S3) or serve an uploaded clip."""
    raw_lang = (language or "hindi").strip().lower()
    norm_lang = normalize_language(raw_lang)
    lang_code = POLLY_LANGUAGE_CODES[norm_lang]

    if os.environ.get("PALA_LOCAL_MODE") == "1":
        return None, f"browser_preview_{norm_lang}"

    bucket = bucket_name or os.environ.get("VOICE_BUCKET")
    if not bucket:
        return None, f"twiml_{norm_lang}_fallback"

    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError

    region = region_name or os.environ.get("AWS_REGION", "ap-south-1")
    s3 = boto3.client(
        "s3",
        region_name=region,
        endpoint_url=f"https://s3.{region}.amazonaws.com",
        config=Config(signature_version="s3v4"),
    )

    # Optional pluggable S3 slot for future community recordings.
    custom_key = f"recorded/{raw_lang}/{clip_key}.mp3"
    try:
        s3.head_object(Bucket=bucket, Key=custom_key)
        url = s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": custom_key},
            ExpiresIn=3600,
        )
        return url, f"recorded_human_{raw_lang}_s3"
    except ClientError:
        pass

    digest = hashlib.sha256(f"{lang_code}:{clip_key}:{script_text}".encode("utf-8")).hexdigest()[:16]
    polly_key = f"polly/{norm_lang}_{clip_key}_{digest}.mp3"
    try:
        s3.head_object(Bucket=bucket, Key=polly_key)
    except ClientError:
        polly = boto3.client("polly", region_name=region)
        audio_bytes = _synthesize_polly(polly, script_text, language_code=lang_code)
        s3.put_object(
            Bucket=bucket,
            Key=polly_key,
            Body=audio_bytes,
            ContentType="audio/mpeg",
        )

    url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": polly_key},
        ExpiresIn=3600,
    )
    return url, f"polly_{norm_lang}_s3"


def build_twiml_response(
    dtmf_action_url: str,
    script_text: str,
    audio_url: str | None = None,
    call_type: str = "frost",
    language: str = "hindi",
) -> str:
    """Build Twilio TwiML XML with <Play> (Polly S3 MP3) or <Say> wrapped in <Gather>."""
    safe_action = escape(dtmf_action_url)
    norm_lang = normalize_language(language)
    lang_code = POLLY_LANGUAGE_CODES[norm_lang]

    if audio_url:
        prompt_node = f"<Play>{escape(audio_url)}</Play>"
    else:
        prompt_node = f'<Say language="{lang_code}">{escape(script_text)}</Say>'

    if norm_lang == "english":
        no_input_msg = (
            "No response received. Pala Alert will try again."
            if call_type == "frost"
            else "Thank you. Goodbye."
        )
    else:
        no_input_msg = (
            "कोई जवाब नहीं मिला। पाला अलर्ट दोबारा कोशिश करेगा।"
            if call_type == "frost"
            else "धन्यवाद। नमस्कार।"
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f'<Gather input="dtmf" numDigits="1" timeout="12" action="{safe_action}" method="POST">'
        f"{prompt_node}"
        "</Gather>"
        f'<Say language="{lang_code}">{escape(no_input_msg)}</Say>'
        "<Hangup/>"
        "</Response>"
    )


def build_confirmation_twiml(digit: str, call_type: str = "frost", language: str = "hindi") -> str:
    """Return TwiML acknowledgement spoken immediately after farmer presses 1 or 2."""
    norm_lang = normalize_language(language)
    lang_code = POLLY_LANGUAGE_CODES[norm_lang]

    if norm_lang == "english":
        if call_type == "checkin":
            msg = (
                "Thank you. Your report of ground frost last night has been recorded."
                if digit == "1"
                else "Thank you. Your report of no frost last night has been recorded."
            )
        else:
            msg = (
                "Thank you. Your confirmation is recorded. Please do light evening irrigation."
                if digit == "1"
                else "Please press 1 to confirm you heard the frost alert."
            )
    else:
        if call_type == "checkin":
            msg = (
                "धन्यवाद। कल रात पाला पड़ने की रिपोर्ट दर्ज हो गई है। नमस्कार।"
                if digit == "1"
                else "धन्यवाद। पाला न पड़ने की रिपोर्ट दर्ज हो गई है। नमस्कार।"
            )
        else:
            msg = (
                "धन्यवाद। आपकी पुष्टि दर्ज हो गई है। शाम को हल्की सिंचाई ज़रूर करें। नमस्कार।"
                if digit == "1"
                else "कृपया सुनने की पुष्टि के लिए 1 दबाएं।"
            )

    return f'<?xml version="1.0" encoding="UTF-8"?><Response><Say language="{lang_code}">{escape(msg)}</Say><Hangup/></Response>'


def is_placeholder_phone(phone: str) -> bool:
    """Guard against accidentally dialing fake seed numbers via Twilio."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    return digits.startswith("919800000") or len(digits) < 10


def place_outbound_call(
    to_phone: str,
    alert_id: str,
    stage: str,
    language: str,
    crop: str,
    village: str,
    farmer_name: str,
    target_name: str,
    ground_min_c: float,
    call_type: str = "frost",
    farmer_id: str = "",
    date_str: str = "",
) -> dict[str, Any]:
    """Place a live voice call via Twilio REST API, or fall back cleanly to the simulator."""
    norm_lang = normalize_language(language)
    clip_key, script_text = render_script(
        language=norm_lang,
        stage=stage,
        crop=crop,
        farmer_name=farmer_name,
        target_name=target_name,
        village=village,
        ground_min_c=ground_min_c,
    )
    audio_url, clip_source = resolve_audio_clip(
        language=language,
        clip_key=clip_key,
        script_text=script_text,
    )

    provider_pref = os.environ.get("VOICE_PROVIDER", "simulator").lower()
    twilio = get_twilio_credentials() if provider_pref == "twilio" else {}
    sid = twilio.get("accountSid", "")
    token = twilio.get("authToken", "")
    from_number = twilio.get("fromNumber", "")
    api_base = get_api_base_url()

    can_dial_twilio = (
        provider_pref == "twilio"
        and bool(sid and token and from_number and api_base)
        and not is_placeholder_phone(to_phone)
        and is_number_allowed_for_twilio(to_phone)
        and os.environ.get("PALA_LOCAL_MODE") != "1"
    )

    if can_dial_twilio:
        # Twilio free trial accounts reject inline `Twiml` and `Timeout` parameters (HTTP 400).
        # Passing only To, From, and our HMAC-verified /api/calls/twiml Url works on both trial and paid accounts.
        # Pass pure alphanumeric query params (no '#' / '%23') so Twilio's HMAC-SHA1
        # signed URL always matches API Gateway's rawQueryString byte-for-byte.
        resolved_farmer_id = farmer_id or (alert_id.split("#", 1)[0] if "#" in alert_id else "")
        resolved_date = date_str or (alert_id.split("#", 1)[1] if "#" in alert_id else "")
        call_sig = sign_call_token(token, resolved_farmer_id, resolved_date, stage, call_type)
        twiml_query = urlencode(
            {
                "farmerId": resolved_farmer_id,
                "date": resolved_date,
                "stage": stage,
                "callType": call_type,
                "language": norm_lang,
                "crop": crop,
                "village": village,
                "sig": call_sig,
            }
        )
        twiml_url = f"{api_base}/api/calls/twiml?{twiml_query}"
        payload = urlencode(
            {
                "To": to_phone,
                "From": from_number,
                "Url": twiml_url,
            }
        ).encode("utf-8")

        auth = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
        req = Request(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
            data=payload,
            headers={
                "Authorization": f"Basic {auth}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        try:
            with urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return {
                    "provider": "twilio",
                    "callSid": data.get("sid", f"TW-{alert_id}"),
                    "audioUrl": audio_url,
                    "clipSource": clip_source,
                    "transcript": script_text,
                    "clipKey": clip_key,
                }
        except HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            logger.warning("Twilio Calls.json failed (HTTP %s): %s", exc.code, err_body)
            return {
                "provider": "simulator_fallback",
                "callSid": f"SIM-FALLBACK-{alert_id}-{stage}",
                "audioUrl": audio_url,
                "clipSource": clip_source,
                "transcript": script_text,
                "clipKey": clip_key,
                "twilioError": f"HTTP {exc.code}: {err_body}",
            }
        except Exception as exc:
            logger.warning("Twilio Calls.json error: %s", exc)
            return {
                "provider": "simulator_fallback",
                "callSid": f"SIM-FALLBACK-{alert_id}-{stage}",
                "audioUrl": audio_url,
                "clipSource": clip_source,
                "transcript": script_text,
                "clipKey": clip_key,
                "twilioError": str(exc),
            }

    return {
        "provider": "simulator",
        "callSid": f"SIM-{alert_id}-{stage}",
        "audioUrl": audio_url,
        "clipSource": clip_source,
        "transcript": script_text,
        "clipKey": clip_key,
    }
