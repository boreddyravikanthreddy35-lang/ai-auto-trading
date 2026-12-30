"""Withdrawal Service — Secure State-Machine & Custody-Safe Fund Outflow.

CRITICAL INTEGRITY RULE:
- NEVER fabricates fake blockchain transaction hashes (`0xwd_...`) or marks unbroadcast
  crypto withdrawals as COMPLETED.
- Reserves funds strictly inside `wallet_balances` (`available -> locked`), validates
  network-specific destination address formats, enforces daily limits & idempotency,
  and parks requests at `PENDING_REVIEW` until verified custody/provider broadcast
  confirmation is received.
"""
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from services import crypto_vault, ledger_service, wallet_service, idempotency_service
from services.notifications import emit_notification

WITHDRAWAL_FEE_RATE = 0.001  # 0.10% fee
MIN_WITHDRAWAL_USDT = 10.0
MAX_DAILY_WITHDRAWAL_USDT = 50_000.0
RATE_LIMIT_MAX = 5
RATE_LIMIT_WINDOW_SECS = 900  # 15 minutes
_WD_RATE_BUCKETS: Dict[str, List[float]] = {}

_NETWORK_PATTERNS = {
    "ERC20": re.compile(r"^0x[a-fA-F0-9]{40}$"),
    "BEP20": re.compile(r"^0x[a-fA-F0-9]{40}$"),
    "POLYGON": re.compile(r"^0x[a-fA-F0-9]{40}$"),
    "TRC20": re.compile(r"^T[1-9A-HJ-NP-Za-km-z]{33}$"),
    "BTC": re.compile(r"^(bc1|[13])[a-zA-HJ-NP-Z0-9]{25,62}$"),
    "SOL": re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$"),
}

_ASSET_NETWORK_FEE = {
    ("USDT", "TRC20"): 1.0,
    ("USDT", "BEP20"): 0.8,
    ("USDT", "ERC20"): 5.0,
    ("USDT", "POLYGON"): 0.5,
    ("BTC", "BTC"): 0.0001,
    ("ETH", "ERC20"): 0.0015,
    ("SOL", "SOL"): 0.01,
}


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def validate_destination_address(network: str, address: str) -> Tuple[bool, str]:
    net = str(network or "").upper().strip()
    addr = str(address or "").strip()
    if net not in _NETWORK_PATTERNS:
        return False, f"Unsupported network '{net}'. Choose one of: {', '.join(sorted(_NETWORK_PATTERNS))}."
    if not _NETWORK_PATTERNS[net].match(addr):
        return False, f"Invalid {net} destination address format."
    return True, ""


