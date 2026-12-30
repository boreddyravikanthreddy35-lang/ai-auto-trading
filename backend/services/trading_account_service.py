"""Individual Crypto Trading Account & Provider-Verified KYC Compliance Service.

Strict rules:
- Generates a unique Trading Account ID per user: SF-CTA-YYYY-XXXXXXXX
- Encrypts PAN at rest via crypto_vault and exposes only masked PAN (`ABCDE••••F`)
- NEVER accepts or stores DigiLocker passwords, Aadhaar OTPs, raw 12-digit Aadhaar numbers, or raw PDFs
- NEVER fakes SMS OTP delivery, DigiLocker redirects, PAN verification, or liveness checks
- Sandbox DigiLocker verification is NEVER counted as production identity verification
- Administrators CANNOT bypass mandatory verification checks via approval buttons
- Live trading activation requires Email + Mobile + Production DigiLocker + PAN + Liveness + Compliance +
  Verified Trade-Only Exchange API (withdrawals disabled) + Explicit User Confirmation
"""
import hashlib
import os
import re
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from services import ai_trading_engine, crypto_vault, digilocker_kyc_service as dl, sms_service, wallet_service
from services.market_data import ticker_24hr
from services.payment_gateway import INR_PER_USDT

VALID_STATUSES = (
    "REGISTRATION_PENDING",
    "KYC_PENDING",
    "VERIFICATION_IN_PROGRESS",
    "ADDITIONAL_INFO_REQUIRED",
    "KYC_APPROVED",
    "KYC_REJECTED",
    "ACCOUNT_ACTIVE",
    "ACCOUNT_SUSPENDED",
)

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
MOBILE_RE = re.compile(r"^(\+91)?[6-9]\d{9}$")
PINCODE_RE = re.compile(r"^\d{6}$")


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _generate_account_id(user_id: str) -> str:
    yr = datetime.now(tz=timezone.utc).year
    digest = hashlib.sha256(f"sf-cta:{user_id}".encode("utf-8")).hexdigest()[:8].upper()
    return f"SF-CTA-{yr}-{digest}"


def mask_pan(pan_plain: str) -> Optional[str]:
    clean = str(pan_plain or "").strip().upper()
    if len(clean) != 10:
        return None
    return f"{clean[:5]}••••{clean[-1]}"


def mask_mobile(mobile: str) -> Optional[str]:
    digits = re.sub(r"\D", "", str(mobile or ""))
    if len(digits) < 6:
        return None
    return f"+91 ••••••{digits[-4:]}"


def _is_adult(dob_str: str) -> Tuple[bool, str]:
    try:
        dob = date.fromisoformat(str(dob_str).strip())
    except Exception:
        return False, "Enter date of birth in YYYY-MM-DD format."
    today = date.today()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if age < 18:
        return False, "Account holder must be at least 18 years old."
    if age > 120:
        return False, "Enter a valid date of birth."
    return True, ""


def get_missing_compliance_requirements(doc: Dict[str, Any], exchange_verified_count: Optional[int] = None) -> List[str]:
    """Return exact unmet production compliance requirements (prevents admin & user bypasses)."""
    missing: List[str] = []
    policies = dl.get_provider_readiness()["policies"]

    if not doc.get("email_verified"):
        missing.append("Email verification incomplete")
    if not doc.get("mobile_verified"):
        missing.append("Mobile number OTP verification incomplete (SMS provider required)")
    if not (doc.get("digilocker_verified") and str(doc.get("digilocker_environment") or "") == "production"):
        if doc.get("digilocker_sandbox_verified"):
            missing.append("DigiLocker verification completed in sandbox only — production verification required")
        else:
            missing.append("DigiLocker identity verification incomplete (production provider required)")
    if policies["require_pan_verification"] and not doc.get("pan_verified"):
        missing.append("Authorized provider PAN verification incomplete")
    elif not doc.get("pan_encrypted"):
        missing.append("Encrypted PAN reference missing")
    if policies["require_liveness"] and not doc.get("liveness_verified"):
        missing.append("Authorized selfie & liveness verification incomplete")
    if not doc.get("terms_accepted"):
        missing.append("Terms, privacy & risk disclosure consent missing")
    if exchange_verified_count is not None and exchange_verified_count <= 0:
        missing.append("No verified trade-only cryptocurrency exchange API connection")
    return missing


