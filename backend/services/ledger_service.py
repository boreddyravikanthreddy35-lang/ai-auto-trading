"""
Ledger Service - Double-Entry Financial Authority.

Every financial event (deposit, withdrawal, buy, sell, fee) is posted here.
Ledger entries are APPEND-ONLY - never updated or deleted.
Balance table is derived/cached state; ledger is source of truth.
"""
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


FEE_RATE = 0.001  # 0.1% trading fee


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


async def _get_or_create_wallet(db, user_id: str) -> Dict[str, Any]:
    """Get or create the user's SPOT wallet."""
    wallet = await db.wallets.find_one({"user_id": user_id, "wallet_type": "SPOT"})
    if not wallet:
        w = {"id": str(uuid.uuid4()), "user_id": user_id, "wallet_type": "SPOT",
             "status": "ACTIVE", "created_at": _now(), "updated_at": _now()}
        await db.wallets.insert_one(w)
        wallet = w
    return wallet


async def _get_or_create_account(db, wallet_id: str, user_id: str, asset: str) -> Dict[str, Any]:
    """Get or create asset account under the wallet."""
    acct = await db.accounts.find_one({"wallet_id": wallet_id, "asset": asset})
    if not acct:
        a = {"id": str(uuid.uuid4()), "wallet_id": wallet_id, "user_id": user_id,
             "asset": asset, "status": "ACTIVE", "created_at": _now()}
        await db.accounts.insert_one(a)
        acct = a
    return acct


async def _get_balance(db, wallet_id: str, asset: str) -> Dict[str, Any]:
    """Get current balance row for wallet+asset."""
    return await db.wallet_balances.find_one({"wallet_id": wallet_id, "asset": asset})


async def _ensure_balance_row(db, wallet_id: str, account_id: str, user_id: str, asset: str) -> Dict[str, Any]:
    """Ensure a wallet_balances row exists."""
    bal = await _get_balance(db, wallet_id, asset)
    if not bal:
        b = {"id": str(uuid.uuid4()), "wallet_id": wallet_id, "account_id": account_id,
             "user_id": user_id, "asset": asset, "available": 0.0, "locked": 0.0, "updated_at": _now()}
        await db.wallet_balances.insert_one(b)
        bal = b
    return bal


async def _apply_balance_change(db, wallet_id: str, asset: str, field: str, delta: float) -> float:
    """Apply delta to available or locked. Returns new value."""
    bal = await _get_balance(db, wallet_id, asset)
    current = float(bal.get(field, 0)) if bal else 0.0
    new_val = max(0.0, round(current + delta, 8))
    try:
        await db.wallet_balances.update_one(
            {"wallet_id": wallet_id, "asset": asset},
            {"$set": {field: new_val, "updated_at": _now()}}
        )
    except Exception as e:
        print(f"[ledger_service] Balance update failed for {asset}.{field}: {e}")
    return new_val


async def _post_entry(db, ledger_tx_id: str, wallet_id: str, account_id: str,
                      asset: str, direction: str, amount: float,
                      balance_after: float, purpose: str = "") -> Dict:
    """Append a single ledger entry (NEVER updates existing)."""
    entry = {
        "id": str(uuid.uuid4()),
        "ledger_transaction_id": ledger_tx_id,
        "wallet_id": wallet_id,
        "account_id": account_id,
        "asset": asset,
        "direction": direction,
        "amount": round(amount, 8),
        "balance_after": round(balance_after, 8),
        "entry_purpose": purpose,
        "created_at": _now(),
    }
    try:
        await db.ledger_entries.insert_one(entry)
    except Exception as e:
        print(f"[ledger_service] Entry post failed: {e}")
    return entry


# -- PUBLIC INTERFACE ----------------------------------------------------------