async def request_withdrawal(
    db,
    user_id: str,
    asset: str,
    amount: float,
    destination_address: str,
    network: str = "TRC20",
    idempotency_key: str = "",
    totp_code: Optional[str] = None,
) -> Tuple[bool, Dict[str, Any]]:
    """Validate (rate limit, 2FA, allowlist, fraud checks), reserve funds, and enqueue at PENDING_REVIEW."""
    asset_u = str(asset or "USDT").upper().strip()
    net_u = str(network or "TRC20").upper().strip()
    amt = float(amount or 0.0)
    dest = destination_address.strip()

    # Rate limit guard per user (5 requests per 15 min)
    now_ts = time.time()
    hits = [t for t in _WD_RATE_BUCKETS.get(user_id, []) if now_ts - t < RATE_LIMIT_WINDOW_SECS]
    if len(hits) >= RATE_LIMIT_MAX:
        return False, {"error": "Withdrawal rate limit exceeded. Wait 15 minutes before retrying."}
    hits.append(now_ts)
    _WD_RATE_BUCKETS[user_id] = hits

    # TOTP 2FA verification if enabled on user account
    try:
        u_doc = await db.users.find_one({"id": user_id}, {"_id": 0})
        if u_doc and u_doc.get("two_factor_enabled"):
            secret = crypto_vault.decrypt_secret(u_doc.get("two_factor_secret_enc") or "")
            if not totp_code or not crypto_vault.verify_totp_code(secret, totp_code):
                return False, {"error": "Valid 6-digit 2FA authenticator code is required for withdrawals."}
    except Exception:
        pass

    # Crypto withdrawal allowlist check (enforced when user configured allowlisted addresses for this network)
    try:
        wl_rows = await db.withdrawal_allowlist.find({"user_id": user_id, "network": net_u}, {"_id": 0}).to_list(100)
        if wl_rows and not any(str(r.get("address") or "").strip().lower() == dest.lower() for r in wl_rows):
            return False, {"error": f"Destination address is not in your {net_u} withdrawal allowlist."}
    except Exception:
        pass

    if idempotency_key:
        can_proceed, cached = await idempotency_service.check_and_lock(
            db=db,
            key=idempotency_key,
            user_id=user_id,
            endpoint="/api/withdrawals/request",
            payload={"asset": asset_u, "amount": amt, "dest": dest, "network": net_u},
        )
        if not can_proceed and cached:
            return True, cached.get("data", {})

    withdrawal_id = str(uuid.uuid4())
    pct_fee = round(amt * WITHDRAWAL_FEE_RATE, 8)
    net_fee = float(_ASSET_NETWORK_FEE.get((asset_u, net_u), 0.0))
    fee = round(max(pct_fee, net_fee), 8)
    net_amount = round(amt - fee, 8)

    withdrawal: Dict[str, Any] = {
        "id": withdrawal_id,
        "user_id": user_id,
        "asset": asset_u,
        "amount": amt,
        "fee": fee,
        "network_fee": net_fee,
        "net_amount": max(0.0, net_amount),
        "network": net_u,
        "destination_address": destination_address.strip(),
        "status": "REQUESTED",
        "tx_hash": None,
        "custody_status": "AWAITING_CUSTODY_PROVIDER",
        "ledger_transaction_id": None,
        "created_at": _now(),
        "state_history": [{"state": "REQUESTED", "at": _now(), "note": "Withdrawal requested by authenticated user"}],
    }

    def _transit(state: str, note: str = ""):
        withdrawal["status"] = state
        withdrawal["state_history"].append({"state": state, "at": _now(), "note": note})

    await db.withdrawals.insert_one(dict(withdrawal))

    # Stage 1: Network-specific address validation
    _transit("SECURITY_CHECK", f"Validating {net_u} destination address format")
    addr_ok, addr_err = validate_destination_address(net_u, destination_address)
    if not addr_ok:
        _transit("REJECTED", addr_err)
        await db.withdrawals.update_one({"id": withdrawal_id}, {"$set": {"status": "REJECTED", "state_history": withdrawal["state_history"]}})
        if idempotency_key:
            await idempotency_service.release_lock_on_failure(db, idempotency_key, addr_err)
        return False, {"error": addr_err, "withdrawal": withdrawal}

    # Stage 2: Minimum / fee / daily limit check
    _transit("RISK_CHECK", "Checking minimum amount, fee coverage, daily velocity & available balance")
    if amt <= 0 or net_amount <= 0:
        err = f"Withdrawal amount must exceed network/service fee ({fee} {asset_u})."
        _transit("REJECTED", err)
        await db.withdrawals.update_one({"id": withdrawal_id}, {"$set": {"status": "REJECTED", "state_history": withdrawal["state_history"]}})
        if idempotency_key:
            await idempotency_service.release_lock_on_failure(db, idempotency_key, err)
        return False, {"error": err, "withdrawal": withdrawal}

    if asset_u == "USDT" and amt < MIN_WITHDRAWAL_USDT:
        err = f"Minimum USDT withdrawal is ${MIN_WITHDRAWAL_USDT:,.2f}."
        _transit("REJECTED", err)
        await db.withdrawals.update_one({"id": withdrawal_id}, {"$set": {"status": "REJECTED", "state_history": withdrawal["state_history"]}})
        if idempotency_key:
            await idempotency_service.release_lock_on_failure(db, idempotency_key, err)
        return False, {"error": err, "withdrawal": withdrawal}

    since = (datetime.now(tz=timezone.utc) - timedelta(hours=24)).isoformat()
    recent = await db.withdrawals.find({"user_id": user_id, "asset": asset_u}, {"_id": 0}).to_list(100)
    daily_sum = sum(
        float(r.get("amount") or 0.0)
        for r in recent
        if r.get("id") != withdrawal_id and r.get("status") not in ("REJECTED", "FAILED", "CANCELLED") and str(r.get("created_at") or "") >= since
    )
    if asset_u == "USDT" and (daily_sum + amt) > MAX_DAILY_WITHDRAWAL_USDT:
        err = f"Daily withdrawal limit (${MAX_DAILY_WITHDRAWAL_USDT:,.0f} USDT) exceeded."
        _transit("REJECTED", err)
        await db.withdrawals.update_one({"id": withdrawal_id}, {"$set": {"status": "REJECTED", "state_history": withdrawal["state_history"]}})
        if idempotency_key:
            await idempotency_service.release_lock_on_failure(db, idempotency_key, err)
        return False, {"error": err, "withdrawal": withdrawal}

    bal = await wallet_service.get_balance(db, user_id, asset_u)
    if bal["available"] < amt:
        err = f"Insufficient available {asset_u}. Available: {bal['available']:.6f} (reserved/locked capital cannot be withdrawn)."
        _transit("REJECTED", err)
        await db.withdrawals.update_one({"id": withdrawal_id}, {"$set": {"status": "REJECTED", "state_history": withdrawal["state_history"]}})
        if idempotency_key:
            await idempotency_service.release_lock_on_failure(db, idempotency_key, err)
        return False, {"error": err, "withdrawal": withdrawal}

    # Stage 2b: Fraud / anomaly detection flags (never auto-approves!)
    fraud_flags: List[str] = []
    if bal["available"] > 0 and amt >= 0.80 * bal["available"]:
        fraud_flags.append("LARGE_BALANCE_FRACTION")
    one_hr_ago = (datetime.now(tz=timezone.utc) - timedelta(hours=1)).isoformat()
    recent_1h = sum(1 for r in recent if str(r.get("created_at") or "") >= one_hr_ago)
    if recent_1h >= 3:
        fraud_flags.append("HIGH_VELOCITY_1H")
    flagged = len(fraud_flags) > 0

    # Stage 3: Reserve funds (available -> locked) — NO fake blockchain hash!
    reserved = await wallet_service.reserve_funds(db, user_id, asset_u, amt)
    if not reserved:
        err = "Failed to lock funds in wallet balance."
        _transit("FAILED", err)
        await db.withdrawals.update_one({"id": withdrawal_id}, {"$set": {"status": "FAILED", "state_history": withdrawal["state_history"]}})
        if idempotency_key:
            await idempotency_service.release_lock_on_failure(db, idempotency_key, err)
        return False, {"error": err, "withdrawal": withdrawal}

    _transit("FUNDS_RESERVED", f"Locked {amt} {asset_u} to prevent double-spend")
    _transit("PENDING_REVIEW", "Flagged for enhanced compliance review" if flagged else "Queued for compliance review & verified custody provider broadcast. No fake on-chain hash generated.")

    await db.withdrawals.update_one(
        {"id": withdrawal_id},
        {"$set": {
            "status": "PENDING_REVIEW",
            "flagged_for_review": flagged,
            "fraud_flags": fraud_flags,
            "state_history": withdrawal["state_history"],
        }},
    )

    try:
        await emit_notification(
            db,
            user_id=user_id,
            kind="system",
            event_type="WITHDRAWAL_FLAGGED" if flagged else "WITHDRAWAL_REQUESTED",
            category="FAILED" if flagged else "SYSTEM",
            title=f"[WITHDRAWAL {'FLAGGED' if flagged else 'PENDING'}] {amt} {asset_u} ({net_u})",
            body=(
                f"Flags: {', '.join(fraud_flags)}. " if flagged else ""
            ) + f"Funds reserved and queued for compliance/custody review. Est. fee: {fee} {asset_u}.",
            status="RISK ALERT" if flagged else "PENDING_REVIEW",
            payload={"withdrawal_id": withdrawal_id, "asset": asset_u, "network": net_u, "amount": amt, "fee": fee, "fraud_flags": fraud_flags},
        )
    except Exception:
        pass

    result_data = {
        "status": "PENDING_REVIEW",
        "withdrawal_id": withdrawal_id,
        "asset": asset_u,
        "network": net_u,
        "amount": amt,
        "fee": fee,
        "net_amount": net_amount,
        "destination_address": dest,
        "flagged_for_review": flagged,
        "fraud_flags": fraud_flags,
        "tx_hash": None,
        "custody_note": "Funds reserved safely. On-chain broadcast requires an approved custody provider / manual admin sign-off.",
        "state_history": withdrawal["state_history"],
    }
    if idempotency_key:
        await idempotency_service.save_response(db, idempotency_key, 200, result_data)
    return True, result_data


