"""
Real Payment Gateway Service — Razorpay, Cashfree, and Stripe Integration.

Handles:
  - Razorpay Orders API, HMAC-SHA256 signature + REST payment verification, and Webhook verification
  - Cashfree PG (2023-08-01) Orders API, Payment verification, and Webhook verification
  - Stripe Checkout Sessions API, Session verification, and Stripe-Signature Webhook verification
  - Idempotent settlement for Wallet INR/USD deposits (double-entry ledger) and Subscriptions
  - UPI / Bank payout requests (RazorpayX when configured, otherwise queued PENDING_SETTLEMENT)
"""
import base64
import hashlib
import hmac
import logging
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx

from services import ledger_service, wallet_service

logger = logging.getLogger(__name__)

# Conversion rate (1 USDT = ₹88 INR) for INR <-> USDT wallet interoperability
INR_PER_USDT = float(os.environ.get("INR_PER_USDT", "88.0") or "88.0")

_PLACEHOLDER_VALUES = {
    "",
    "rzp_test_1DP5mmOlF5G5ag",
    "s8vX2aZ8yD9L6k3M4n1P0q7R",
    "rzp_webhook_secret_12345",
    "sk_test_emergent",
    "your_razorpay_key_id",
    "your_razorpay_key_secret",
    "your_stripe_secret_key",
    "your_cashfree_app_id",
    "your_cashfree_secret_key",
}


class PaymentConfigError(RuntimeError):
    """Raised when a payment gateway is missing valid API credentials."""


class PaymentGatewayError(RuntimeError):
    """Raised when an upstream payment gateway rejects or fails a request."""


class PaymentVerificationError(ValueError):
    """Raised when cryptographic signature or gateway payment status fails verification."""


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _is_valid_secret(val: Optional[str]) -> bool:
    v = (val or "").strip()
    return bool(v) and v not in _PLACEHOLDER_VALUES


def _rzp_creds() -> Tuple[str, str, str]:
    return (
        os.environ.get("RAZORPAY_KEY_ID", "").strip(),
        os.environ.get("RAZORPAY_KEY_SECRET", "").strip(),
        os.environ.get("RAZORPAY_WEBHOOK_SECRET", "").strip(),
    )


def _cf_creds() -> Tuple[str, str, str, str]:
    env = (os.environ.get("CASHFREE_ENV", "TEST") or "TEST").strip().upper()
    base = "https://api.cashfree.com/pg" if env in ("PROD", "PRODUCTION") else "https://sandbox.cashfree.com/pg"
    app_id = os.environ.get("CASHFREE_APP_ID", "").strip()
    secret = os.environ.get("CASHFREE_SECRET_KEY", "").strip()
    webhook_secret = os.environ.get("CASHFREE_WEBHOOK_SECRET", "").strip() or secret
    return app_id, secret, webhook_secret, base


def _stripe_creds() -> Tuple[str, str]:
    return (
        os.environ.get("STRIPE_SECRET_KEY", "").strip(),
        os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip(),
    )


def get_gateway_status() -> Dict[str, Any]:
    rzp_id, rzp_secret, rzp_wh = _rzp_creds()
    cf_id, cf_secret, _, _ = _cf_creds()
    cf_env = (os.environ.get("CASHFREE_ENV", "TEST") or "TEST").strip().upper()
    st_key, st_wh = _stripe_creds()
    rzpx_acct = os.environ.get("RAZORPAYX_ACCOUNT_NUMBER", "").strip()

    rzp_ok = _is_valid_secret(rzp_id) and _is_valid_secret(rzp_secret)
    cf_ok = _is_valid_secret(cf_id) and _is_valid_secret(cf_secret)
    st_ok = _is_valid_secret(st_key)

    return {
        "inr_per_usdt": INR_PER_USDT,
        "gateways": {
            "razorpay": {
                "configured": rzp_ok,
                "mode": "live" if rzp_id.startswith("rzp_live_") else ("test" if rzp_ok else "unconfigured"),
                "key_id": rzp_id if rzp_ok else None,
                "webhook_configured": _is_valid_secret(rzp_wh),
                "payouts_configured": rzp_ok and _is_valid_secret(rzpx_acct),
                "currency": "INR",
                "methods": ["UPI", "GPay", "PhonePe", "Paytm", "Cards", "NetBanking"],
                "required_env": ["RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"],
            },
            "cashfree": {
                "configured": cf_ok,
                "mode": "production" if cf_env in ("PROD", "PRODUCTION") else ("sandbox" if cf_ok else "unconfigured"),
                "env": "production" if cf_env in ("PROD", "PRODUCTION") else "sandbox",
                "currency": "INR",
                "methods": ["UPI", "Cards", "NetBanking", "Wallets"],
                "required_env": ["CASHFREE_APP_ID", "CASHFREE_SECRET_KEY", "CASHFREE_ENV"],
            },
            "stripe": {
                "configured": st_ok,
                "mode": "live" if st_key.startswith("sk_live_") else ("test" if st_ok else "unconfigured"),
                "webhook_configured": _is_valid_secret(st_wh),
                "currency": "USD",
                "methods": ["Cards", "Apple Pay", "Google Pay"],
                "required_env": ["STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET"],
            },
        },
    }


