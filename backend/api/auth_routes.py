"""Auth API — email/password signup, login, me, Google OAuth (session-based)."""
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx
try:
    from google.oauth2 import id_token as google_id_token
    from google.auth.transport import requests as google_requests
    _google_auth_available = True
except ImportError:
    _google_auth_available = False
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field

try:
    import firebase_admin.auth as firebase_auth
except Exception:  # pragma: no cover - optional dependency
    firebase_auth = None

from services import crypto_vault
from services.admin_auth import get_user_role, is_admin_email, is_user_suspended
from services.auth import (
    create_access_token,
    current_user,
    hash_password,
    new_user_id,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])

CURRENT_POLICY_VERSION = "2026-12-21"


def _db():
    from server import db as _database
    return _database


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=200)
    name: Optional[str] = None
    accept_terms: bool = False
    accept_privacy: bool = False
    accept_security: bool = False
    acknowledge_risk: bool = False


class AcceptPoliciesRequest(BaseModel):
    accept_terms: bool
    accept_privacy: bool
    accept_security: bool = True
    acknowledge_risk: bool
    policy_version: str = CURRENT_POLICY_VERSION


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class GoogleOAuthRequest(BaseModel):
    session_id: str = Field(..., description="Emergent OAuth session_id from URL fragment")


class FirebaseLoginRequest(BaseModel):
    id_token: str = Field(..., description="Firebase ID token")


async def _get_policy_status(u: Dict[str, Any]) -> Dict[str, Any]:
    if (
        u.get("policy_version") == CURRENT_POLICY_VERSION
        and u.get("policy_accepted_at")
        and u.get("terms_accepted")
        and u.get("privacy_accepted")
    ):
        return {
            "policies_accepted": True,
            "policy_version": u.get("policy_version"),
            "required_policy_version": CURRENT_POLICY_VERSION,
            "policy_accepted_at": u.get("policy_accepted_at"),
        }
    try:
        rows = await _db().policy_acceptances.find(
            {"user_id": u["id"], "policy_version": CURRENT_POLICY_VERSION}, {"_id": 0}
        ).sort("accepted_at", -1).limit(1).to_list(1)
        if rows:
            rec = rows[0]
            if (
                rec.get("terms_accepted")
                and rec.get("privacy_accepted")
                and rec.get("risk_acknowledged")
            ):
                return {
                    "policies_accepted": True,
                    "policy_version": rec.get("policy_version"),
                    "required_policy_version": CURRENT_POLICY_VERSION,
                    "policy_accepted_at": rec.get("accepted_at"),
                }
    except Exception:
        pass
    return {
        "policies_accepted": False,
        "policy_version": u.get("policy_version"),
        "required_policy_version": CURRENT_POLICY_VERSION,
        "policy_accepted_at": u.get("policy_accepted_at"),
    }


async def _record_policy_acceptance(
    user_id: str,
    email: str,
    request: Optional[Request] = None,
    source: str = "post_login_gate",
) -> Dict[str, Any]:
    now_iso = datetime.now(tz=timezone.utc).isoformat()
    ip = (request.client.host if request and request.client else "unknown") if request else "unknown"
    ua = (request.headers.get("user-agent", "Unknown Browser")[:180] if request else "Unknown Browser")
    record = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "email": email,
        "policy_version": CURRENT_POLICY_VERSION,
        "terms_accepted": True,
        "privacy_accepted": True,
        "security_accepted": True,
        "risk_acknowledged": True,
        "no_liability_acknowledged": True,
        "accepted_at": now_iso,
        "ip": ip,
        "user_agent": ua,
        "source": source,
    }
    await _db().policy_acceptances.insert_one(dict(record))
    try:
        await _db().users.update_one(
            {"id": user_id},
            {"$set": {
                "terms_accepted": True,
                "privacy_accepted": True,
                "security_accepted": True,
                "risk_acknowledged": True,
                "policy_version": CURRENT_POLICY_VERSION,
                "policy_accepted_at": now_iso,
            }},
        )
    except Exception:
        pass
    return {
        "policies_accepted": True,
        "policy_version": CURRENT_POLICY_VERSION,
        "required_policy_version": CURRENT_POLICY_VERSION,
        "policy_accepted_at": now_iso,
    }