async def post_deposit(db, user_id: str, asset: str, amount: float,
                       deposit_id: str = "", metadata: dict = None) -> Dict:
    """
    Credit user wallet with deposited funds.
    Flow: ledger_transaction -> ledger_entry (CREDIT) -> wallet_balance available up
    """
    wallet = await _get_or_create_wallet(db, user_id)
    wid = wallet["id"]
    acct = await _get_or_create_account(db, wid, user_id, asset)
    await _ensure_balance_row(db, wid, acct["id"], user_id, asset)

    ltx = {"id": str(uuid.uuid4()), "user_id": user_id, "type": "DEPOSIT",
           "reference_type": "DEPOSIT", "reference_id": deposit_id,
           "status": "PENDING", "metadata": metadata or {}, "created_at": _now()}
    try:
        await db.ledger_transactions.insert_one(ltx)
    except Exception as e:
        print(f"[ledger_service] Ledger tx insert failed: {e}")

    new_avail = await _apply_balance_change(db, wid, asset, "available", amount)
    # Balanced double-entry legs: DEBIT gateway clearing, CREDIT user wallet
    await _post_entry(db, ltx["id"], "SYSTEM_CLEARING", "CLEARING_GATEWAY", asset, "DEBIT", amount, 0.0, "GATEWAY_CLEARING")
    await _post_entry(db, ltx["id"], wid, acct["id"], asset, "CREDIT", amount, new_avail, "DEPOSIT")

    try:
        await db.ledger_transactions.update_one(
            {"id": ltx["id"]}, {"$set": {"status": "POSTED", "balanced": True}})
    except Exception:
        pass

    await _audit(db, user_id, "DEPOSIT_CREDITED", "deposit", deposit_id,
                 {"asset": asset, "amount": amount})
    return ltx


async def post_withdrawal(db, user_id: str, asset: str, amount: float, fee: float,
                          withdrawal_id: str = "", from_locked: bool = False) -> Dict:
    """
    Debit user wallet for withdrawal.
    Flow: ledger_transaction -> ledger_entry (DEBIT) -> balance down
    If from_locked is True, funds were already locked (available was deducted during reservation).
    """
    wallet = await _get_or_create_wallet(db, user_id)
    wid = wallet["id"]
    acct = await _get_or_create_account(db, wid, user_id, asset)

    total_debit = round(amount + fee, 8)
    ltx = {"id": str(uuid.uuid4()), "user_id": user_id, "type": "WITHDRAWAL",
           "reference_type": "WITHDRAWAL", "reference_id": withdrawal_id,
           "status": "PENDING", "metadata": {"amount": amount, "fee": fee}, "created_at": _now()}
    try:
        await db.ledger_transactions.insert_one(ltx)
    except Exception:
        pass

    if from_locked:
        # Funds were already reserved (available was reduced, locked was increased)
        # Release the lock without modifying available again
        await _apply_balance_change(db, wid, asset, "locked", -total_debit)
        bal = await _get_balance(db, wid, asset)
        new_avail = float(bal.get("available", 0))
    else:
        new_avail = await _apply_balance_change(db, wid, asset, "available", -total_debit)

    # Balanced double-entry legs: DEBIT user, CREDIT payout clearing (+ CREDIT fee revenue if fee > 0)
    await _post_entry(db, ltx["id"], wid, acct["id"], asset, "DEBIT", total_debit, new_avail, "WITHDRAWAL")
    await _post_entry(db, ltx["id"], "SYSTEM_CLEARING", "CLEARING_PAYOUT", asset, "CREDIT", amount, 0.0, "PAYOUT_CLEARING")
    if fee > 0:
        await _post_entry(db, ltx["id"], "SYSTEM_REVENUE", "FEE_WITHDRAWAL", asset, "CREDIT", fee, 0.0, "WITHDRAWAL_FEE")

    try:
        await db.ledger_transactions.update_one({"id": ltx["id"]}, {"$set": {"status": "POSTED", "balanced": True}})
    except Exception:
        pass
    await _audit(db, user_id, "WITHDRAWAL_DEBITED", "withdrawal", withdrawal_id,
                 {"asset": asset, "amount": amount, "fee": fee})
    return ltx


async def post_buy_settlement(db, user_id: str, symbol: str,
                               quote_asset: str, quote_amount: float,
                               base_asset: str, base_quantity: float,
                               fee: float, order_id: str,
                               metadata: dict = None) -> Dict:
    """
    Settle a BUY trade through the ledger.
    Step 1: Release USDT lock, debit USDT
    Step 2: Credit BASE asset
    """
    wallet = await _get_or_create_wallet(db, user_id)
    wid = wallet["id"]
    quote_acct = await _get_or_create_account(db, wid, user_id, quote_asset)
    base_acct = await _get_or_create_account(db, wid, user_id, base_asset)
    await _ensure_balance_row(db, wid, base_acct["id"], user_id, base_asset)

    total_quote = round(quote_amount, 8)
    ltx_id = str(uuid.uuid4())
    ltx = {"id": ltx_id, "user_id": user_id, "type": "BUY",
           "reference_type": "ORDER", "reference_id": order_id,
           "status": "PENDING",
           "metadata": {**(metadata or {}), "symbol": symbol,
                         "quote_amount": quote_amount, "base_quantity": base_quantity, "fee": fee},
           "created_at": _now()}
    try:
        await db.ledger_transactions.insert_one(ltx)
    except Exception:
        pass

    # Release locked USDT
    await _apply_balance_change(db, wid, quote_asset, "locked", -total_quote)
    q_bal = await _get_balance(db, wid, quote_asset)
    q_avail = float(q_bal.get("available", 0)) if q_bal else 0.0
    await _post_entry(db, ltx_id, wid, quote_acct["id"], quote_asset, "DEBIT",
                       total_quote, q_avail, "QUOTE_ASSET")

    # Credit BASE
    new_base = await _apply_balance_change(db, wid, base_asset, "available", base_quantity)
    await _post_entry(db, ltx_id, wid, base_acct["id"], base_asset, "CREDIT",
                       base_quantity, new_base, "BASE_ASSET")

    try:
        await db.ledger_transactions.update_one({"id": ltx_id}, {"$set": {"status": "POSTED"}})
    except Exception:
        pass
    await _audit(db, user_id, "BUY_SETTLED", "order", order_id,
                 {"symbol": symbol, "quote": total_quote, "base": base_quantity})
    return ltx


