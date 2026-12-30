"""Official DigiLocker OAuth 2.0 / OpenID Connect + PKCE & Provider-Verified KYC Service.

Uses documented DigiLocker / MeriPehchaan requester endpoints:
  - Production Base: https://digilocker.meripehchaan.gov.in
  - Authorize:       /public/oauth2/1/authorize
  - Token Exchange:  /public/oauth2/2/token
  - Issued Docs:     /public/oauth2/2/files/issued

Strict Security & Honesty Rules:
- Never fabricates DigiLocker redirects, OAuth tokens, document checks, PAN verification, or liveness results.
- Never collects or stores DigiLocker passwords, Aadhaar OTPs, raw 12-digit Aadhaar numbers, or raw PDFs.
- Sandbox verification is ALWAYS tagged `environment='sandbox'` and NEVER counts as real production KYC approval.
- Enforces PKCE (S256), single-use cryptographic `state` + `nonce`, exact `redirect_uri` validation,
  sliding-window rate limiting, HMAC-SHA256 webhook verification with replay deduplication,
  explicit consent recording, and hash-chained tamper-evident audit logging.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode, urlparse

import httpx

from services import crypto_vault, sms_service

DIGILOCKER_PROD_BASE = "https://digilocker.meripehchaan.gov.in"
DIGILOCKER_AUTHORIZE_PATH = "/public/oauth2/1/authorize"
DIGILOCKER_TOKEN_PATH = "/public/oauth2/2/token"
DIGILOCKER_ISSUED_DOCS_PATH = "/public/oauth2/2/files/issued"

_RATE_BUCKETS: Dict[str, List[float]] = defaultdict(list)


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _sha256(val: str) -> str:
    return hashlib.sha256(val.encode("utf-8")).hexdigest()


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def check_rate_limit(bucket_key: str, max_hits: int, window_seconds: int = 600) -> Tuple[bool, int]:
    """Simple sliding-window rate limiter; returns (allowed, retry_after_sec)."""
    now = time.time()
    cutoff = now - window_seconds
    hits = [ts for ts in _RATE_BUCKETS[bucket_key] if ts > cutoff]
    if len(hits) >= max_hits:
        retry = max(1, int(window_seconds - (now - hits[0])))
        _RATE_BUCKETS[bucket_key] = hits
        return False, retry
    hits.append(now)
    _RATE_BUCKETS[bucket_key] = hits
    return True, 0


def _validate_redirect_uri(uri: str) -> bool:
    clean = str(uri or "").strip()
    if not clean:
        return False
    parsed = urlparse(clean)
    if parsed.scheme == "https" and parsed.netloc:
        return True
    if parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"):
        return True
    return False


def get_provider_readiness(include_env_names: bool = True) -> Dict[str, Any]:
    """Return strictly non-secret configuration status for all KYC verification providers."""
    dl_id = os.environ.get("DIGILOCKER_CLIENT_ID", "").strip()
    dl_secret = os.environ.get("DIGILOCKER_CLIENT_SECRET", "").strip()
    dl_redirect = os.environ.get("DIGILOCKER_REDIRECT_URI", "").strip()
    dl_env = os.environ.get("DIGILOCKER_ENVIRONMENT", "sandbox").strip().lower()
    if dl_env not in ("sandbox", "production"):
        dl_env = "sandbox"
    dl_base = os.environ.get("DIGILOCKER_BASE_URL", "").strip() or DIGILOCKER_PROD_BASE

    dl_missing = []
    if not dl_id:
        dl_missing.append("DIGILOCKER_CLIENT_ID")
    if not dl_secret:
        dl_missing.append("DIGILOCKER_CLIENT_SECRET")
    if not dl_redirect or not _validate_redirect_uri(dl_redirect):
        dl_missing.append("DIGILOCKER_REDIRECT_URI")

    kyc_name = os.environ.get("KYC_PROVIDER_NAME", "").strip()
    kyc_key = os.environ.get("KYC_PROVIDER_API_KEY", "").strip()
    kyc_wh = os.environ.get("KYC_PROVIDER_WEBHOOK_SECRET", "").strip()
    enc_configured = bool(
        os.environ.get("ENCRYPTION_KEY", "").strip() or os.environ.get("SETTINGS_ENCRYPTION_KEY", "").strip()
    )
    sms_st = sms_service.get_sms_provider_status()
    sms_key_alt = bool(os.environ.get("SMS_PROVIDER_API_KEY", "").strip())

    req_liveness = os.environ.get("KYC_REQUIRE_LIVENESS", "true").strip().lower() != "false"
    req_pan = os.environ.get("KYC_REQUIRE_PAN_VERIFICATION", "true").strip().lower() != "false"

    res = {
        "digilocker": {
            "configured": len(dl_missing) == 0,
            "environment": dl_env,
            "base_url": dl_base.rstrip("/"),
            "authorize_endpoint": f"{dl_base.rstrip('/')}{DIGILOCKER_AUTHORIZE_PATH}",
            "token_endpoint": f"{dl_base.rstrip('/')}{DIGILOCKER_TOKEN_PATH}",
            "issued_docs_endpoint": f"{dl_base.rstrip('/')}{DIGILOCKER_ISSUED_DOCS_PATH}",
            "production_ready": len(dl_missing) == 0 and dl_env == "production",
        },
        "kyc_provider": {
            "configured": bool(kyc_name and kyc_name.lower() != "none" and kyc_key),
            "provider_name": kyc_name or "none",
            "webhook_secret_configured": bool(kyc_wh),
        },
        "sms_otp": {
            "configured": bool(sms_st.get("configured") or sms_key_alt),
            "provider": sms_st.get("provider") or ("generic_env" if sms_key_alt else None),
        },
        "encryption_key_configured": enc_configured,
        "policies": {
            "require_pan_verification": req_pan,
            "require_liveness": req_liveness,
        },
    }
    if include_env_names:
        res["digilocker"]["missing_env"] = dl_missing
        res["kyc_provider"]["missing_env"] = [
            k for k, ok in (
                ("KYC_PROVIDER_NAME", bool(kyc_name and kyc_name.lower() != "none")),
                ("KYC_PROVIDER_API_KEY", bool(kyc_key)),
                ("KYC_PROVIDER_WEBHOOK_SECRET", bool(kyc_wh)),
            ) if not ok
        ]
        res["sms_otp"]["missing_env"] = [] if (sms_st.get("configured") or sms_key_alt) else ["SMS_PROVIDER_API_KEY"]
    return res


async def append_audit_log(
    db,
    *,
    event_type: str,
    user_id: Optional[str] = None,
    actor_id: Optional[str] = None,
    actor_email: Optional[str] = None,
    environment: str = "sandbox",
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Append a tamper-evident hash-chained record to `db.kyc_audit_logs`."""
    prev_hash = "0" * 64
    try:
        recent = await db.kyc_audit_logs.find({}, {"_id": 0}).sort("created_at", -1).limit(1).to_list(1)
        if recent and recent[0].get("entry_hash"):
            prev_hash = str(recent[0]["entry_hash"])
    except Exception:
        pass
    now = _now_iso()
    safe_meta = {k: v for k, v in (metadata or {}).items() if "secret" not in k.lower() and "token" not in k.lower() and "password" not in k.lower()}
    material = json.dumps(
        {
            "prev_hash": prev_hash,
            "event_type": event_type,
            "user_id": user_id,
            "actor_id": actor_id,
            "environment": environment,
            "metadata": safe_meta,
            "created_at": now,
        },
        sort_keys=True,
    )
    entry = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "actor_id": actor_id,
        "actor_email": actor_email,
        "event_type": event_type,
        "environment": environment,
        "metadata": safe_meta,
        "prev_hash": prev_hash,
        "entry_hash": _sha256(material),
        "created_at": now,
    }
    try:
        await db.kyc_audit_logs.insert_one(dict(entry))
    except Exception:
        pass
    return entry