def _serialize_user(
    u: Dict[str, Any],
    policy_status: Optional[Dict[str, Any]] = None,
    suspended: bool = False,
) -> Dict[str, Any]:
    ps = policy_status or {
        "policies_accepted": bool(
            u.get("policy_version") == CURRENT_POLICY_VERSION
            and u.get("policy_accepted_at")
            and u.get("terms_accepted")
            and u.get("privacy_accepted")
        ),
        "policy_version": u.get("policy_version"),
        "required_policy_version": CURRENT_POLICY_VERSION,
        "policy_accepted_at": u.get("policy_accepted_at"),
    }
    email = u.get("email", "")
    return {
        "id": u["id"],
        "email": email,
        "name": u.get("name"),
        "provider": u.get("provider", "email"),
        "picture": u.get("picture"),
        "two_factor_enabled": bool(u.get("two_factor_enabled", False)),
        "last_password_changed_at": u.get("last_password_changed_at"),
        "created_at": u.get("created_at"),
        "role": get_user_role(email),
        "is_admin": is_admin_email(email),
        "is_suspended": bool(suspended),
        "policies_accepted": bool(ps["policies_accepted"]),
        "policy_version": ps["policy_version"],
        "required_policy_version": ps["required_policy_version"],
        "policy_accepted_at": ps["policy_accepted_at"],
    }


async def _issue_session_token(
    user: Dict[str, Any],
    request: Optional[Request] = None,
    provider: Optional[str] = None,
) -> str:
    sid = str(uuid.uuid4())
    now_iso = datetime.now(tz=timezone.utc).isoformat()
    ip = (request.client.host if request and request.client else "unknown") if request else "unknown"
    ua = (request.headers.get("user-agent", "Unknown Browser")[:180] if request else "Unknown Browser")
    tv = int(user.get("token_version", 0))
    try:
        await _db().user_sessions.insert_one({
            "id": sid,
            "user_id": user["id"],
            "ip": ip,
            "user_agent": ua,
            "provider": provider or user.get("provider", "email"),
            "revoked": False,
            "created_at": now_iso,
            "last_seen_at": now_iso,
        })
        await _db().login_activity.insert_one({
            "id": str(uuid.uuid4()),
            "user_id": user["id"],
            "email": user.get("email"),
            "provider": provider or user.get("provider", "email"),
            "ip": ip,
            "user_agent": ua,
            "status": "success",
            "created_at": now_iso,
        })
    except Exception:
        pass
    return create_access_token(user["id"], user["email"], session_id=sid, token_version=tv)


@router.post("/signup")
async def signup(req: SignupRequest, request: Request):
    try:
        cfg = await _db().platform_config.find_one({"id": "global"}, {"_id": 0})
        if cfg and cfg.get("registrations_enabled") is False:
            raise HTTPException(
                status_code=403,
                detail="New user registrations are temporarily paused by administrator.",
            )
    except HTTPException:
        raise
    except Exception:
        pass
    if not (req.accept_terms and req.accept_privacy and req.acknowledge_risk):
        raise HTTPException(
            status_code=400,
            detail="You must accept the Terms of Service, Privacy Policy, Security Policy, and Trading Risk Disclosure (no liability for profit or loss) to register.",
        )
    email = req.email.lower().strip()
    existing = await _db().users.find_one({"email": email}, {"_id": 0})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    user = {
        "id": new_user_id(),
        "email": email,
        "name": req.name or email.split("@")[0],
        "password_hash": hash_password(req.password),
        "provider": "email",
        "picture": None,
        "token_version": 0,
        "two_factor_enabled": False,
        "created_at": datetime.now(tz=timezone.utc).isoformat(),
    }
    await _db().users.insert_one(dict(user))
    ps = await _record_policy_acceptance(user["id"], email, request=request, source="signup")
    token = await _issue_session_token(user, request=request, provider="email")
    return {"user": _serialize_user(user, ps), "token": token}