async def post_sell_settlement(db, user_id: str, symbol: str,
                                base_asset: str, base_quantity: float,
                                quote_asset: str, quote_received: float,
                                fee: float, order_id: str,
                                realized_pnl: float = 0.0,
                                metadata: dict = None) -> Dict:
    """
    Settle a SELL trade through the ledger.
    Step 1: Debit BASE asset
    Step 2: Credit USDT (net of fee)
    """
    wallet = await _get_or_create_wallet(db, user_id)
    wid = wallet["id"]
    base_acct = await _get_or_create_account(db, wid, user_id, base_asset)
    quote_acct = await _get_or_create_account(db, wid, user_id, quote_asset)
    await _ensure_balance_row(db, wid, quote_acct["id"], user_id, quote_asset)

    net_quote = round(quote_received - fee, 8)
    ltx_id = str(uuid.uuid4())
    ltx = {"id": ltx_id, "user_id": user_id, "type": "SELL",
           "reference_type": "ORDER", "reference_id": order_id,
           "status": "PENDING",
           "metadata": {**(metadata or {}), "symbol": symbol, "base_quantity": base_quantity,
                         "quote_received": quote_received, "fee": fee, "realized_pnl": realized_pnl},
           "created_at": _now()}
    try:
        await db.ledger_transactions.insert_one(ltx)
    except Exception:
        pass

    # Debit BASE
    new_base = await _apply_balance_change(db, wid, base_asset, "available", -base_quantity)
    await _post_entry(db, ltx_id, wid, base_acct["id"], base_asset, "DEBIT",
                       base_quantity, new_base, "BASE_ASSET")

    # Credit USDT (net)
    new_quote = await _apply_balance_change(db, wid, quote_asset, "available", net_quote)
    await _post_entry(db, ltx_id, wid, quote_acct["id"], quote_asset, "CREDIT",
                       net_quote, new_quote, "QUOTE_ASSET")

    try:
        await db.ledger_transactions.update_one({"id": ltx_id}, {"$set": {"status": "POSTED"}})
    except Exception:
        pass
    await _audit(db, user_id, "SELL_SETTLED", "order", order_id,
                 {"symbol": symbol, "base": base_quantity, "quote": net_quote, "pnl": realized_pnl})
    return ltx


async def post_reversal(
    db,
    user_id: str,
    asset: str,
    amount: float,
    original_ref: str,
    reason: str = "Ledger reversal",
) -> Dict[str, Any]:
    """Post an immutable REVERSAL entry (never modifies/deletes historical entries)."""
    existing = await db.ledger_transactions.find_one(
        {"user_id": user_id, "type": "REVERSAL", "reference_id": f"rev:{original_ref}"}, {"_id": 0}
    )
    if existing:
        return existing
    wallet = await _get_or_create_wallet(db, user_id)
    wid = wallet["id"]
    acct = await _get_or_create_account(db, wid, user_id, asset)
    await _ensure_balance_row(db, wid, acct["id"], user_id, asset)
    amt = round(float(amount), 8)
    ltx = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "type": "REVERSAL",
        "reference_type": "REVERSAL",
        "reference_id": f"rev:{original_ref}",
        "status": "POSTED",
        "balanced": True,
        "metadata": {"original_ref": original_ref, "reason": reason, "asset": asset, "amount": amt},
        "created_at": _now(),
    }
    await db.ledger_transactions.insert_one(ltx)
    new_avail = await _apply_balance_change(db, wid, asset, "available", amt)
    await _post_entry(db, ltx["id"], "SYSTEM_CLEARING", "CLEARING_REVERSAL", asset, "DEBIT", amt, 0.0, "REVERSAL_OFFSET")
    await _post_entry(db, ltx["id"], wid, acct["id"], asset, "CREDIT", amt, new_avail, "REVERSAL_CREDIT")
    await _audit(db, user_id, "LEDGER_REVERSAL", "ledger", ltx["id"], {"asset": asset, "amount": amt, "original_ref": original_ref, "reason": reason})
    return ltx