def get_razorpay_auth_header() -> Dict[str, str]:
    key_id, key_secret, _ = _rzp_creds()
    creds = f"{key_id}:{key_secret}"
    b64 = base64.b64encode(creds.encode("utf-8")).decode("utf-8")
    return {
        "Authorization": f"Basic {b64}",
        "Content-Type": "application/json",
    }


def _require_razorpay() -> Tuple[str, str, str]:
    key_id, key_secret, wh = _rzp_creds()
    if not (_is_valid_secret(key_id) and _is_valid_secret(rzp_secret := key_secret)):
        raise PaymentConfigError(
            "Razorpay is not configured with live/test credentials. "
            "Set valid RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in backend/.env."
        )
    return key_id, rzp_secret, wh


def _require_cashfree() -> Tuple[str, str, str, str]:
    app_id, secret, wh, base = _cf_creds()
    if not (_is_valid_secret(app_id) and _is_valid_secret(secret)):
        raise PaymentConfigError(
            "Cashfree is not configured. Set CASHFREE_APP_ID and CASHFREE_SECRET_KEY in backend/.env."
        )
    return app_id, secret, wh, base


def _require_stripe() -> Tuple[str, str]:
    secret, wh = _stripe_creds()
    if not _is_valid_secret(secret):
        raise PaymentConfigError(
            "Stripe is not configured. Set STRIPE_SECRET_KEY in backend/.env."
        )
    return secret, wh


