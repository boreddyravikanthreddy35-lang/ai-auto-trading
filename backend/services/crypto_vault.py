"""Backend cryptographic vault for API keys, TOTP 2FA, and backup codes."""
import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from typing import List, Tuple
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

_ENC_PREFIX = "enc:v1:"
_FERNET_INSTANCE: Fernet | None = None


def _get_fernet() -> Fernet:
    global _FERNET_INSTANCE
    if _FERNET_INSTANCE is not None:
        return _FERNET_INSTANCE

    env_key = (
        os.environ.get("ENCRYPTION_KEY", "").strip()
        or os.environ.get("SETTINGS_ENCRYPTION_KEY", "").strip()
    )
    if env_key:
        try:
            _FERNET_INSTANCE = Fernet(env_key.encode("utf-8"))
            return _FERNET_INSTANCE
        except Exception:
            pass

    # Derive a stable Fernet key from JWT_SECRET (or local fallback env seed)
    seed = os.environ.get("JWT_SECRET", "crypto-ai-signal-forge-super-secret-key-change-me")
    digest = hashlib.sha256(f"{seed}:signalforge-settings-vault-v1".encode("utf-8")).digest()
    derived = base64.urlsafe_b64encode(digest)
    _FERNET_INSTANCE = Fernet(derived)
    return _FERNET_INSTANCE


def encrypt_secret(plain: str) -> str:
    """Encrypt a credential string with Fernet AEAD. Empty stays empty."""
    if not plain:
        return ""
    if plain.startswith(_ENC_PREFIX):
        return plain
    token = _get_fernet().encrypt(plain.encode("utf-8")).decode("utf-8")
    return f"{_ENC_PREFIX}{token}"


def decrypt_secret(value: str) -> str:
    """Decrypt a stored credential string; handles legacy plaintext gracefully."""
    if not value:
        return ""
    if not value.startswith(_ENC_PREFIX):
        return value
    raw = value[len(_ENC_PREFIX):]
    try:
        return _get_fernet().decrypt(raw.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def is_encrypted(value: str) -> bool:
    return bool(value and value.startswith(_ENC_PREFIX))


def mask_api_key(api_key: str) -> str | None:
    plain = decrypt_secret(api_key or "")
    if not plain:
        return None
    if len(plain) < 8:
        return "•" * len(plain)
    return f"{plain[:4]}{'•' * 12}{plain[-4:]}"


# ── RFC 6238 TOTP (Two-Factor Authentication) ─────────────────────────────────

def generate_totp_secret(length: int = 20) -> str:
    """Generate a Base32-encoded TOTP secret compatible with Google/Authy."""
    return base64.b32encode(secrets.token_bytes(length)).decode("ascii").rstrip("=")


def build_totp_uri(secret: str, email: str, issuer: str = "SignalForge") -> str:
    label = quote(f"{issuer}:{email}")
    return (
        f"otpauth://totp/{label}?secret={secret}"
        f"&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"
    )


def _totp_code_for_counter(secret: str, counter: int, digits: int = 6) -> str:
    padded = secret.upper() + "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10 ** digits)).zfill(digits)


def verify_totp_code(secret: str, code: str, window: int = 1) -> bool:
    """Verify a 6-digit TOTP code with ±window 30-second clock skew tolerance."""
    if not secret or not code:
        return False
    clean = "".join(ch for ch in str(code) if ch.isdigit())
    if len(clean) != 6:
        return False
    now_step = int(time.time()) // 30
    for delta in range(-window, window + 1):
        try:
            expected = _totp_code_for_counter(secret, now_step + delta)
            if hmac.compare_digest(expected, clean):
                return True
        except Exception:
            return False
    return False


def hash_backup_code(code: str) -> str:
    norm = "".join(ch for ch in code.upper() if ch.isalnum())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def generate_backup_codes(count: int = 8) -> Tuple[List[str], List[str]]:
    """Return (plaintext_codes_to_show_once, sha256_hashed_codes_to_store)."""
    plain: List[str] = []
    hashed: List[str] = []
    for _ in range(count):
        raw = secrets.token_hex(4).upper()
        formatted = f"{raw[:4]}-{raw[4:]}"
        plain.append(formatted)
        hashed.append(hash_backup_code(formatted))
    return plain, hashed