async def post_ai_allocation(
    db,
    user_id: str,
    asset: str,
    amount: float,
    auth_id: str,
    mode: str = "LIVE",
) -> Dict[str, Any]:
    """Balanced internal transfer into separate AI Allocation Ledger (keeps wallet total unchanged)."""
    wallet = await _get_or_create_wallet(db, user_id)
    wid = wallet["id"]
    amt = round(float(amount), 8)
    ltx = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "type": "AI_ALLOCATION",
        "reference_type": "ALLOCATION_AUTH",
        "reference_id": auth_id,
        "status": "POSTED",
        "balanced": True,
        "metadata": {"asset": asset, "amount": amt, "mode": mode, "authorized_by": "USER_EXPLICIT"},
        "created_at": _now(),
    }
    await db.ledger_transactions.insert_one(ltx)
    await _post_entry(db, ltx["id"], f"WALLET_AVAIL:{wid}", "USER_AVAILABLE", asset, "DEBIT", amt, 0.0, "AI_CAPITAL_LOCK")
    await _post_entry(db, ltx["id"], f"AI_ALLOCATION:{wid}", "AI_VAULT_ALLOCATED", asset, "CREDIT", amt, 0.0, "AI_CAPITAL_LOCK")
    await _audit(db, user_id, "AI_CAPITAL_ALLOCATED", "allocation", auth_id, {"asset": asset, "amount": amt, "mode": mode})
    return ltx


async def post_ai_release(
    db,
    user_id: str,
    asset: str,
    amount: float,
    ref_id: str,
    mode: str = "LIVE",
) -> Dict[str, Any]:
    """Balanced internal transfer returning uninvested AI capital back to available wallet."""
    wallet = await _get_or_create_wallet(db, user_id)
    wid = wallet["id"]
    amt = round(float(amount), 8)
    ltx = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "type": "AI_RELEASE",
        "reference_type": "ALLOCATION_RELEASE",
        "reference_id": ref_id,
        "status": "POSTED",
        "balanced": True,
        "metadata": {"asset": asset, "amount": amt, "mode": mode, "authorized_by": "USER_EXPLICIT"},
        "created_at": _now(),
    }
    await db.ledger_transactions.insert_one(ltx)
    await _post_entry(db, ltx["id"], f"AI_ALLOCATION:{wid}", "AI_VAULT_ALLOCATED", asset, "DEBIT", amt, 0.0, "AI_CAPITAL_RELEASE")
    await _post_entry(db, ltx["id"], f"WALLET_AVAIL:{wid}", "USER_AVAILABLE", asset, "CREDIT", amt, 0.0, "AI_CAPITAL_RELEASE")
    await _audit(db, user_id, "AI_CAPITAL_RELEASED", "allocation", ref_id, {"asset": asset, "amount": amt, "mode": mode})
    return ltx


async def post_ai_profit_return(
    db,
    user_id: str,
    asset: str,
    amount: float,
    ref_id: str,
    mode: str = "LIVE",
) -> Dict[str, Any]:
    """Credit eligible realized LIVE profits back to available wallet via balanced double-entry."""
    wallet = await _get_or_create_wallet(db, user_id)
    wid = wallet["id"]
    acct = await _get_or_create_account(db, wid, user_id, asset)
    await _ensure_balance_row(db, wid, acct["id"], user_id, asset)
    amt = round(float(amount), 8)
    ltx = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "type": "AI_PROFIT_RETURN",
        "reference_type": "PROFIT_RETURN",
        "reference_id": ref_id,
        "status": "POSTED",
        "balanced": True,
        "metadata": {"asset": asset, "amount": amt, "mode": mode},
        "created_at": _now(),
    }
    await db.ledger_transactions.insert_one(ltx)
    new_avail = await _apply_balance_change(db, wid, asset, "available", amt)
    await _post_entry(db, ltx["id"], "SYSTEM_CLEARING", "CLEARING_TRADING_PNL", asset, "DEBIT", amt, 0.0, "TRADING_PROFIT_OUT")
    await _post_entry(db, ltx["id"], wid, acct["id"], asset, "CREDIT", amt, new_avail, "TRADING_PROFIT_CREDIT")
    await _audit(db, user_id, "AI_PROFIT_RETURNED", "profit_return", ref_id, {"asset": asset, "amount": amt, "mode": mode})
    return ltx