async def _record_initiated_tx(
    db,
    *,
    session_id: str,
    user_id: str,
    gateway: str,
    purpose: str,
    amount: float,
    currency: str,
    plan_id: str = "wallet_deposit",
    extra_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Persist transaction using Supabase-compatible payment_transactions schema."""
    now = _now()
    doc = {
        "id": str(uuid.uuid4()),
        "session_id": session_id,
        "user_id": user_id,
        "plan_id": plan_id if purpose == "subscription" else "wallet_deposit",
        "amount": float(amount),
        "currency": currency.lower(),
        "status": "initiated",
        "payment_status": "pending",
        "metadata": {
            "gateway": gateway.upper(),
            "purpose": purpose,
            "plan_id": plan_id,
            "user_id": user_id,
            "settled": False,
            **(extra_meta or {}),
        },
        "created_at": now,
        "updated_at": now,
        "applied_to_subscription": False,
    }
    await db.payment_transactions.insert_one(doc)
    return doc


async def settle_verified_payment(
    db,
    *,
    session_id: str,
    gateway: str,
    payment_id: str,
    verified_amount: Optional[float] = None,
    verified_currency: Optional[str] = None,
    webhook_event: Optional[str] = None,
    fallback_user_id: Optional[str] = None,
    fallback_purpose: str = "wallet_deposit",
    fallback_plan_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Idempotently settle a verified payment:
      - Updates payment_transactions row
      - Credits wallet via ledger_service.post_deposit (for wallet_deposit)
        OR upgrades db.subscriptions (for subscription)
    """
    tx = await db.payment_transactions.find_one({"session_id": session_id}, {"_id": 0})
    meta = (tx or {}).get("metadata") or {}

    user_id = (tx or {}).get("user_id") or meta.get("user_id") or fallback_user_id
    if not user_id:
        raise PaymentVerificationError(f"Unknown user for payment session {session_id}")

    purpose = meta.get("purpose") or (
        "subscription" if (tx or {}).get("plan_id") not in (None, "", "wallet_deposit") else fallback_purpose
    )
    plan_id = meta.get("plan_id") or (tx or {}).get("plan_id") or fallback_plan_id or "wallet_deposit"

    amount = float(verified_amount if verified_amount is not None else (tx or {}).get("amount") or 0)
    currency = ((verified_currency or (tx or {}).get("currency") or "inr")).upper()
    now = _now()

    already_settled = bool(
        tx
        and tx.get("payment_status") == "paid"
        and (tx.get("applied_to_subscription") or meta.get("settled"))
    )

    if already_settled:
        result: Dict[str, Any] = {
            "status": "success",
            "already_processed": True,
            "gateway": gateway.upper(),
            "order_id": session_id,
            "session_id": session_id,
            "payment_id": meta.get("payment_id") or payment_id,
            "purpose": purpose,
            "plan_id": plan_id,
            "amount": amount,
            "currency": currency,
        }
        if purpose == "wallet_deposit":
            result["usdt_credited"] = meta.get("usdt_credited", 0)
            result["wallet_balance"] = await wallet_service.get_balance(db, user_id, "USDT")
        return result

    updated_meta = {
        **meta,
        "gateway": gateway.upper(),
        "purpose": purpose,
        "plan_id": plan_id,
        "payment_id": payment_id,
        "settled": True,
    }

    if purpose == "subscription":
        expires = datetime.now(tz=timezone.utc) + timedelta(days=30)
        await db.subscriptions.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "user_id": user_id,
                    "plan_id": plan_id,
                    "activated_at": now,
                    "expires_at": expires.isoformat(),
                    "latest_session_id": session_id,
                    "updated_at": now,
                }
            },
            upsert=True,
        )
        await db.notifications.insert_one(
            {
                "id": str(uuid.uuid4()),
                "user_id": user_id,
                "kind": "billing",
                "title": f"Welcome to {plan_id.title()}!",
                "body": f"Your {plan_id.title()} plan is active via {gateway.title()}. Renews {expires.strftime('%b %d, %Y')}.",
                "payload": {"plan_id": plan_id, "session_id": session_id, "gateway": gateway.upper()},
                "read": False,
                "created_at": now,
            }
        )
        tx_update = {
            "status": "completed",
            "payment_status": "paid",
            "amount_total": amount,
            "applied_to_subscription": True,
            "applied_at": now,
            "updated_at": now,
            "metadata": updated_meta,
        }
        if webhook_event:
            tx_update["webhook_event"] = webhook_event
        if tx:
            await db.payment_transactions.update_one({"session_id": session_id}, {"$set": tx_update})

        return {
            "status": "success",
            "already_processed": False,
            "gateway": gateway.upper(),
            "order_id": session_id,
            "session_id": session_id,
            "payment_id": payment_id,
            "purpose": "subscription",
            "plan_id": plan_id,
            "expires_at": expires.isoformat(),
            "amount": amount,
            "currency": currency,
        }

    # Wallet deposit settlement
    if currency == "INR":
        usdt_amount = round(amount / INR_PER_USDT, 4)
        amount_inr = amount
    else:
        usdt_amount = round(amount, 4)
        amount_inr = round(amount * INR_PER_USDT, 2)

    deposit_ref = f"{gateway.lower()}_{payment_id}"
    existing_ledger = await db.ledger_transactions.find_one({"reference_id": deposit_ref}, {"_id": 0})
    if existing_ledger:
        ltx = existing_ledger
    else:
        ltx = await ledger_service.post_deposit(
            db=db,
            user_id=user_id,
            asset="USDT",
            amount=usdt_amount,
            deposit_id=deposit_ref,
            metadata={
                "gateway": gateway.upper(),
                "payment_id": payment_id,
                "order_id": session_id,
                "amount": usdt_amount,
                "amount_inr": amount_inr,
                "inr_rate": INR_PER_USDT,
                "currency": currency,
                "simulated": False,
            },
        )
        await db.deposits.insert_one(
            {
                "id": str(uuid.uuid4()),
                "user_id": user_id,
                "asset": "USDT",
                "amount": usdt_amount,
                "fee": 0.0,
                "net_amount": usdt_amount,
                "status": "CREDITED",
                "simulated": False,
                "tx_hash": f"{gateway[:3].upper()}_{payment_id}",
                "ledger_transaction_id": ltx["id"],
                "notes": f"{gateway.title()} {currency} {amount:,.2f} deposit",
                "created_at": now,
                "confirmed_at": now,
            }
        )
        await db.notifications.insert_one(
            {
                "id": str(uuid.uuid4()),
                "user_id": user_id,
                "kind": "deposit",
                "title": f"{currency} {amount:,.2f} Deposit Credited",
                "body": f"Credited ${usdt_amount:,.2f} USDT to your trading wallet via {gateway.title()} ({payment_id}).",
                "payload": {"payment_id": payment_id, "amount": amount, "currency": currency, "usdt": usdt_amount},
                "read": False,
                "created_at": now,
            }
        )

    updated_meta["usdt_credited"] = usdt_amount
    updated_meta["ledger_transaction_id"] = ltx["id"]

    tx_update = {
        "status": "completed",
        "payment_status": "paid",
        "amount_total": amount,
        "applied_to_subscription": True,
        "applied_at": now,
        "updated_at": now,
        "metadata": updated_meta,
    }
    if webhook_event:
        tx_update["webhook_event"] = webhook_event
    if tx:
        await db.payment_transactions.update_one({"session_id": session_id}, {"$set": tx_update})

    new_balance = await wallet_service.get_balance(db, user_id, "USDT")
    return {
        "status": "success",
        "already_processed": bool(existing_ledger),
        "gateway": gateway.upper(),
        "order_id": session_id,
        "session_id": session_id,
        "payment_id": payment_id,
        "purpose": "wallet_deposit",
        "amount": amount,
        "amount_inr": amount_inr,
        "currency": currency,
        "usdt_credited": usdt_amount,
        "ledger_tx_id": ltx["id"],
        "wallet_balance": new_balance,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# 1. RAZORPAY (INR)
# ═══════════════════════════════════════════════════════════════════════════════

async def create_razorpay_order(
    db,
    user_id: str,
    amount_inr: float,
    receipt_prefix: str = "rcpt",
    purpose: str = "wallet_deposit",
    plan_id: str = "wallet_deposit",
    notes: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    key_id, _, _ = _require_razorpay()
    if amount_inr < 1:
        raise ValueError("Minimum Razorpay amount is ₹1.00")

    amount_paise = int(round(amount_inr * 100))
    receipt = f"{receipt_prefix}_{uuid.uuid4().hex[:12]}"
    notes_payload = {
        **(notes or {}),
        "user_id": user_id,
        "purpose": purpose,
        "plan_id": plan_id,
        "platform": "SignalForge",
    }
    order_payload = {
        "amount": amount_paise,
        "currency": "INR",
        "receipt": receipt,
        "notes": notes_payload,
        "payment_capture": 1,
    }

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                "https://api.razorpay.com/v1/orders",
                json=order_payload,
                headers=get_razorpay_auth_header(),
            )
    except httpx.HTTPError as e:
        raise PaymentGatewayError(f"Unable to reach Razorpay API: {e}")

    if resp.status_code not in (200, 201):
        detail = ""
        try:
            detail = resp.json().get("error", {}).get("description") or resp.text
        except Exception:
            detail = resp.text
        if resp.status_code == 401:
            raise PaymentConfigError(f"Razorpay authentication failed — check RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET ({detail})")
        raise PaymentGatewayError(f"Razorpay order creation failed ({resp.status_code}): {detail}")

    order_data = resp.json()
    order_id = order_data["id"]

    await _record_initiated_tx(
        db,
        session_id=order_id,
        user_id=user_id,
        gateway="RAZORPAY",
        purpose=purpose,
        amount=amount_inr,
        currency="INR",
        plan_id=plan_id,
        extra_meta={"receipt": receipt, "amount_paise": amount_paise},
    )

    return {
        "gateway": "razorpay",
        "session_id": order_id,
        "order_id": order_id,
        "amount": amount_paise,
        "amount_inr": amount_inr,
        "currency": "INR",
        "key_id": key_id,
        "receipt": receipt,
        "purpose": purpose,
        "plan_id": plan_id,
    }


def verify_razorpay_signature(
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
) -> bool:
    """Strict HMAC-SHA256(order_id + '|' + payment_id, key_secret) verification."""
    _, key_secret, _ = _rzp_creds()
    if not _is_valid_secret(key_secret):
        return False
    if not razorpay_order_id or not razorpay_payment_id or not razorpay_signature:
        return False

    msg = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    expected = hmac.new(key_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, razorpay_signature.strip())


def verify_razorpay_webhook_signature(raw_body: bytes, signature: str) -> bool:
    """Verify Razorpay webhook X-Razorpay-Signature header against RAZORPAY_WEBHOOK_SECRET."""
    _, _, wh_secret = _rzp_creds()
    if not _is_valid_secret(wh_secret) or not signature:
        return False
    expected = hmac.new(wh_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


async def fetch_razorpay_payment(payment_id: str) -> Dict[str, Any]:
    _require_razorpay()
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(
                f"https://api.razorpay.com/v1/payments/{payment_id}",
                headers=get_razorpay_auth_header(),
            )
    except httpx.HTTPError as e:
        raise PaymentGatewayError(f"Unable to reach Razorpay API: {e}")

    if resp.status_code != 200:
        raise PaymentGatewayError(f"Razorpay payment lookup failed ({resp.status_code})")
    return resp.json()


async def process_successful_payment(
    db,
    user_id: str,
    order_id: str,
    payment_id: str,
    signature: str,
    amount_inr: Optional[float] = None,
) -> Dict[str, Any]:
    if not verify_razorpay_signature(order_id, payment_id, signature):
        raise PaymentVerificationError("Invalid Razorpay cryptographic signature. Payment verification failed.")

    # Confirm payment state directly with Razorpay REST API
    payment_obj = await fetch_razorpay_payment(payment_id)
    if payment_obj.get("order_id") and payment_obj["order_id"] != order_id:
        raise PaymentVerificationError("Razorpay payment order_id mismatch.")
    if payment_obj.get("status") not in ("captured", "authorized"):
        raise PaymentVerificationError(f"Razorpay payment not captured (status={payment_obj.get('status')}).")

    verified_inr = float(payment_obj.get("amount", 0)) / 100.0 if payment_obj.get("amount") else amount_inr
    return await settle_verified_payment(
        db,
        session_id=order_id,
        gateway="RAZORPAY",
        payment_id=payment_id,
        verified_amount=verified_inr,
        verified_currency="INR",
        fallback_user_id=user_id,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# 2. CASHFREE (INR — PG API v2023-08-01)
# ═══════════════════════════════════════════════════════════════════════════════

def _cf_headers(app_id: str, secret: str) -> Dict[str, str]:
    return {
        "x-client-id": app_id,
        "x-client-secret": secret,
        "x-api-version": "2023-08-01",
        "Content-Type": "application/json",
    }


async def create_cashfree_order(
    db,
    *,
    user_id: str,
    customer_email: str,
    customer_name: str,
    customer_phone: str,
    amount_inr: float,
    return_url: str,
    purpose: str = "wallet_deposit",
    plan_id: str = "wallet_deposit",
) -> Dict[str, Any]:
    app_id, secret, _, base = _require_cashfree()
    if amount_inr < 1:
        raise ValueError("Minimum Cashfree amount is ₹1.00")

    order_id = f"cf_{uuid.uuid4().hex[:18]}"
    cf_env = (os.environ.get("CASHFREE_ENV", "TEST") or "TEST").strip().upper()
    clean_phone = re.sub(r"\D", "", customer_phone or "")[-10:] or "9999999999"

    payload = {
        "order_id": order_id,
        "order_amount": round(float(amount_inr), 2),
        "order_currency": "INR",
        "customer_details": {
            "customer_id": re.sub(r"[^a-zA-Z0-9_-]", "_", user_id)[:45],
            "customer_email": customer_email or "trader@signalforge.app",
            "customer_phone": clean_phone,
            "customer_name": (customer_name or "Trader")[:50],
        },
        "order_meta": {
            "return_url": return_url,
        },
        "order_tags": {
            "user_id": user_id[:45],
            "purpose": purpose,
            "plan_id": plan_id,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                f"{base}/orders",
                json=payload,
                headers=_cf_headers(app_id, secret),
            )
    except httpx.HTTPError as e:
        raise PaymentGatewayError(f"Unable to reach Cashfree API: {e}")

    if resp.status_code not in (200, 201):
        detail = resp.text
        try:
            detail = resp.json().get("message") or detail
        except Exception:
            pass
        if resp.status_code in (401, 403):
            raise PaymentConfigError(f"Cashfree authentication failed — check CASHFREE_APP_ID / CASHFREE_SECRET_KEY ({detail})")
        raise PaymentGatewayError(f"Cashfree order creation failed ({resp.status_code}): {detail}")

    data = resp.json()
    payment_session_id = data.get("payment_session_id")
    if not payment_session_id:
        raise PaymentGatewayError("Cashfree did not return payment_session_id")

    await _record_initiated_tx(
        db,
        session_id=order_id,
        user_id=user_id,
        gateway="CASHFREE",
        purpose=purpose,
        amount=amount_inr,
        currency="INR",
        plan_id=plan_id,
        extra_meta={"payment_session_id": payment_session_id},
    )

    return {
        "gateway": "cashfree",
        "session_id": order_id,
        "order_id": order_id,
        "payment_session_id": payment_session_id,
        "amount_inr": amount_inr,
        "currency": "INR",
        "cashfree_env": "production" if cf_env in ("PROD", "PRODUCTION") else "sandbox",
        "purpose": purpose,
        "plan_id": plan_id,
    }


def verify_cashfree_webhook_signature(raw_body: bytes, timestamp: str, signature: str) -> bool:
    """Verify Cashfree webhook x-webhook-signature = base64(HMAC-SHA256(timestamp + raw_body, secret))."""
    _, _, wh_secret, _ = _cf_creds()
    if not _is_valid_secret(wh_secret) or not timestamp or not signature:
        return False
    signed_payload = timestamp.encode("utf-8") + raw_body
    digest = hmac.new(wh_secret.encode("utf-8"), signed_payload, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode("utf-8")
    return hmac.compare_digest(expected, signature.strip())


async def verify_and_settle_cashfree_order(
    db,
    order_id: str,
    fallback_user_id: Optional[str] = None,
) -> Dict[str, Any]:
    app_id, secret, _, base = _require_cashfree()
    headers = _cf_headers(app_id, secret)

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            order_resp = await client.get(f"{base}/orders/{order_id}", headers=headers)
            pay_resp = await client.get(f"{base}/orders/{order_id}/payments", headers=headers)
    except httpx.HTTPError as e:
        raise PaymentGatewayError(f"Unable to reach Cashfree API: {e}")

    if order_resp.status_code != 200:
        raise PaymentGatewayError(f"Cashfree order lookup failed ({order_resp.status_code})")

    order_data = order_resp.json()
    order_status = (order_data.get("order_status") or "").upper()
    payments_list = pay_resp.json() if pay_resp.status_code == 200 and isinstance(pay_resp.json(), list) else []
    success_pay = next((p for p in payments_list if (p.get("payment_status") or "").upper() == "SUCCESS"), None)

    if order_status != "PAID" and not success_pay:
        return {
            "status": "pending" if order_status == "ACTIVE" else order_status.lower(),
            "payment_status": "pending" if order_status == "ACTIVE" else order_status.lower(),
            "order_id": order_id,
            "session_id": order_id,
            "gateway": "CASHFREE",
        }

    cf_payment_id = str((success_pay or {}).get("cf_payment_id") or order_data.get("cf_order_id") or order_id)
    verified_amt = float(order_data.get("order_amount") or 0)
    tags = order_data.get("order_tags") or {}

    return await settle_verified_payment(
        db,
        session_id=order_id,
        gateway="CASHFREE",
        payment_id=cf_payment_id,
        verified_amount=verified_amt,
        verified_currency=order_data.get("order_currency", "INR"),
        fallback_user_id=fallback_user_id or tags.get("user_id"),
        fallback_purpose=tags.get("purpose", "wallet_deposit"),
        fallback_plan_id=tags.get("plan_id"),
    )


# ═══════════════════════════════════════════════════════════════════════════════
# 3. STRIPE CHECKOUT (USD)
# ═══════════════════════════════════════════════════════════════════════════════

async def create_stripe_checkout_session(
    db,
    *,
    user_id: str,
    user_email: str,
    amount_usd: float,
    product_name: str,
    success_url: str,
    cancel_url: str,
    purpose: str = "wallet_deposit",
    plan_id: str = "wallet_deposit",
) -> Dict[str, Any]:
    secret, _ = _require_stripe()
    if amount_usd < 0.5:
        raise ValueError("Minimum Stripe payment is $0.50 USD")

    unit_amount_cents = int(round(amount_usd * 100))
    form = {
        "mode": "payment",
        "success_url": success_url,
        "cancel_url": cancel_url,
        "line_items[0][price_data][currency]": "usd",
        "line_items[0][price_data][unit_amount]": str(unit_amount_cents),
        "line_items[0][price_data][product_data][name]": product_name,
        "line_items[0][quantity]": "1",
        "metadata[user_id]": user_id,
        "metadata[purpose]": purpose,
        "metadata[plan_id]": plan_id,
    }
    if user_email:
        form["customer_email"] = user_email

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                "https://api.stripe.com/v1/checkout/sessions",
                data=form,
                headers={"Authorization": f"Bearer {secret}"},
            )
    except httpx.HTTPError as e:
        raise PaymentGatewayError(f"Unable to reach Stripe API: {e}")

    if resp.status_code not in (200, 201):
        detail = resp.text
        try:
            detail = resp.json().get("error", {}).get("message") or detail
        except Exception:
            pass
        if resp.status_code == 401:
            raise PaymentConfigError(f"Stripe authentication failed — check STRIPE_SECRET_KEY ({detail})")
        raise PaymentGatewayError(f"Stripe Checkout creation failed ({resp.status_code}): {detail}")

    session = resp.json()
    session_id = session["id"]
    checkout_url = session.get("url")

    await _record_initiated_tx(
        db,
        session_id=session_id,
        user_id=user_id,
        gateway="STRIPE",
        purpose=purpose,
        amount=amount_usd,
        currency="USD",
        plan_id=plan_id,
        extra_meta={"unit_amount_cents": unit_amount_cents},
    )

    return {
        "gateway": "stripe",
        "session_id": session_id,
        "checkout_url": checkout_url,
        "amount": amount_usd,
        "currency": "USD",
        "purpose": purpose,
        "plan_id": plan_id,
    }


def verify_stripe_webhook_signature(raw_body: bytes, sig_header: str, tolerance_sec: int = 300) -> bool:
    """Verify Stripe-Signature header (t=...,v1=...) against STRIPE_WEBHOOK_SECRET."""
    _, wh_secret = _stripe_creds()
    if not _is_valid_secret(wh_secret) or not sig_header:
        return False

    parts: Dict[str, List[str]] = {}
    for item in sig_header.split(","):
        if "=" in item:
            k, v = item.split("=", 1)
            parts.setdefault(k.strip(), []).append(v.strip())

    timestamps = parts.get("t") or []
    sigs = parts.get("v1") or []
    if not timestamps or not sigs:
        return False

    try:
        ts = int(timestamps[0])
    except ValueError:
        return False

    if abs(int(time.time()) - ts) > tolerance_sec:
        return False

    signed_payload = f"{ts}.".encode("utf-8") + raw_body
    expected = hmac.new(wh_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, s) for s in sigs)


async def verify_and_settle_stripe_session(
    db,
    session_id: str,
    fallback_user_id: Optional[str] = None,
) -> Dict[str, Any]:
    secret, _ = _require_stripe()
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(
                f"https://api.stripe.com/v1/checkout/sessions/{session_id}",
                headers={"Authorization": f"Bearer {secret}"},
            )
    except httpx.HTTPError as e:
        raise PaymentGatewayError(f"Unable to reach Stripe API: {e}")

    if resp.status_code != 200:
        raise PaymentGatewayError(f"Stripe session lookup failed ({resp.status_code})")

    sess = resp.json()
    pay_status = sess.get("payment_status")
    sess_status = sess.get("status")

    if pay_status != "paid" and sess_status != "complete":
        return {
            "status": sess_status or "pending",
            "payment_status": pay_status or "pending",
            "session_id": session_id,
            "gateway": "STRIPE",
        }

    meta = sess.get("metadata") or {}
    amount_total = float(sess.get("amount_total") or 0) / 100.0
    payment_intent = sess.get("payment_intent") or session_id

    return await settle_verified_payment(
        db,
        session_id=session_id,
        gateway="STRIPE",
        payment_id=str(payment_intent),
        verified_amount=amount_total if amount_total > 0 else None,
        verified_currency=(sess.get("currency") or "usd").upper(),
        fallback_user_id=fallback_user_id or meta.get("user_id"),
        fallback_purpose=meta.get("purpose", "wallet_deposit"),
        fallback_plan_id=meta.get("plan_id"),
    )


# ═══════════════════════════════════════════════════════════════════════════════
# 4. INR PAYOUT / WITHDRAWAL (RazorpayX when configured, else queued settlement)
# ═══════════════════════════════════════════════════════════════════════════════

_UPI_RE = re.compile(r"^[a-zA-Z0-9.\-_]{2,}@[a-zA-Z0-9]{2,}$")
_IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")


def _validate_payout_destination(payout_mode: str, payout_address: str, account_holder_name: str) -> str:
    mode = (payout_mode or "").strip().upper()
    addr = (payout_address or "").strip()
    if mode == "UPI":
        if not _UPI_RE.match(addr):
            raise ValueError("Invalid UPI ID format (expected e.g. name@okhdfcbank)")
        return "UPI"
    if mode == "BANK":
        if not account_holder_name.strip():
            raise ValueError("Account holder name is required for bank payout")
        ifsc_match = re.search(r"([A-Z]{4}0[A-Z0-9]{6})", addr.upper())
        acc_digits = re.sub(r"\D", "", addr.split("(")[0])
        if len(acc_digits) < 9 or not ifsc_match:
            raise ValueError("Invalid Bank Account number or IFSC code (expected e.g. 123456789012 (HDFC0001234))")
        return "BANK"
    raise ValueError("payout_mode must be UPI or BANK")


async def _submit_razorpayx_payout(
    *,
    payout_id: str,
    amount_inr: float,
    payout_mode: str,
    payout_address: str,
    account_holder_name: str,
    user_id: str,
) -> Optional[Dict[str, Any]]:
    rzpx_acct = os.environ.get("RAZORPAYX_ACCOUNT_NUMBER", "").strip()
    key_id, key_secret, _ = _rzp_creds()
    if not (_is_valid_secret(rzpx_acct) and _is_valid_secret(key_id) and _is_valid_secret(key_secret)):
        return None

    headers = get_razorpay_auth_header()
    headers["X-Payout-Idempotency"] = payout_id
    amount_paise = int(round(amount_inr * 100))

    fund_account: Dict[str, Any] = {
        "contact": {
            "name": (account_holder_name or "SignalForge Trader")[:50],
            "type": "customer",
            "reference_id": user_id[:40],
        }
    }
    if payout_mode == "UPI":
        fund_account["account_type"] = "vpa"
        fund_account["vpa"] = {"address": payout_address.strip()}
        mode = "UPI"
    else:
        acc_num = re.sub(r"\D", "", payout_address.split("(")[0])
        ifsc = re.search(r"([A-Z]{4}0[A-Z0-9]{6})", payout_address.upper()).group(1)
        fund_account["account_type"] = "bank_account"
        fund_account["bank_account"] = {
            "name": account_holder_name.strip()[:50],
            "ifsc": ifsc,
            "account_number": acc_num,
        }
        mode = "IMPS"

    payload = {
        "account_number": rzpx_acct,
        "amount": amount_paise,
        "currency": "INR",
        "mode": mode,
        "purpose": "payout",
        "fund_account": fund_account,
        "queue_if_low_balance": True,
        "reference_id": payout_id,
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post("https://api.razorpay.com/v1/payouts", json=payload, headers=headers)
    if resp.status_code not in (200, 201):
        detail = resp.text
        try:
            detail = resp.json().get("error", {}).get("description") or detail
        except Exception:
            pass
        raise PaymentGatewayError(f"RazorpayX payout failed ({resp.status_code}): {detail}")
    return resp.json()


async def request_payout_withdrawal(
    db,
    user_id: str,
    amount_inr: float,
    payout_mode: str,
    payout_address: str,
    account_holder_name: str = "",
) -> Dict[str, Any]:
    """
    Process an INR withdrawal request:
      1. Validate UPI VPA / Bank + IFSC format
      2. Check USDT balance & debit via ledger_service
      3. Submit via RazorpayX if configured, else queue as PENDING_SETTLEMENT
    """
    if amount_inr < 100:
        raise ValueError("Minimum INR withdrawal is ₹100.00")

    mode = _validate_payout_destination(payout_mode, payout_address, account_holder_name)
    usdt_amount = round(amount_inr / INR_PER_USDT, 4)
    fee_usdt = round(usdt_amount * 0.001, 4)
    total_needed = usdt_amount + fee_usdt

    bal = await wallet_service.get_balance(db, user_id, "USDT")
    if bal["available"] < total_needed:
        raise ValueError(
            f"Insufficient balance. Need ${total_needed:.2f} USDT (incl. fee), available is ${bal['available']:.2f} USDT."
        )

    payout_id = f"payout_{uuid.uuid4().hex[:12]}"
    rzpx_resp = await _submit_razorpayx_payout(
        payout_id=payout_id,
        amount_inr=amount_inr,
        payout_mode=mode,
        payout_address=payout_address,
        account_holder_name=account_holder_name,
        user_id=user_id,
    )

    ltx = await ledger_service.post_withdrawal(
        db=db,
        user_id=user_id,
        asset="USDT",
        amount=usdt_amount,
        fee=fee_usdt,
        withdrawal_id=payout_id,
    )

    if rzpx_resp:
        gateway_status = (rzpx_resp.get("status") or "processing").upper()
        utr_ref = rzpx_resp.get("utr") or rzpx_resp.get("id") or payout_id
        wd_status = "COMPLETED" if gateway_status == "PROCESSED" else "PROCESSING"
    else:
        gateway_status = "PENDING_SETTLEMENT"
        utr_ref = f"REQ_{payout_id[-8:].upper()}"
        wd_status = "PENDING_SETTLEMENT"

    try:
        await db.withdrawals.insert_one(
            {
                "id": payout_id,
                "user_id": user_id,
                "asset": "USDT",
                "amount": usdt_amount,
                "fee": fee_usdt,
                "net_amount": round(usdt_amount - fee_usdt, 4),
                "status": wd_status,
                "tx_hash": utr_ref,
                "ledger_transaction_id": ltx["id"],
                "notes": f"INR ₹{amount_inr:,.2f} payout to {mode}: {payout_address}",
                "created_at": _now(),
                "completed_at": _now() if wd_status == "COMPLETED" else None,
            }
        )
    except Exception as e:
        logger.warning("Failed to insert withdrawal record: %s", e)

    new_bal = await wallet_service.get_balance(db, user_id, "USDT")
    return {
        "status": "success",
        "payout_id": payout_id,
        "payout_status": gateway_status,
        "amount_inr": amount_inr,
        "usdt_debited": usdt_amount,
        "fee_usdt": fee_usdt,
        "payout_mode": mode,
        "payout_address": payout_address,
        "utr_reference": utr_ref,
        "ledger_tx_id": ltx["id"],
        "new_balance": new_bal,
    }
