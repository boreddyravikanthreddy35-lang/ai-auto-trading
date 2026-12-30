"""Pluggable SMS OTP Delivery Service (Twilio, MSG91, Fast2SMS).

Uses official REST APIs via httpx — zero extra SDK dependencies.
Strictly honest: NEVER fakes SMS delivery or leaks OTP codes when unconfigured.
"""
import os
import re
from typing import Any, Dict, Tuple

import httpx


def _normalize_e164_india(mobile: str) -> str:
    digits = re.sub(r"\D", "", str(mobile or ""))
    if len(digits) == 10:
        return f"+91{digits}"
    if digits.startswith("91") and len(digits) == 12:
        return f"+{digits}"
    return f"+{digits}" if digits else ""


def _normalize_digits_india(mobile: str) -> str:
    digits = re.sub(r"\D", "", str(mobile or ""))
    if digits.startswith("91") and len(digits) == 12:
        return digits[2:]
    return digits


def get_sms_provider_status() -> Dict[str, Any]:
    """Detect which SMS OTP provider is configured in environment variables (no secrets returned)."""
    if os.environ.get("TWILIO_ACCOUNT_SID") and os.environ.get("TWILIO_AUTH_TOKEN") and os.environ.get("TWILIO_FROM_NUMBER"):
        return {"configured": True, "provider": "twilio"}
    if os.environ.get("MSG91_AUTH_KEY") and os.environ.get("MSG91_TEMPLATE_ID"):
        return {"configured": True, "provider": "msg91"}
    if os.environ.get("FAST2SMS_API_KEY"):
        return {"configured": True, "provider": "fast2sms"}
    return {
        "configured": False,
        "provider": None,
        "supported_env_options": {
            "msg91_india_dlt": ["MSG91_AUTH_KEY", "MSG91_TEMPLATE_ID"],
            "twilio_global": ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"],
            "fast2sms_india": ["FAST2SMS_API_KEY"],
        },
    }


async def send_otp_sms(mobile: str, otp_code: str, brand: str = "SignalForge") -> Tuple[bool, Dict[str, Any]]:
    """Send a 6-digit OTP via the configured official SMS provider."""
    st = get_sms_provider_status()
    if not st["configured"]:
        return False, {
            "sent": False,
            "sms_provider_configured": False,
            "provider": None,
            "note": (
                "SMS gateway is not configured in this environment. Add credentials for MSG91 "
                "(MSG91_AUTH_KEY + MSG91_TEMPLATE_ID), Twilio (TWILIO_ACCOUNT_SID + TWILIO_AUTH_TOKEN + "
                "TWILIO_FROM_NUMBER), or Fast2SMS (FAST2SMS_API_KEY) to backend/.env and restart the backend."
            ),
        }

    provider = st["provider"]
    msg = f"Your {brand} verification OTP is {otp_code}. Valid for 10 minutes. Do not share it."

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            if provider == "twilio":
                sid = os.environ["TWILIO_ACCOUNT_SID"].strip()
                token = os.environ["TWILIO_AUTH_TOKEN"].strip()
                from_num = os.environ["TWILIO_FROM_NUMBER"].strip()
                to_num = _normalize_e164_india(mobile)
                resp = await client.post(
                    f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                    auth=(sid, token),
                    data={"From": from_num, "To": to_num, "Body": msg},
                )
                if resp.status_code not in (200, 201):
                    return False, {"sent": False, "sms_provider_configured": True, "provider": "twilio", "error": f"Twilio HTTP {resp.status_code}"}
                return True, {"sent": True, "sms_provider_configured": True, "provider": "twilio", "note": "OTP sent via SMS."}

            if provider == "msg91":
                auth_key = os.environ["MSG91_AUTH_KEY"].strip()
                tpl_id = os.environ["MSG91_TEMPLATE_ID"].strip()
                digits = f"91{_normalize_digits_india(mobile)}"
                resp = await client.post(
                    "https://control.msg91.com/api/v5/otp",
                    headers={"authkey": auth_key, "content-type": "application/json"},
                    json={"template_id": tpl_id, "mobile": digits, "otp": otp_code},
                )
                if resp.status_code not in (200, 201):
                    return False, {"sent": False, "sms_provider_configured": True, "provider": "msg91", "error": f"MSG91 HTTP {resp.status_code}"}
                return True, {"sent": True, "sms_provider_configured": True, "provider": "msg91", "note": "OTP sent via SMS."}

            # Fast2SMS
            api_key = os.environ["FAST2SMS_API_KEY"].strip()
            num10 = _normalize_digits_india(mobile)
            resp = await client.post(
                "https://www.fast2sms.com/dev/bulkV2",
                headers={"authorization": api_key, "content-type": "application/json"},
                json={"variables_values": otp_code, "route": "otp", "numbers": num10},
            )
            try:
                body = resp.json()
            except Exception:
                body = {}
            if resp.status_code not in (200, 201) or body.get("return") is False:
                msg_raw = body.get("message")
                detail = (msg_raw[0] if isinstance(msg_raw, list) and msg_raw else str(msg_raw or f"Fast2SMS HTTP {resp.status_code}"))
                return False, {"sent": False, "sms_provider_configured": True, "provider": "fast2sms", "error": detail[:240]}
            return True, {"sent": True, "sms_provider_configured": True, "provider": "fast2sms", "note": "OTP sent via Fast2SMS."}
    except Exception as e:
        return False, {"sent": False, "sms_provider_configured": True, "provider": provider, "error": f"SMS delivery failed: {e}"}