async def reconcile_user_ledger(db, user_id: str) -> Dict[str, Any]:
    """Verify user wallet_balances match immutable sum(CREDIT) - sum(DEBIT) in ledger_entries."""
    wallet = await _get_or_create_wallet(db, user_id)
    wid = wallet["id"]
    balances = await db.wallet_balances.find({"wallet_id": wid}, {"_id": 0}).to_list(100)
    entries = await db.ledger_entries.find({"wallet_id": wid}, {"_id": 0}).to_list(5000)

    ledger_net: Dict[str, float] = {}
    for e in entries:
        asset = str(e.get("asset") or "").upper()
        amt = float(e.get("amount") or 0.0)
        d = str(e.get("direction") or "").upper()
        ledger_net[asset] = ledger_net.get(asset, 0.0) + (amt if d == "CREDIT" else -amt)

    discrepancies = []
    checked = []
    for b in balances:
        asset = str(b.get("asset") or "").upper()
        cached_total = round(float(b.get("available", 0.0)) + float(b.get("locked", 0.0)), 8)
        if asset in ledger_net:
            l_val = round(ledger_net[asset], 8)
            diff = round(cached_total - l_val, 8)
            checked.append({"asset": asset, "wallet_total": cached_total, "ledger_net": l_val, "diff": diff})
            if abs(diff) > 0.01:
                discrepancies.append({"asset": asset, "wallet_total": cached_total, "ledger_net": l_val, "diff": diff})
    return {
        "balanced": len(discrepancies) == 0,
        "wallet_id": wid,
        "entries_checked": len(entries),
        "assets": checked,
        "discrepancies": discrepancies,
        "checked_at": _now(),
    }


async def get_ledger_history(db, user_id: str, limit: int = 50) -> List[Dict]:
    """Get recent ledger transactions enriched with exact amount/asset/fee from metadata or ledger_entries."""
    try:
        txns = await db.ledger_transactions.find(
            {"user_id": user_id}, {"_id": 0}
        ).sort("created_at", -1).limit(limit).to_list(limit)
        if not txns:
            return []

        # Pull wallet entries once so transactions without metadata.amount still display exact posted amounts
        entries_by_tx: Dict[str, List[Dict[str, Any]]] = {}
        try:
            wallet = await db.wallets.find_one({"user_id": user_id, "wallet_type": "SPOT"}, {"_id": 0})
            if wallet and wallet.get("id"):
                entries = await db.ledger_entries.find(
                    {"wallet_id": wallet["id"]}, {"_id": 0}
                ).limit(2000).to_list(2000)
                for e in entries:
                    ltx_id = e.get("ledger_transaction_id")
                    if ltx_id:
                        entries_by_tx.setdefault(ltx_id, []).append(e)
        except Exception:
            pass

        enriched: List[Dict[str, Any]] = []
        for t in txns:
            meta = t.get("metadata") if isinstance(t.get("metadata"), dict) else {}
            tx_entries = entries_by_tx.get(t.get("id", ""), [])
            amt = meta.get("amount")
            asset = meta.get("asset") or t.get("asset")
            fee = float(meta.get("fee") or 0.0)
            if amt is None:
                amt = meta.get("quote_amount")
            if amt is None and tx_entries:
                # Prefer quote/USDT entry or first non-zero user leg
                chosen = next((e for e in tx_entries if str(e.get("asset") or "").upper() in ("USDT", "INR")), tx_entries[0])
                amt = chosen.get("amount")
                if not asset:
                    asset = chosen.get("asset")
            if not asset:
                if tx_entries:
                    asset = tx_entries[0].get("asset")
                elif meta.get("symbol"):
                    sym = str(meta["symbol"]).upper()
                    asset = "INR" if sym.endswith("INR") else "USDT"
                else:
                    asset = "USDT"
            enriched.append({
                **t,
                "amount": round(float(amt or 0.0), 8),
                "asset": str(asset).upper(),
                "fee": round(fee, 8),
                "entry_count": len(tx_entries),
            })
        return enriched
    except Exception:
        return []


async def _audit(db, user_id: str, event_type: str, entity_type: str,
                 entity_id: str, payload: dict) -> None:
    """Append audit log entry."""
    try:
        await db.audit_logs.insert_one({
            "id": str(uuid.uuid4()), "user_id": user_id,
            "event_type": event_type, "entity_type": entity_type,
            "entity_id": entity_id, "payload": payload,
            "created_at": _now()
        })
    except Exception:
        pass
