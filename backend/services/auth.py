"""Auth service — email/password with JWT, plus password hashing."""
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

JWT_SECRET = os.environ.get("JWT_SECRET", "crypto-ai-signal-forge-super-secret-key-change-me")
JWT_ALG = "HS256"
JWT_EXPIRE_DAYS = 30

security = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def create_access_token(
    user_id: str,
    email: str,
    session_id: Optional[str] = None,
    token_version: int = 0,
) -> str:
    payload: Dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "tv": int(token_version or 0),
        "iat": datetime.now(tz=timezone.utc),
        "exp": datetime.now(tz=timezone.utc) + timedelta(days=JWT_EXPIRE_DAYS),
    }
    if session_id:
        payload["sid"] = session_id
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)


def decode_token(token: str) -> Dict[str, Any]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")


def new_user_id() -> str:
    return str(uuid.uuid4())


async def _check_session_and_version(payload: Dict[str, Any]) -> None:
    """Enforce server-side session revocation & Sign-Out-All-Devices token version."""
    user_id = payload.get("sub")
    if not user_id:
        return
    try:
        from server import db
        token_tv = int(payload.get("tv", 0))
        u_doc = await db.users.find_one({"id": user_id}, {"_id": 0})
        if u_doc is not None:
            current_tv = int(u_doc.get("token_version", 0))
            if token_tv < current_tv:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Session revoked. Please sign in again.",
                )
            from services.admin_auth import is_user_suspended
            suspended, reason = await is_user_suspended(db, user_id, u_doc)
            if suspended:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Account suspended: {reason or 'Contact administrator.'}",
                )
        sid = payload.get("sid")
        if sid:
            s_doc = await db.user_sessions.find_one({"id": sid, "user_id": user_id}, {"_id": 0})
            if s_doc and s_doc.get("revoked"):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="This session was signed out.",
                )
    except HTTPException:
        raise
    except Exception:
        # Never lock out users if DB table lookup transiently fails
        pass


async def current_user(credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)) -> Dict[str, Any]:
    if not credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    payload = decode_token(credentials.credentials)
    await _check_session_and_version(payload)
    return {
        "id": payload["sub"],
        "email": payload["email"],
        "sid": payload.get("sid"),
        "tv": int(payload.get("tv", 0)),
    }


async def optional_user(credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)) -> Optional[Dict[str, Any]]:
    if not credentials:
        return None
    try:
        payload = decode_token(credentials.credentials)
        await _check_session_and_version(payload)
        return {
            "id": payload["sub"],
            "email": payload["email"],
            "sid": payload.get("sid"),
            "tv": int(payload.get("tv", 0)),
        }
    except HTTPException:
        return None