def _sanitize_account(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: v for k, v in doc.items() if k not in ("_id", "pan_encrypted", "mobile_otp_hash")}
    enc_pan = doc.get("pan_encrypted") or ""
    if enc_pan:
        out["pan_masked"] = mask_pan(crypto_vault.decrypt_secret(enc_pan))
        out["pan_submitted"] = True
    else:
        out["pan_masked"] = None
        out["pan_submitted"] = False

    out["mobile_masked"] = mask_mobile(doc.get("mobile_number") or "")
    out.pop("mobile_number", None) if out.get("mobile_masked") else None
    out["email_verified"] = bool(doc.get("email_verified", False))
    out["mobile_verified"] = bool(doc.get("mobile_verified", False))
    out["digilocker_verified"] = bool(
        doc.get("digilocker_verified") and str(doc.get("digilocker_environment") or "") == "production"
    )
    out["digilocker_sandbox_verified"] = bool(doc.get("digilocker_sandbox_verified", False))
    out["digilocker_environment"] = str(doc.get("digilocker_environment") or "sandbox")
    out["pan_verified"] = bool(doc.get("pan_verified", False))
    out["liveness_verified"] = bool(doc.get("liveness_verified", False))

    status = str(out.get("kyc_status") or "KYC_PENDING")
    missing = get_missing_compliance_requirements(doc)
    out["missing_requirements"] = missing
    out["live_trading_eligible"] = (
        status in ("KYC_APPROVED", "ACCOUNT_ACTIVE")
        and len(missing) == 0
    )
    return out


async def check_live_trading_allowed(db, user_id: str) -> Tuple[bool, str, str]:
    """Authoritative backend compliance gate for real-money / live-exchange trading."""
    if not user_id or user_id in ("default_user", "demo-user"):
        return False, "UNAUTHENTICATED", "Sign in and complete Crypto Trading Account KYC before accessing live trading."
    doc = await db.trading_accounts.find_one({"user_id": user_id}, {"_id": 0})
    if not doc:
        return False, "KYC_PENDING", "Live trading is locked: complete your DigiLocker & KYC onboarding at /trading-account first."
    status = str(doc.get("kyc_status") or "KYC_PENDING")
    if status == "ACCOUNT_SUSPENDED":
        return False, status, "Live trading is locked: your trading account is suspended."
    if status not in ("KYC_APPROVED", "ACCOUNT_ACTIVE"):
        return False, status, f"Live trading is locked: account status is {status.replace('_', ' ')}. Complete KYC approval at /trading-account first."
    missing = get_missing_compliance_requirements(doc)
    if missing:
        return False, status, f"Live trading is locked: {missing[0]}."
    return True, status, ""


async def get_or_create_trading_account(db, user: Dict[str, Any]) -> Dict[str, Any]:
    uid = user["id"]
    doc = await db.trading_accounts.find_one({"user_id": uid}, {"_id": 0})
    if doc:
        return _sanitize_account(doc)
    now = _now_iso()
    created = {
        "id": str(uuid.uuid4()),
        "user_id": uid,
        "trading_account_id": _generate_account_id(uid),
        "account_holder_name": str(user.get("name") or user.get("email", "").split("@")[0]),
        "email": str(user.get("email") or ""),
        "email_verified": True,
        "mobile_number": "",
        "mobile_verified": False,
        "date_of_birth": None,
        "pan_encrypted": "",
        "pan_verified": False,
        "identity_doc_type": "DIGILOCKER_OAUTH2",
        "digilocker_verified": False,
        "digilocker_sandbox_verified": False,
        "digilocker_environment": os.environ.get("DIGILOCKER_ENVIRONMENT", "sandbox").lower(),
        "aadhaar_provider_status": "PROVIDER_REQUIRED",
        "liveness_verified": False,
        "selfie_liveness_status": "PROVIDER_REQUIRED",
        "residential_address": None,
        "terms_accepted": bool(user.get("terms_accepted", False)),
        "policy_version": str(user.get("policy_version") or "2026-12"),
        "kyc_status": "KYC_PENDING",
        "rejection_reason": "",
        "live_trading_activated": False,
        "created_at": str(user.get("created_at") or now),
        "updated_at": now,
    }
    await db.trading_accounts.insert_one(dict(created))
    return _sanitize_account(created)