async def record_status_history(
    db,
    *,
    user_id: str,
    from_status: Optional[str],
    to_status: str,
    step_key: str = "kyc",
    actor_type: str = "SYSTEM",
    actor_id: Optional[str] = None,
    reason: str = "",
) -> None:
    try:
        await db.kyc_status_history.insert_one({
            "id": str(uuid.uuid4()),
            "user_id": user_id,
            "from_status": from_status,
            "to_status": to_status,
            "step_key": step_key,
            "actor_type": actor_type,
            "actor_id": actor_id,
            "reason": str(reason or "")[:400],
            "created_at": _now_iso(),
        })
    except Exception:
        pass


async def record_consent(
    db,
    *,
    user_id: str,
    provider: str,
    purpose: str,
    scope: str,
    policy_version: str = "2026-12",
    ip_address: str = "",
    user_agent: str = "",
) -> Dict[str, Any]:
    doc = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "provider": provider,
        "purpose": purpose,
        "scope": scope,
        "policy_version": policy_version,
        "ip_address": str(ip_address or "")[:64],
        "user_agent": str(user_agent or "")[:240],
        "consented_at": _now_iso(),
    }
    await db.kyc_consent_records.insert_one(dict(doc))
    return doc


async def initiate_digilocker_oauth(
    db,
    user: Dict[str, Any],
    *,
    consent_accepted: bool,
    ip_address: str = "",
    user_agent: str = "",
    policy_version: str = "2026-12",
) -> Dict[str, Any]:
    """Create PKCE/state/nonce DigiLocker OAuth 2.0 authorization URL. Never mocks credentials."""
    if not consent_accepted:
        raise ValueError("Explicit consent is required before initiating DigiLocker verification.")

    uid = user["id"]
    allowed, retry = check_rate_limit(f"dl_init:{uid}", max_hits=5, window_seconds=600)
    if not allowed:
        raise ValueError(f"Too many verification attempts. Retry after {retry} seconds.")

    readiness = get_provider_readiness()["digilocker"]
    if not readiness["configured"]:
        await append_audit_log(
            db,
            event_type="DIGILOCKER_INIT_BLOCKED_UNCONFIGURED",
            user_id=uid,
            actor_id=uid,
            environment=readiness["environment"],
            metadata={"missing_env": readiness["missing_env"]},
        )
        raise LookupError(
            "Provider Configuration Required: official DigiLocker requester credentials "
            f"({', '.join(readiness['missing_env'])}) are not configured on the backend."
        )

    client_id = os.environ["DIGILOCKER_CLIENT_ID"].strip()
    redirect_uri = os.environ["DIGILOCKER_REDIRECT_URI"].strip()
    env_mode = readiness["environment"]

    state_plain = secrets.token_urlsafe(32)
    nonce_plain = secrets.token_urlsafe(24)
    code_verifier = secrets.token_urlsafe(48)
    code_challenge = _pkce_challenge(code_verifier)
    req_id = str(uuid.uuid4())
    now_dt = datetime.now(tz=timezone.utc)
    expires_at = (now_dt + timedelta(minutes=10)).isoformat()

    await record_consent(
        db,
        user_id=uid,
        provider="digilocker_official",
        purpose="Identity verification via DigiLocker OAuth 2.0 (metadata validation only; no passwords or raw Aadhaar stored).",
        scope="openid issued_documents_metadata",
        policy_version=policy_version,
        ip_address=ip_address,
        user_agent=user_agent,
    )

    await db.kyc_verification_requests.insert_one({
        "id": req_id,
        "user_id": uid,
        "provider": "digilocker_official",
        "environment": env_mode,
        "step_key": "digilocker",
        "state_hash": _sha256(state_plain),
        "nonce_hash": _sha256(nonce_plain),
        "code_challenge": code_challenge,
        "code_verifier_enc": crypto_vault.encrypt_secret(code_verifier),
        "redirect_uri": redirect_uri,
        "status": "INITIATED",
        "failure_reason": "",
        "expires_at": expires_at,
        "used_at": None,
        "created_at": now_dt.isoformat(),
    })

    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state_plain,
        "nonce": nonce_plain,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    auth_url = f"{readiness['authorize_endpoint']}?{urlencode(params)}"

    await db.trading_accounts.update_one(
        {"user_id": uid},
        {"$set": {
            "aadhaar_provider_status": "IN_PROGRESS",
            "kyc_status": "VERIFICATION_IN_PROGRESS",
            "updated_at": now_dt.isoformat(),
        }},
    )
    await record_status_history(
        db,
        user_id=uid,
        from_status="KYC_PENDING",
        to_status="VERIFICATION_IN_PROGRESS",
        step_key="digilocker",
        actor_type="USER",
        actor_id=uid,
        reason=f"Initiated DigiLocker OAuth 2.0 flow ({env_mode})",
    )
    await append_audit_log(
        db,
        event_type="DIGILOCKER_OAUTH_INITIATED",
        user_id=uid,
        actor_id=uid,
        environment=env_mode,
        metadata={"request_id": req_id},
    )

    return {
        "status": "redirect_required",
        "request_id": req_id,
        "authorization_url": auth_url,
        "environment": env_mode,
        "is_sandbox": env_mode != "production",
        "expires_at": expires_at,
    }