@router.post("/accept-policies")
async def accept_policies(
    req: AcceptPoliciesRequest,
    request: Request,
    user: Dict[str, Any] = Depends(current_user),
):
    if not (req.accept_terms and req.accept_privacy and req.accept_security and req.acknowledge_risk):
        raise HTTPException(
            status_code=400,
            detail="All policy checkboxes (Terms, Privacy, Security, and Risk Disclosure) must be accepted.",
        )
    doc = await _db().users.find_one({"id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    ps = await _record_policy_acceptance(doc["id"], doc["email"], request=request, source="post_login_gate")
    return {"status": "ok", "user": _serialize_user(doc, ps)}


@router.post("/login")
async def login(req: LoginRequest, request: Request):
    email = req.email.lower().strip()
    user = await _db().users.find_one({"email": email}, {"_id": 0})
    if not user or user.get("provider") != "email" or not user.get("password_hash"):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not verify_password(req.password, user["password_hash"]):
        try:
            await _db().login_activity.insert_one({
                "id": str(uuid.uuid4()),
                "user_id": user["id"],
                "email": email,
                "provider": "email",
                "ip": request.client.host if request.client else "unknown",
                "user_agent": request.headers.get("user-agent", "Unknown")[:180],
                "status": "failed",
                "created_at": datetime.now(tz=timezone.utc).isoformat(),
            })
        except Exception:
            pass
        raise HTTPException(status_code=401, detail="Invalid credentials")
    suspended, reason = await is_user_suspended(_db(), user["id"], user)
    if suspended:
        raise HTTPException(
            status_code=403,
            detail=f"Account suspended: {reason or 'Contact administrator.'}",
        )
    token = await _issue_session_token(user, request=request, provider="email")
    return {"user": _serialize_user(user, await _get_policy_status(user)), "token": token}


@router.post("/demo")
async def demo_login(request: Request):
    """1-Click Instant Demo Login for isolated sandbox preview (never shares owner/real IDs)."""
    email = "trader@signalforge.ai"
    user = await _db().users.find_one({"email": email}, {"_id": 0})
    if not user:
        user = {
            "id": "demo-trader-sandbox-0001",
            "email": email,
            "name": "Demo Trader (Sandbox)",
            "password_hash": hash_password(uuid.uuid4().hex),
            "provider": "demo",
            "picture": None,
            "token_version": 0,
            "created_at": datetime.now(tz=timezone.utc).isoformat(),
        }
        try:
            await _db().users.insert_one(dict(user))
        except Exception:
            pass
    suspended, reason = await is_user_suspended(_db(), user["id"], user)
    if suspended:
        raise HTTPException(
            status_code=403,
            detail=f"Account suspended: {reason or 'Contact administrator.'}",
        )
    token = await _issue_session_token(user, request=request, provider="demo")
    return {"user": _serialize_user(user, await _get_policy_status(user)), "token": token}


@router.post("/google")
async def google_oauth(req: GoogleOAuthRequest, request: Request):
    """
    Emergent Managed Google OAuth:
    Frontend redirects the user to https://auth.emergentagent.com/?redirect=<preview_url>
    After successful login, user comes back with #session_id=<id> in the URL fragment.
    Frontend extracts that and POSTs it here to complete sign-in.
    """
    if not req.session_id:
        raise HTTPException(status_code=400, detail="Missing session_id")
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                "https://demobackend.emergentagent.com/auth/v1/env/oauth/session-data",
                headers={"X-Session-ID": req.session_id},
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Failed to validate session: {e}")

    email = (data.get("email") or "").lower().strip()
    if not email:
        raise HTTPException(status_code=401, detail="Google session missing email")

    user = await _db().users.find_one({"email": email}, {"_id": 0})
    if not user:
        user = {
            "id": new_user_id(),
            "email": email,
            "name": data.get("name") or email.split("@")[0],
            "password_hash": None,
            "provider": "google",
            "picture": data.get("picture"),
            "created_at": datetime.now(tz=timezone.utc).isoformat(),
        }
        await _db().users.insert_one(dict(user))
    else:
        suspended, reason = await is_user_suspended(_db(), user["id"], user)
        if suspended:
            raise HTTPException(
                status_code=403,
                detail=f"Account suspended: {reason or 'Contact administrator.'}",
            )
        # Update picture/name if missing
        updates: Dict[str, Any] = {}
        if not user.get("picture") and data.get("picture"):
            updates["picture"] = data["picture"]
        if not user.get("name") and data.get("name"):
            updates["name"] = data["name"]
        if updates:
            await _db().users.update_one({"id": user["id"]}, {"$set": updates})
            user.update(updates)

    token = await _issue_session_token(user, request=request, provider="google")
    return {"user": _serialize_user(user, await _get_policy_status(user)), "token": token}


GOOGLE_CLIENT_ID = os.environ.get(
    "GOOGLE_CLIENT_ID",
    "152641593792-lk9n6hsi6d4k7uskr843h79cm09v9pdj.apps.googleusercontent.com",
)


class GoogleTokenRequest(BaseModel):
    credential: str = Field(..., description="Google ID token from Sign In with Google")


@router.post("/google-token")
async def google_token_login(req: GoogleTokenRequest, request: Request):
    """Sign in / sign up with a verified Google ID token (strict signature verification; never accepts unsigned JWTs)."""
    if not _google_auth_available:
        raise HTTPException(
            status_code=501,
            detail="google-auth library is not installed. Run: pip install google-auth",
        )
    try:
        idinfo = google_id_token.verify_oauth2_token(
            req.credential, google_requests.Request(), GOOGLE_CLIENT_ID,
            clock_skew_in_seconds=300,
        )
    except Exception as e:
        # Cryptographic online fallback via Google's official tokeninfo endpoint (rejects unsigned/forged JWTs)
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                ti_resp = await client.get(
                    "https://oauth2.googleapis.com/tokeninfo",
                    params={"id_token": req.credential},
                )
            if ti_resp.status_code != 200:
                raise HTTPException(status_code=401, detail=f"Invalid Google token: {e}")
            idinfo = ti_resp.json()
            if idinfo.get("aud") != GOOGLE_CLIENT_ID and idinfo.get("azp") != GOOGLE_CLIENT_ID:
                raise HTTPException(status_code=401, detail="Google token audience mismatch")
            if str(idinfo.get("email_verified")).lower() != "true":
                raise HTTPException(status_code=401, detail="Google email not verified")
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=401, detail=f"Invalid Google token: {e}")

    email = (idinfo.get("email") or "").lower().strip()
    if not email:
        raise HTTPException(status_code=401, detail="Google token missing email")

    user = await _db().users.find_one({"email": email}, {"_id": 0})
    if not user:
        user = {
            "id": new_user_id(),
            "email": email,
            "name": idinfo.get("name") or email.split("@")[0],
            "password_hash": None,
            "provider": "google",
            "picture": idinfo.get("picture"),
            "created_at": datetime.now(tz=timezone.utc).isoformat(),
        }
        await _db().users.insert_one(dict(user))
    else:
        suspended, reason = await is_user_suspended(_db(), user["id"], user)
        if suspended:
            raise HTTPException(
                status_code=403,
                detail=f"Account suspended: {reason or 'Contact administrator.'}",
            )
        updates = {}
        if not user.get("picture") and idinfo.get("picture"):
            updates["picture"] = idinfo["picture"]
        if not user.get("name") and idinfo.get("name"):
            updates["name"] = idinfo["name"]
        if updates:
            await _db().users.update_one({"id": user["id"]}, {"$set": updates})
            user.update(updates)

    token = await _issue_session_token(user, request=request, provider="google")
    return {"user": _serialize_user(user, await _get_policy_status(user)), "token": token}


@router.post("/firebase")
async def firebase_login(req: FirebaseLoginRequest, request: Request):
    if firebase_auth is None:
        raise HTTPException(status_code=501, detail="Firebase Admin SDK is not available")

    try:
        decoded = firebase_auth.verify_id_token(req.id_token)
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Invalid Firebase token: {e}")

    email = (decoded.get("email") or "").lower().strip()
    if not email:
        raise HTTPException(status_code=401, detail="Firebase token did not include an email")

    user = await _db().users.find_one({"email": email}, {"_id": 0})
    if not user:
        user = {
            "id": new_user_id(),
            "email": email,
            "name": decoded.get("name") or email.split("@")[0],
            "password_hash": None,
            "provider": "firebase",
            "picture": decoded.get("picture"),
            "created_at": datetime.now(tz=timezone.utc).isoformat(),
        }
        await _db().users.insert_one(dict(user))
    else:
        suspended, reason = await is_user_suspended(_db(), user["id"], user)
        if suspended:
            raise HTTPException(
                status_code=403,
                detail=f"Account suspended: {reason or 'Contact administrator.'}",
            )
    token = await _issue_session_token(user, request=request, provider="firebase")
    return {"user": _serialize_user(user, await _get_policy_status(user)), "token": token}


@router.get("/me")
async def me(user: Dict[str, Any] = Depends(current_user)):
    doc = await _db().users.find_one({"id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    return _serialize_user(doc, await _get_policy_status(doc))


class ProfileUpdateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    picture: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    current_password: Optional[str] = ""
    new_password: str = Field(..., min_length=8, max_length=200)


class DeleteAccountRequest(BaseModel):
    confirm_email: str


class TwoFactorCodeRequest(BaseModel):
    code: str


class TwoFactorDisableRequest(BaseModel):
    code: Optional[str] = ""
    password: Optional[str] = ""


@router.patch("/profile")
async def update_profile(req: ProfileUpdateRequest, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    updates: Dict[str, Any] = {"name": req.name.strip()}
    if req.picture is not None:
        updates["picture"] = req.picture.strip() or None
    await db.users.update_one({"id": user["id"]}, {"$set": updates})
    doc = await db.users.find_one({"id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    return {"status": "ok", "user": _serialize_user(doc, await _get_policy_status(doc))}


@router.post("/change-password")
async def change_password(
    req: ChangePasswordRequest,
    request: Request,
    user: Dict[str, Any] = Depends(current_user),
):
    db = _db()
    doc = await db.users.find_one({"id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    if doc.get("password_hash"):
        if not req.current_password or not verify_password(req.current_password, doc["password_hash"]):
            raise HTTPException(status_code=400, detail="Current password is incorrect")
    new_tv = int(doc.get("token_version", 0)) + 1
    now_iso = datetime.now(tz=timezone.utc).isoformat()
    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {
            "password_hash": hash_password(req.new_password),
            "token_version": new_tv,
            "last_password_changed_at": now_iso,
        }},
    )
    await db.user_sessions.update_many(
        {"user_id": user["id"]}, {"$set": {"revoked": True}}
    )
    updated_doc = await db.users.find_one({"id": user["id"]}, {"_id": 0}) or doc
    fresh_token = await _issue_session_token(updated_doc, request=request, provider="password_change")
    return {"status": "ok", "token": fresh_token, "last_password_changed_at": now_iso}


@router.get("/sessions")
async def list_sessions(user: Dict[str, Any] = Depends(current_user)):
    rows = await _db().user_sessions.find(
        {"user_id": user["id"]}, {"_id": 0}
    ).sort("created_at", -1).limit(50).to_list(50)
    current_sid = user.get("sid")
    active = []
    for r in rows:
        if r.get("revoked"):
            continue
        active.append({**r, "is_current": bool(current_sid and r.get("id") == current_sid)})
    return {"status": "ok", "sessions": active, "current_sid": current_sid}


@router.delete("/sessions/{session_id}")
async def revoke_session(session_id: str, user: Dict[str, Any] = Depends(current_user)):
    res = await _db().user_sessions.update_one(
        {"id": session_id, "user_id": user["id"]},
        {"$set": {"revoked": True}},
    )
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"status": "ok", "revoked_session_id": session_id}


@router.post("/sessions/revoke-others")
async def revoke_other_sessions(user: Dict[str, Any] = Depends(current_user)):
    current_sid = user.get("sid")
    rows = await _db().user_sessions.find({"user_id": user["id"]}, {"_id": 0}).to_list(200)
    revoked = 0
    for r in rows:
        if r.get("revoked"):
            continue
        if current_sid and r.get("id") == current_sid:
            continue
        await _db().user_sessions.update_one(
            {"id": r["id"], "user_id": user["id"]},
            {"$set": {"revoked": True}},
        )
        revoked += 1
    return {"status": "ok", "revoked_count": revoked}


@router.post("/logout-all")
async def logout_all_devices(user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    doc = await db.users.find_one({"id": user["id"]}, {"_id": 0})
    new_tv = int((doc or {}).get("token_version", 0)) + 1
    await db.users.update_one({"id": user["id"]}, {"$set": {"token_version": new_tv}})
    await db.user_sessions.update_many(
        {"user_id": user["id"]}, {"$set": {"revoked": True}}
    )
    return {"status": "ok", "token_version": new_tv, "message": "Signed out from all devices"}


@router.get("/login-activity")
async def get_login_activity(user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    rows = await db.login_activity.find(
        {"user_id": user["id"]}, {"_id": 0}
    ).sort("created_at", -1).limit(50).to_list(50)
    if not rows:
        try:
            sess_rows = await db.user_sessions.find(
                {"user_id": user["id"]}, {"_id": 0}
            ).sort("created_at", -1).limit(30).to_list(30)
            rows = [
                {
                    "id": s.get("id"),
                    "user_id": s.get("user_id"),
                    "email": user.get("email"),
                    "provider": s.get("provider", "email"),
                    "ip": s.get("ip", "unknown"),
                    "user_agent": s.get("user_agent", "Unknown Browser"),
                    "status": "revoked" if s.get("revoked") else "success",
                    "created_at": s.get("created_at"),
                }
                for s in sess_rows
            ]
        except Exception:
            pass
    return {"status": "ok", "activity": rows}


@router.post("/2fa/setup")
async def setup_2fa(user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    doc = await db.users.find_one({"id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    secret = crypto_vault.generate_totp_secret()
    uri = crypto_vault.build_totp_uri(secret, doc["email"])
    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {"two_factor_pending_secret_enc": crypto_vault.encrypt_secret(secret)}},
    )
    return {
        "status": "ok",
        "secret": secret,
        "otpauth_uri": uri,
        "instructions": "Add this secret key to Google Authenticator, Authy, or 1Password, then confirm with the 6-digit code.",
    }


@router.post("/2fa/enable")
async def enable_2fa(req: TwoFactorCodeRequest, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    doc = await db.users.find_one({"id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    pending_enc = doc.get("two_factor_pending_secret_enc") or ""
    secret = crypto_vault.decrypt_secret(pending_enc)
    if not secret:
        raise HTTPException(status_code=400, detail="Run 2FA setup first before confirming a code.")
    if not crypto_vault.verify_totp_code(secret, req.code):
        raise HTTPException(status_code=400, detail="Invalid 6-digit verification code. Check your device clock and try again.")
    plain_codes, hashed_codes = crypto_vault.generate_backup_codes(8)
    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {
            "two_factor_enabled": True,
            "two_factor_secret_enc": crypto_vault.encrypt_secret(secret),
            "two_factor_pending_secret_enc": "",
            "two_factor_backup_hashes": hashed_codes,
        }},
    )
    return {"status": "ok", "two_factor_enabled": True, "backup_codes": plain_codes}


@router.post("/2fa/disable")
async def disable_2fa(req: TwoFactorDisableRequest, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    doc = await db.users.find_one({"id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    secret = crypto_vault.decrypt_secret(doc.get("two_factor_secret_enc") or "")
    verified = False
    if req.code and secret and crypto_vault.verify_totp_code(secret, req.code):
        verified = True
    elif req.code:
        h = crypto_vault.hash_backup_code(req.code)
        if h in (doc.get("two_factor_backup_hashes") or []):
            verified = True
    elif req.password and doc.get("password_hash") and verify_password(req.password, doc["password_hash"]):
        verified = True
    if not verified:
        raise HTTPException(status_code=400, detail="Provide a valid 6-digit 2FA code, backup code, or current password.")
    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {
            "two_factor_enabled": False,
            "two_factor_secret_enc": "",
            "two_factor_pending_secret_enc": "",
            "two_factor_backup_hashes": [],
        }},
    )
    return {"status": "ok", "two_factor_enabled": False}


@router.delete("/account")
async def delete_account(req: DeleteAccountRequest, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    doc = await db.users.find_one({"id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    if req.confirm_email.strip().lower() != str(doc.get("email", "")).lower():
        raise HTTPException(status_code=400, detail="Confirmation email does not match your account email.")
    uid = user["id"]
    for coll in (
        "exchange_settings", "exchange_api_keys", "user_settings",
        "user_sessions", "login_activity", "watchlists", "alerts",
        "bots", "notifications", "ai_trader_configs", "ai_trader_positions",
        "policy_acceptances",
    ):
        try:
            await getattr(db, coll).delete_many({"user_id": uid})
        except Exception:
            pass
    await db.users.delete_one({"id": uid})
    return {"status": "ok", "deleted": True}