async def submit_kyc(db, user: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
    """Legacy profile metadata submission — never marks DigiLocker, PAN, mobile, or liveness verified."""
    uid = user["id"]
    await get_or_create_trading_account(db, user)
    existing = await db.trading_accounts.find_one({"user_id": uid}, {"_id": 0})
    if not existing:
        raise ValueError("Trading account unavailable")
    if existing.get("kyc_status") == "ACCOUNT_SUSPENDED":
        raise ValueError("Account is suspended. Contact platform administrator.")

    full_name = str(payload.get("full_legal_name") or "").strip()
    if len(full_name) < 2:
        raise ValueError("Full legal name is required.")
    dob_ok, dob_err = _is_adult(payload.get("date_of_birth") or "")
    if not dob_ok:
        raise ValueError(dob_err)
    mobile_raw = re.sub(r"\s+|-", "", str(payload.get("mobile_number") or ""))
    if not MOBILE_RE.match(mobile_raw):
        raise ValueError("Enter a valid 10-digit Indian mobile number (optionally prefixed with +91).")
    id_doc_type = str(payload.get("identity_doc_type") or "DIGILOCKER_OAUTH2").upper()
    if id_doc_type not in ("DIGILOCKER_OAUTH2", "PASSPORT", "VOTER_ID", "DRIVING_LICENSE", "AUTHORIZED_PROVIDER_PENDING"):
        raise ValueError("Unsupported identity document type. Raw Aadhaar numbers are never collected directly.")
    raw_pan = str(payload.get("pan_number") or "").strip().upper()
    if not PAN_RE.match(raw_pan):
        raise ValueError("Enter a valid 10-character PAN (e.g. ABCDE1234F).")
    addr = payload.get("residential_address") or {}
    line1 = str(addr.get("line1") or "").strip()
    city = str(addr.get("city") or "").strip()
    state = str(addr.get("state") or "").strip()
    pincode = str(addr.get("pincode") or "").strip()
    if not line1 or not city or not state or not PINCODE_RE.match(pincode):
        raise ValueError("Provide complete residential address with a valid 6-digit pincode.")
    if not payload.get("terms_accepted"):
        raise ValueError("You must accept the platform Terms, Privacy, Security & Risk policies.")

    now = _now_iso()
    patch = {
        "account_holder_name": full_name,
        "date_of_birth": str(payload["date_of_birth"]).strip(),
        "mobile_number": mobile_raw,
        "pan_encrypted": crypto_vault.encrypt_secret(raw_pan),
        "identity_doc_type": id_doc_type,
        "residential_address": {"line1": line1, "city": city, "state": state, "pincode": pincode},
        "terms_accepted": True,
        "kyc_status": "VERIFICATION_IN_PROGRESS",
        "rejection_reason": "",
        "kyc_submitted_at": now,
        "updated_at": now,
    }
    await db.trading_accounts.update_one({"user_id": uid}, {"$set": patch})
    await dl.record_status_history(db, user_id=uid, from_status=existing.get("kyc_status"), to_status="VERIFICATION_IN_PROGRESS", step_key="profile", actor_type="USER", actor_id=uid, reason="Profile metadata saved (provider verification still required)")
    updated = await db.trading_accounts.find_one({"user_id": uid}, {"_id": 0})
    return _sanitize_account(updated)


async def submit_pan_for_verification(db, user: Dict[str, Any], pan_number: str) -> Dict[str, Any]:
    """Store PAN encrypted at rest and honestly report whether an authorized PAN API provider is configured."""
    uid = user["id"]
    await get_or_create_trading_account(db, user)
    clean_pan = str(pan_number or "").strip().upper()
    if not PAN_RE.match(clean_pan):
        raise ValueError("Enter a valid 10-character PAN (e.g. ABCDE1234F).")
    allowed, retry = dl.check_rate_limit(f"pan:{uid}", max_hits=5, window_seconds=600)
    if not allowed:
        raise ValueError(f"Too many PAN attempts. Retry after {retry} seconds.")

    now = _now_iso()
    await db.trading_accounts.update_one(
        {"user_id": uid},
        {"$set": {"pan_encrypted": crypto_vault.encrypt_secret(clean_pan), "pan_verified": False, "updated_at": now}},
    )
    await dl.append_audit_log(db, event_type="PAN_SUBMITTED_ENCRYPTED", user_id=uid, actor_id=uid, metadata={"pan_masked": mask_pan(clean_pan)})

    kyc_prov = dl.get_provider_readiness()["kyc_provider"]
    if not kyc_prov["configured"]:
        return {
            "status": "provider_required",
            "provider_configured": False,
            "pan_masked": mask_pan(clean_pan),
            "detail": (
                "Provider Configuration Required: PAN stored encrypted & masked, but live PAN verification requires "
                "authorized provider credentials (KYC_PROVIDER_NAME, KYC_PROVIDER_API_KEY) on the backend."
            ),
        }
    return {
        "status": "provider_pending",
        "provider_configured": True,
        "provider_name": kyc_prov["provider_name"],
        "pan_masked": mask_pan(clean_pan),
        "detail": f"PAN encrypted & queued. Complete authorized {kyc_prov['provider_name']} verification webhook to mark verified.",
    }


async def save_mobile_number(db, user: Dict[str, Any], mobile_number: str) -> Dict[str, Any]:
    uid = user["id"]
    await get_or_create_trading_account(db, user)
    mobile_raw = re.sub(r"\s+|-", "", str(mobile_number or ""))
    if not MOBILE_RE.match(mobile_raw):
        raise ValueError("Enter a valid 10-digit Indian mobile number (optionally prefixed with +91).")
    await db.trading_accounts.update_one(
        {"user_id": uid},
        {"$set": {"mobile_number": mobile_raw, "mobile_verified": False, "updated_at": _now_iso()}},
    )
    updated = await db.trading_accounts.find_one({"user_id": uid}, {"_id": 0})
    return _sanitize_account(updated)


async def request_mobile_otp(db, user: Dict[str, Any], mobile_override: Optional[str] = None) -> Dict[str, Any]:
    uid = user["id"]
    if mobile_override:
        await save_mobile_number(db, user, mobile_override)
    doc = await db.trading_accounts.find_one({"user_id": uid}, {"_id": 0})
    if not doc or not doc.get("mobile_number"):
        raise ValueError("Enter and save a valid mobile number first.")

    allowed, retry = dl.check_rate_limit(f"otp_req:{uid}", max_hits=3, window_seconds=600)
    if not allowed:
        raise ValueError(f"Rate limit exceeded. Retry OTP request after {retry} seconds.")

    last_sent = str(doc.get("mobile_otp_sent_at") or "")
    if last_sent:
        try:
            dt = datetime.fromisoformat(last_sent.replace("Z", "+00:00"))
            if (datetime.now(tz=timezone.utc) - dt).total_seconds() < 60:
                raise ValueError("Please wait 60 seconds before requesting another OTP.")
        except ValueError:
            raise
        except Exception:
            pass

    code = f"{secrets.randbelow(900000) + 100000}"
    code_hash = hashlib.sha256(f"{uid}:{code}".encode("utf-8")).hexdigest()
    now_dt = datetime.now(tz=timezone.utc)
    now_iso = now_dt.isoformat()
    exp = (now_dt + timedelta(minutes=10)).isoformat()

    sent_ok, sms_res = await sms_service.send_otp_sms(doc["mobile_number"], code, brand="SignalForge")
    if sms_res.get("sms_provider_configured") and not sent_ok:
        await dl.append_audit_log(db, event_type="SMS_OTP_FAILED", user_id=uid, actor_id=uid, metadata={"error": sms_res.get("error")})
        raise ValueError(sms_res.get("error") or "SMS provider rejected OTP dispatch.")

    await db.trading_accounts.update_one(
        {"user_id": uid},
        {"$set": {
            "mobile_otp_hash": code_hash if sent_ok else "",
            "mobile_otp_expires_at": exp if sent_ok else "",
            "mobile_otp_sent_at": now_iso if sent_ok else "",
            "mobile_otp_attempts": 0,
            "updated_at": now_iso,
        }},
    )
    return {
        "status": "sent" if sent_ok else "provider_unconfigured",
        "sent": sent_ok,
        "sms_provider_configured": bool(sms_res.get("sms_provider_configured")),
        "provider": sms_res.get("provider"),
        "note": sms_res.get("note"),
        "expires_at": exp if sent_ok else None,
    }


async def verify_mobile_otp(db, user: Dict[str, Any], code: str) -> Dict[str, Any]:
    uid = user["id"]
    allowed, retry = dl.check_rate_limit(f"otp_ver:{uid}", max_hits=5, window_seconds=600)
    if not allowed:
        raise ValueError(f"Too many OTP attempts. Wait {retry} seconds before retrying.")
    doc = await db.trading_accounts.find_one({"user_id": uid}, {"_id": 0})
    if not doc or not doc.get("mobile_otp_hash"):
        raise ValueError("Provider Configuration Required or OTP not requested yet.")
    exp = str(doc.get("mobile_otp_expires_at") or "")
    if exp and _now_iso() > exp:
        raise ValueError("OTP expired. Request a new code.")
    attempts = int(doc.get("mobile_otp_attempts") or 0)
    if attempts >= 5:
        await db.trading_accounts.update_one({"user_id": uid}, {"$set": {"mobile_otp_hash": "", "mobile_otp_attempts": 0}})
        raise ValueError("Too many failed attempts. OTP invalidated — request a new code.")
    clean = "".join(ch for ch in str(code or "") if ch.isdigit())
    digest = hashlib.sha256(f"{uid}:{clean}".encode("utf-8")).hexdigest()
    if not secrets.compare_digest(digest, str(doc.get("mobile_otp_hash"))):
        await db.trading_accounts.update_one({"user_id": uid}, {"$set": {"mobile_otp_attempts": attempts + 1}})
        raise ValueError(f"Invalid OTP code ({4 - attempts} attempt(s) remaining).")
    await db.trading_accounts.update_one(
        {"user_id": uid},
        {"$set": {"mobile_verified": True, "mobile_otp_hash": "", "mobile_otp_attempts": 0, "updated_at": _now_iso()}},
    )
    await dl.record_status_history(db, user_id=uid, from_status="PENDING", to_status="VERIFIED", step_key="mobile", actor_type="USER", actor_id=uid, reason="SMS OTP verified")
    await dl.append_audit_log(db, event_type="MOBILE_OTP_VERIFIED", user_id=uid, actor_id=uid)
    updated = await db.trading_accounts.find_one({"user_id": uid}, {"_id": 0})
    return _sanitize_account(updated)


async def build_account_summary(db, user: Dict[str, Any]) -> Dict[str, Any]:
    uid = user["id"]
    acct = await get_or_create_trading_account(db, user)
    balances = await wallet_service.get_balances(db, uid)
    readiness = dl.get_provider_readiness(include_env_names=False)

    total_wallet = 0.0
    usdt_avail = 0.0
    usdt_locked = 0.0
    for b in balances:
        qty = float(b.get("total") or 0.0)
        if b["asset"] == "USDT":
            usdt_avail = float(b.get("available") or 0.0)
            usdt_locked = float(b.get("locked") or 0.0)
            total_wallet += qty
        elif qty > 0:
            px = 0.0
            try:
                tks, _ = await ticker_24hr([f"{b['asset']}USDT"])
                px = float(tks[0].get("lastPrice") or 0.0) if tks else 0.0
            except Exception:
                pass
            total_wallet += qty * px

    cfg = await ai_trading_engine.get_or_create_config(db, uid)
    lv = await ai_trading_engine.get_or_create_vault(db, uid, "LIVE")
    pv = await ai_trading_engine.get_or_create_vault(db, uid, "PAPER")
    deps = await db.deposits.find({"user_id": uid}, {"_id": 0}).to_list(500)
    wds = await db.withdrawals.find({"user_id": uid}, {"_id": 0}).to_list(500)
    pos = await db.positions.find({"user_id": uid}, {"_id": 0}).to_list(100)
    bens = await db.payout_beneficiaries.find({"user_id": uid}, {"_id": 0}).to_list(20)
    ex_docs = await db.exchange_settings.find({"user_id": uid}, {"_id": 0}).to_list(20)
    doc_refs = await db.kyc_document_references.find({"user_id": uid}, {"_id": 0}).sort("verified_at", -1).limit(10).to_list(10)
    status_hist = await db.kyc_status_history.find({"user_id": uid}, {"_id": 0}).sort("created_at", -1).limit(20).to_list(20)
    consent_cnt = await db.kyc_consent_records.count_documents({"user_id": uid})

    total_deposits = sum(float(d.get("net_amount") or d.get("amount") or 0.0) for d in deps if str(d.get("status") or "").upper() in ("CREDITED", "COMPLETED", "SUCCESS"))
    total_withdrawals = sum(float(w.get("amount") or 0.0) for w in wds if str(w.get("status") or "").upper() in ("COMPLETED", "PENDING_REVIEW"))
    realized_live = float(lv.get("realized_pnl_usdt") or 0.0)
    unrealized_live = sum(float(p.get("unrealized_pnl") or 0.0) for p in pos if str(p.get("environment") or "").upper() == "LIVE")
    alloc_live = float(lv.get("allocated_capital_usdt") or 0.0)
    ex_verified = sum(1 for d in ex_docs if d.get("last_test_status") == "ok" and d.get("withdrawals_enabled") is not True)

    dl_status = (
        "VERIFIED" if acct.get("digilocker_verified")
        else "IN_PROGRESS" if acct.get("aadhaar_provider_status") == "IN_PROGRESS"
        else "REJECTED" if acct.get("aadhaar_provider_status") == "REJECTED"
        else "IN_PROGRESS" if acct.get("digilocker_sandbox_verified")
        else "PROVIDER_REQUIRED" if not readiness["digilocker"]["configured"]
        else "PENDING"
    )
    pan_status = (
        "VERIFIED" if acct.get("pan_verified")
        else "PROVIDER_REQUIRED" if not readiness["kyc_provider"]["configured"]
        else "IN_PROGRESS" if acct.get("pan_submitted")
        else "PENDING"
    )
    mob_status = (
        "VERIFIED" if acct.get("mobile_verified")
        else "PROVIDER_REQUIRED" if not readiness["sms_otp"]["configured"]
        else "PENDING"
    )
    live_status = "VERIFIED" if acct.get("liveness_verified") else "PROVIDER_REQUIRED"
    comp_status = (
        "VERIFIED" if acct.get("kyc_status") in ("KYC_APPROVED", "ACCOUNT_ACTIVE")
        else "REJECTED" if acct.get("kyc_status") in ("KYC_REJECTED", "ACCOUNT_SUSPENDED")
        else "ADMIN_REVIEW_REQUIRED" if not acct.get("missing_requirements")
        else "PENDING"
    )

    verification_steps: List[Dict[str, Any]] = [
        {"step": 1, "key": "email", "label": "Email Verification", "status": "VERIFIED" if acct.get("email_verified") else "PENDING", "detail": acct.get("email") or "Verify account email"},
        {"step": 2, "key": "mobile", "label": "Mobile Number Verification", "status": mob_status, "detail": acct.get("mobile_masked") or ("Requires real SMS OTP provider" if not readiness["sms_otp"]["configured"] else "Enter mobile number and verify OTP")},
        {"step": 3, "key": "digilocker", "label": "DigiLocker Identity Verification", "status": dl_status, "detail": ("Production DigiLocker verified" if acct.get("digilocker_verified") else "Sandbox only — production credentials required for live trading" if acct.get("digilocker_sandbox_verified") else "Official OAuth 2.0 / PKCE flow — never stores passwords or raw Aadhaar")},
        {"step": 4, "key": "pan", "label": "PAN Verification", "status": pan_status, "detail": acct.get("pan_masked") or ("Encrypted at rest; provider required for live verification" if not readiness["kyc_provider"]["configured"] else "Verify PAN via authorized KYC provider")},
        {"step": 5, "key": "liveness", "label": "Selfie & Liveness Verification", "status": live_status, "detail": "Verified by authorized provider" if acct.get("liveness_verified") else "Provider Configuration Required"},
        {"step": 6, "key": "compliance", "label": "Compliance Review", "status": comp_status, "detail": acct.get("rejection_reason") or ("Compliance review signed off" if comp_status == "VERIFIED" else "Requires completion of steps 1–5 before review")},
        {"step": 7, "key": "exchange", "label": "Exchange Account Connection", "status": "VERIFIED" if ex_verified > 0 else "PENDING", "detail": f"{ex_verified} verified trade-only connector(s) (withdrawals disabled)"},
        {"step": 8, "key": "activation", "label": "Trading Activation", "status": "VERIFIED" if acct.get("live_trading_activated") else "PENDING", "detail": "Active for authorized trades" if acct.get("live_trading_activated") else "Locked until steps 1–7 pass with explicit consent"},
    ]

    return {
        "account": acct,
        "inr_per_usdt": INR_PER_USDT,
        "metrics": {
            "wallet_balance_usdt": round(total_wallet, 2),
            "available_balance_usdt": round(usdt_avail, 2),
            "allocated_capital_usdt": round(alloc_live, 2),
            "locked_balance_usdt": round(usdt_locked, 2),
            "total_portfolio_value_usdt": round(total_wallet, 2),
            "total_deposits_usdt": round(total_deposits, 2),
            "total_withdrawals_usdt": round(total_withdrawals, 2),
            "realized_pnl_usdt": round(realized_live, 2),
            "unrealized_pnl_usdt": round(unrealized_live, 2),
            "trading_fees_usdt": round(float(lv.get("total_fees_usdt") or 0.0), 6),
            "funding_fees_usdt": round(float(lv.get("funding_fees_usdt") or 0.0), 6),
            "ai_trading_status": cfg.get("status", "STOPPED"),
            "ai_execution_mode": cfg.get("execution_mode", "PAPER"),
            "exchange_connected_count": ex_verified,
            "paper_vault_allocated_usdt_separate": round(float(pv.get("allocated_capital_usdt") or 0.0), 2),
        },
        "beneficiaries_count": len(bens),
        "consent_count": int(consent_cnt),
        "document_references": [
            {"id": d.get("id"), "doc_type": d.get("doc_type"), "doc_name": d.get("doc_name"), "issuer": d.get("issuer"), "environment": d.get("environment"), "verified_at": d.get("verified_at")}
            for d in doc_refs
        ],
        "status_history": status_hist,
        "verification_steps": verification_steps,
        "compliance_checklist": verification_steps,
        "provider_readiness": readiness,
        "non_custodial_notice": (
            "Preferred Architecture: Keep trading funds directly in your own verified exchange account "
            "(trade-only API permissions, withdrawals disabled). Subscription billing is separate from trading capital. "
            "SignalForge is software analytics & automation — not FIU-India approved or government licensed until formal regulatory approvals are completed."
        ),
    }