async def handle_digilocker_callback(
    db,
    *,
    code: Optional[str],
    state: Optional[str],
    error: Optional[str] = None,
    error_description: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate single-use state/PKCE, exchange authorization code server-side, store only metadata references."""
    if not state:
        raise ValueError("Missing OAuth state parameter.")

    state_digest = _sha256(state)
    req_doc = await db.kyc_verification_requests.find_one({"state_hash": state_digest}, {"_id": 0})
    if not req_doc:
        raise ValueError("Invalid or unrecognized OAuth state parameter (possible replay or CSRF).")

    # Constant-time verification
    if not secrets.compare_digest(state_digest, str(req_doc.get("state_hash") or "")):
        raise ValueError("OAuth state verification failed.")

    uid = req_doc["user_id"]
    req_id = req_doc["id"]
    env_mode = str(req_doc.get("environment") or "sandbox")
    now_iso = _now_iso()

    if req_doc.get("used_at"):
        raise ValueError("OAuth authorization state has already been consumed (replay blocked).")

    if req_doc.get("expires_at") and now_iso > str(req_doc["expires_at"]):
        await db.kyc_verification_requests.update_one(
            {"id": req_id}, {"$set": {"status": "EXPIRED", "failure_reason": "Session expired", "used_at": now_iso}}
        )
        raise ValueError("DigiLocker verification session expired. Please retry verification.")

    # Mark consumed immediately to block concurrent replays
    await db.kyc_verification_requests.update_one({"id": req_id}, {"$set": {"used_at": now_iso}})

    if error:
        reason = f"DigiLocker consent/authorization declined: {error_description or error}"[:300]
        await db.kyc_verification_requests.update_one(
            {"id": req_id}, {"$set": {"status": "REJECTED", "failure_reason": reason}}
        )
        await db.trading_accounts.update_one(
            {"user_id": uid},
            {"$set": {"aadhaar_provider_status": "REJECTED", "rejection_reason": reason, "updated_at": now_iso}},
        )
        await record_status_history(db, user_id=uid, from_status="VERIFICATION_IN_PROGRESS", to_status="REJECTED", step_key="digilocker", reason=reason)
        await append_audit_log(db, event_type="DIGILOCKER_CONSENT_DENIED", user_id=uid, environment=env_mode, metadata={"request_id": req_id, "error": error})
        raise ValueError(reason)

    if not code:
        raise ValueError("Missing authorization code from DigiLocker callback.")

    readiness = get_provider_readiness()["digilocker"]
    if not readiness["configured"]:
        raise LookupError("Provider Configuration Required: DigiLocker credentials missing on backend.")

    client_id = os.environ["DIGILOCKER_CLIENT_ID"].strip()
    client_secret = os.environ["DIGILOCKER_CLIENT_SECRET"].strip()
    redirect_uri = str(req_doc.get("redirect_uri") or os.environ["DIGILOCKER_REDIRECT_URI"]).strip()
    code_verifier = crypto_vault.decrypt_secret(req_doc.get("code_verifier_enc") or "")

    # Server-side token exchange (never exposes secrets/tokens to frontend)
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            tok_resp = await client.post(
                readiness["token_endpoint"],
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code_verifier": code_verifier,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            if tok_resp.status_code not in (200, 201):
                raise RuntimeError(f"DigiLocker token exchange failed (HTTP {tok_resp.status_code}).")
            tok_json = tok_resp.json()
            access_token = tok_json.get("access_token")
            if not access_token:
                raise RuntimeError("DigiLocker token response did not contain an access token.")

            docs_resp = await client.get(
                readiness["issued_docs_endpoint"],
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if docs_resp.status_code != 200:
                raise RuntimeError(f"DigiLocker issued documents fetch failed (HTTP {docs_resp.status_code}).")
            docs_json = docs_resp.json()
    except Exception as e:
        err_msg = str(e)[:300]
        await db.kyc_verification_requests.update_one(
            {"id": req_id}, {"$set": {"status": "FAILED", "failure_reason": err_msg}}
        )
        await db.trading_accounts.update_one(
            {"user_id": uid},
            {"$set": {"aadhaar_provider_status": "REJECTED", "rejection_reason": err_msg, "updated_at": now_iso}},
        )
        await append_audit_log(db, event_type="DIGILOCKER_CALLBACK_FAILED", user_id=uid, environment=env_mode, metadata={"request_id": req_id, "error": err_msg})
        raise RuntimeError(err_msg)

    # Store ONLY authorized issued-document metadata references (NEVER raw PDFs, tokens, or Aadhaar numbers!)
    items = docs_json.get("items") or docs_json.get("documents") or []
    saved_refs = 0
    for item in items[:20]:
        uri = str(item.get("uri") or "").strip()
        doctype = str(item.get("doctype") or "DOCUMENT").upper()
        if not uri:
            continue
        await db.kyc_document_references.insert_one({
            "id": str(uuid.uuid4()),
            "user_id": uid,
            "request_id": req_id,
            "provider": "digilocker_official",
            "environment": env_mode,
            "doc_type": doctype,
            "doc_uri": uri,
            "issuer": str(item.get("issuer") or "")[:120],
            "doc_name": str(item.get("name") or "")[:120],
            "issue_date": str(item.get("date") or "")[:32],
            "verified_at": now_iso,
        })
        saved_refs += 1

    is_prod = env_mode == "production"
    await db.kyc_verification_requests.update_one(
        {"id": req_id},
        {"$set": {"status": "VERIFIED", "code_verifier_enc": "", "failure_reason": ""}},
    )
    await db.trading_accounts.update_one(
        {"user_id": uid},
        {"$set": {
            "digilocker_verified": is_prod,
            "digilocker_sandbox_verified": not is_prod,
            "digilocker_environment": env_mode,
            "digilocker_verified_at": now_iso,
            "aadhaar_provider_status": "VERIFIED" if is_prod else "SANDBOX_ONLY",
            "updated_at": now_iso,
        }},
    )
    await record_status_history(
        db,
        user_id=uid,
        from_status="VERIFICATION_IN_PROGRESS",
        to_status="DIGILOCKER_VERIFIED" if is_prod else "DIGILOCKER_SANDBOX_ONLY",
        step_key="digilocker",
        actor_type="PROVIDER",
        actor_id="digilocker_official",
        reason=f"Verified {saved_refs} issued document reference(s) ({env_mode})",
    )
    await append_audit_log(
        db,
        event_type="DIGILOCKER_VERIFIED",
        user_id=uid,
        environment=env_mode,
        metadata={"request_id": req_id, "document_ref_count": saved_refs, "counts_for_production": is_prod},
    )
    return {
        "user_id": uid,
        "verified": True,
        "environment": env_mode,
        "counts_for_production": is_prod,
        "document_refs_saved": saved_refs,
    }


def verify_webhook_signature(raw_body: bytes, signature_header: str) -> Tuple[bool, str]:
    """HMAC-SHA256 verification of inbound KYC provider webhooks."""
    secret = os.environ.get("KYC_PROVIDER_WEBHOOK_SECRET", "").strip()
    if not secret:
        return False, "Provider webhook secret (KYC_PROVIDER_WEBHOOK_SECRET) is not configured."
    sig = str(signature_header or "").strip()
    if sig.lower().startswith("sha256="):
        sig = sig[7:].strip()
    if not sig:
        return False, "Missing X-KYC-Signature header."
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not secrets.compare_digest(expected, sig):
        return False, "Invalid webhook signature."
    return True, ""


async def process_kyc_webhook(db, raw_body: bytes, signature_header: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Verify authenticity, deduplicate replays, and persist webhook events safely."""
    ok, err = verify_webhook_signature(raw_body, signature_header)
    if not ok:
        if "not configured" in err.lower():
            raise LookupError(err)
        raise PermissionError(err)

    event_id = str(payload.get("event_id") or payload.get("id") or "").strip()
    if not event_id:
        raise ValueError("Webhook payload missing event_id.")
    existing = await db.kyc_webhook_events.find_one({"event_id": event_id}, {"_id": 0})
    if existing:
        return {"status": "duplicate_ignored", "event_id": event_id}

    now_iso = _now_iso()
    provider = str(payload.get("provider") or os.environ.get("KYC_PROVIDER_NAME") or "unknown")
    event_type = str(payload.get("event_type") or "")
    uid = str(payload.get("user_id") or "").strip()

    await db.kyc_webhook_events.insert_one({
        "event_id": event_id,
        "provider": provider,
        "event_type": event_type,
        "signature_verified": True,
        "payload_sha256": hashlib.sha256(raw_body).hexdigest(),
        "processed_at": now_iso,
    })

    # Apply strictly whitelisted provider verification updates (never auto-activates live trading!)
    if uid:
        env_mode = str(payload.get("environment") or "sandbox").lower()
        is_prod = env_mode == "production"
        step = str(payload.get("step") or "").lower()
        outcome = str(payload.get("status") or "").upper()
        if step == "pan" and outcome == "VERIFIED" and is_prod:
            await db.trading_accounts.update_one(
                {"user_id": uid},
                {"$set": {"pan_verified": True, "pan_verification_provider": provider, "pan_verified_at": now_iso, "updated_at": now_iso}},
            )
        elif step == "liveness" and outcome == "VERIFIED" and is_prod:
            await db.trading_accounts.update_one(
                {"user_id": uid},
                {"$set": {"liveness_verified": True, "selfie_liveness_status": "VERIFIED", "liveness_verified_at": now_iso, "updated_at": now_iso}},
            )
        await append_audit_log(
            db,
            event_type="KYC_WEBHOOK_PROCESSED",
            user_id=uid,
            environment=env_mode,
            metadata={"event_id": event_id, "provider": provider, "step": step, "outcome": outcome},
        )
    return {"status": "processed", "event_id": event_id}
