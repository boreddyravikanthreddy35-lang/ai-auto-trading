"""Strict server-side Admin RBAC, account suspension guard, step-up MFA, and audit logging."""
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Set, Tuple

from fastapi import Depends, HTTPException, Request, status

from services import crypto_vault
from services.auth import current_user

PRIMARY_ADMIN_EMAIL = "boreddyravikanthreddy35@gmail.com"


def get_admin_emails() -> Set[str]:
    """Return normalized allowlist of authorized admin emails (strict default: owner Gmail only)."""
    raw = os.environ.get("ADMIN_EMAILS", "").strip()
    if not raw:
        return {PRIMARY_ADMIN_EMAIL}
    parsed = {e.strip().lower() for e in raw.split(",") if e.strip()}
    return parsed or {PRIMARY_ADMIN_EMAIL}


def is_admin_email(email: Optional[str]) -> bool:
    if not email:
        return False
    return str(email).strip().lower() in get_admin_emails()


def get_user_role(email: Optional[str]) -> str:
    return "super_admin" if is_admin_email(email) else "user"


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


async def is_user_suspended(db, user_id: str, user_doc: Optional[Dict[str, Any]] = None) -> Tuple[bool, Optional[str]]:
    """Check durable `user_account_controls` plus legacy `users.is_suspended` flag."""
    email = (user_doc or {}).get("email")
    if email and is_admin_email(email):
        return False, None
    try:
        ctrl = await db.user_account_controls.find_one({"user_id": user_id}, {"_id": 0})
        if ctrl:
            if ctrl.get("is_suspended"):
                return True, ctrl.get("reason") or "Account suspended by administrator."
            return False, None
    except Exception:
        pass
    if user_doc and user_doc.get("is_suspended"):
        return True, user_doc.get("suspension_reason") or "Account suspended by administrator."
    return False, None


async def log_admin_audit(
    db,
    *,
    actor_id: Optional[str],
    actor_email: Optional[str],
    action: str,
    target_type: str = "system",
    target_id: str = "",
    reason: str = "",
    status: str = "success",
    metadata: Optional[Dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> Dict[str, Any]:
    """Append an immutable entry to `admin_audit_logs` (never store secrets or tokens)."""
    safe_meta: Dict[str, Any] = {}
    if isinstance(metadata, dict):
        blocked = ("password", "secret", "token", "api_key", "signature", "passphrase", "totp")
        for k, v in metadata.items():
            if any(b in str(k).lower() for b in blocked):
                continue
            safe_meta[str(k)] = v
    ip = (request.client.host if request and request.client else "unknown") if request else "unknown"
    ua = (request.headers.get("user-agent", "Unknown")[:180] if request else "Unknown")
    doc = {
        "id": str(uuid.uuid4()),
        "actor_id": actor_id or "anonymous",
        "actor_email": (actor_email or "unknown").lower(),
        "action": action,
        "target_type": target_type,
        "target_id": str(target_id or ""),
        "reason": str(reason or "")[:500],
        "status": status,
        "metadata": safe_meta,
        "ip": ip,
        "user_agent": ua,
        "created_at": _now_iso(),
    }
    try:
        await db.admin_audit_logs.insert_one(dict(doc))
    except Exception:
        pass
    return doc


async def require_admin(
    request: Request,
    user: Dict[str, Any] = Depends(current_user),
) -> Dict[str, Any]:
    """Server-side authorization dependency: strictly enforces ADMIN_EMAILS allowlist."""
    email = str(user.get("email") or "").strip().lower()
    if not is_admin_email(email):
        from server import db as _db
        await log_admin_audit(
            _db,
            actor_id=user.get("id"),
            actor_email=email,
            action="admin_access_denied",
            target_type="endpoint",
            target_id=str(request.url.path),
            reason="Unauthorized non-admin user attempted to access admin API.",
            status="denied",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access is restricted to the authorized owner account.",
        )
    return {**user, "email": email, "role": "super_admin", "is_admin": True}


async def verify_admin_step_up(
    db,
    admin_user: Dict[str, Any],
    confirm_text: str,
    totp_code: str = "",
) -> None:
    """Require explicit CONFIRM text plus live TOTP 2FA code whenever 2FA is enabled."""
    if str(confirm_text or "").strip().upper() != "CONFIRM":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Please type "CONFIRM" to authorize this administrative action.',
        )
    doc = await db.users.find_one({"id": admin_user["id"]}, {"_id": 0})
    if doc and doc.get("two_factor_enabled"):
        code = str(totp_code or "").strip()
        if not code:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your admin account has 2FA enabled. Provide a valid 6-digit authenticator code.",
            )
        secret = crypto_vault.decrypt_secret(doc.get("two_factor_secret_enc") or "")
        ok = bool(secret and crypto_vault.verify_totp_code(secret, code))
        if not ok:
            h = crypto_vault.hash_backup_code(code)
            if h in (doc.get("two_factor_backup_hashes") or []):
                ok = True
        if not ok:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid 2FA verification code for high-risk admin action.",
            )
