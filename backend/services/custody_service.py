"""Custody & On-Chain Deposit Service (Custody-Safe).

CRITICAL INTEGRITY RULE:
- NEVER generates deterministic SHA-256 / mock deposit addresses without a backing
  custody/MPC wallet or full-node keypair (sending real coins to hash-derived
  addresses would permanently burn funds).
- NEVER seeds fake institutional vault balances (e.g. fake BTC/USDT reserves).
- Tracks required network confirmations & custody provider readiness honestly.
"""
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Tuple

from services import ledger_service

REQUIRED_CONFIRMATIONS = {
    "BTC": 3,
    "ERC20": 12,
    "BEP20": 15,
    "POLYGON": 64,
    "TRC20": 20,
    "SOL": 32,
}

SUPPORTED_DEPOSIT_NETWORKS = {
    "BTC": ["BTC"],
    "USDT": ["TRC20", "ERC20", "BEP20", "POLYGON"],
    "ETH": ["ERC20"],
    "SOL": ["SOL"],
    "BNB": ["BEP20"],
}


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def get_custody_provider_status() -> Dict[str, Any]:
    """Check whether an external custody/MPC wallet provider is configured (no fake defaults)."""
    provider = os.environ.get("CUSTODY_PROVIDER", "").strip()
    api_key = os.environ.get("CUSTODY_API_KEY", "").strip()
    webhook_secret = os.environ.get("CUSTODY_WEBHOOK_SECRET", "").strip()
    configured = bool(provider and api_key and webhook_secret)
    return {
        "configured": configured,
        "provider": provider or None,
        "webhook_verified": bool(webhook_secret),
        "required_env": ["CUSTODY_PROVIDER", "CUSTODY_API_KEY", "CUSTODY_WEBHOOK_SECRET"],
        "required_confirmations": REQUIRED_CONFIRMATIONS,
        "supported_networks": SUPPORTED_DEPOSIT_NETWORKS,
    }


async def get_deposit_address_checked(db, user_id: str, asset: str, network: str) -> Tuple[bool, Dict[str, Any]]:
    """Return existing provider-issued address or refuse with 503 if no custody provider is connected."""
    asset_u = str(asset or "USDT").upper().strip()
    net_u = str(network or "TRC20").upper().strip()
    allowed = SUPPORTED_DEPOSIT_NETWORKS.get(asset_u, [])
    if net_u not in allowed:
        return False, {
            "status_code": 400,
            "error": f"Incompatible network '{net_u}' for {asset_u}. Supported networks: {', '.join(allowed) or 'none'}. Incompatible networks permanently lose funds.",
        }

    st = get_custody_provider_status()
    if not st["configured"]:
        return False, {
            "status_code": 503,
            "error": (
                f"On-chain {asset_u} ({net_u}) deposit addresses are disabled until an approved custody/MPC "
                "provider (CUSTODY_PROVIDER, CUSTODY_API_KEY, CUSTODY_WEBHOOK_SECRET) is configured. "
                "Hash-derived mock addresses are blocked to protect user funds."
            ),
        }

    existing = await db.deposit_addresses.find_one(
        {"user_id": user_id, "asset": asset_u, "network": net_u, "provider": st["provider"]},
        {"_id": 0},
    )
    if existing:
        return True, existing
    return False, {
        "status_code": 503,
        "error": f"Custody provider '{st['provider']}' deposit address provisioning adapter is not attached in this build.",
    }


async def process_blockchain_deposit(
    db,
    tx_hash: str,
    user_id: str,
    asset: str,
    network: str,
    amount: float,
    from_addr: str,
    to_addr: str,
    confirmations: int = 0,
) -> Dict[str, Any]:
    """Process an incoming verified custody webhook deposit ONLY after required confirmations."""
    asset_u = str(asset or "USDT").upper().strip()
    net_u = str(network or "TRC20").upper().strip()
    req_confs = REQUIRED_CONFIRMATIONS.get(net_u, 12)
    if confirmations < req_confs:
        return {
            "status": "pending_confirmations",
            "tx_hash": tx_hash,
            "confirmations": confirmations,
            "required_confirmations": req_confs,
        }

    existing = await db.blockchain_transactions.find_one({"tx_hash": tx_hash}, {"_id": 0})
    if existing and existing.get("status") == "CONFIRMED":
        return {"status": "already_processed", "tx": existing}

    tx_id = str(uuid.uuid4())
    tx_record = {
        "id": tx_id,
        "tx_hash": tx_hash,
        "user_id": user_id,
        "direction": "INCOMING",
        "asset": asset_u,
        "network": net_u,
        "amount": round(float(amount), 8),
        "fee": 0.0,
        "from_address": from_addr,
        "to_address": to_addr,
        "confirmations": confirmations,
        "required_confs": req_confs,
        "status": "CONFIRMED",
        "simulated": False,
        "created_at": _now(),
        "confirmed_at": _now(),
    }
    await db.blockchain_transactions.insert_one(dict(tx_record))
    ltx = await ledger_service.post_deposit(
        db=db,
        user_id=user_id,
        asset=asset_u,
        amount=float(amount),
        deposit_id=tx_id,
        metadata={"tx_hash": tx_hash, "network": net_u, "confirmations": confirmations, "simulated": False},
    )
    await db.blockchain_transactions.update_one({"tx_hash": tx_hash}, {"$set": {"ledger_tx_id": ltx["id"]}})
    return {"status": "confirmed_and_credited", "tx_hash": tx_hash, "amount": amount, "asset": asset_u, "ledger_tx_id": ltx["id"]}


async def get_custody_overview(db) -> Dict[str, Any]:
    """Compute real database liability totals honestly (never seeds fake 50k USDT / 15.5 BTC vaults)."""
    balances = await db.wallet_balances.find({}, {"_id": 0}).to_list(2000)
    totals: Dict[str, Dict[str, float]] = {}
    for b in balances:
        a = str(b.get("asset") or "").upper()
        if not a:
            continue
        cur = totals.setdefault(a, {"available": 0.0, "locked": 0.0, "total": 0.0})
        av = float(b.get("available") or 0.0)
        lk = float(b.get("locked") or 0.0)
        cur["available"] = round(cur["available"] + av, 8)
        cur["locked"] = round(cur["locked"] + lk, 8)
        cur["total"] = round(cur["total"] + av + lk, 8)
    return {
        "custody_provider": get_custody_provider_status(),
        "ledger_liabilities_by_asset": totals,
        "note": "Real internal ledger liabilities only. Fake hot/cold/exchange reserve seeding is disabled.",
    }