async def reject_withdrawal_with_release(db, withdrawal_id: str, actor_email: str, reason: str = "Rejected by admin") -> Tuple[bool, Dict[str, Any]]:
    """Reject a PENDING_REVIEW withdrawal and release locked funds back to available."""
    doc = await db.withdrawals.find_one({"id": withdrawal_id}, {"_id": 0})
    if not doc:
        return False, {"error": "Withdrawal not found"}
    if doc.get("status") not in ("PENDING_REVIEW", "REQUESTED", "APPROVED"):
        return False, {"error": f"Withdrawal already finalized ({doc.get('status')})"}

    await wallet_service.release_reservation(db, doc["user_id"], doc["asset"], float(doc["amount"]))
    hist = list(doc.get("state_history") or [])
    hist.append({"state": "REJECTED", "at": _now(), "note": f"{reason} (by {actor_email})"})
    await db.withdrawals.update_one(
        {"id": withdrawal_id},
        {"$set": {"status": "REJECTED", "state_history": hist, "updated_at": _now()}},
    )
    try:
        await emit_notification(
            db,
            user_id=doc["user_id"],
            kind="system",
            event_type="WITHDRAWAL_REJECTED",
            category="FAILED",
            title=f"[WITHDRAWAL REJECTED] {doc['amount']} {doc['asset']}",
            body=f"{reason}. Reserved funds released back to available balance.",
            status="REJECTED",
        )
    except Exception:
        pass
    return True, {"withdrawal_id": withdrawal_id, "status": "REJECTED", "released": doc["amount"], "asset": doc["asset"]}


async def get_withdrawal_details(db, withdrawal_id: str) -> Optional[Dict[str, Any]]:
    try:
        return await db.withdrawals.find_one({"id": withdrawal_id}, {"_id": 0})
    except Exception:
        return None
