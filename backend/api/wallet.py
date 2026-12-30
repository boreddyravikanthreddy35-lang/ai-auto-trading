"""
Wallet API - /api/wallet/*

Endpoints:
  GET  /api/wallet/balances           - All asset balances
  GET  /api/wallet/summary            - Portfolio summary with live prices
  GET  /api/wallet/transactions       - Ledger transaction history
  GET  /api/wallet/deposit-history    - Verified deposit history
  GET  /api/wallet/withdrawal-history - Withdrawal & payout history
"""
import csv
import io
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import server

from services import ai_trading_engine, ledger_service, wallet_service
from services.auth import current_user, optional_user
from services.market_data import ticker_24hr
from services.notifications import emit_notification
from services.payment_gateway import INR_PER_USDT

router = APIRouter(prefix="/wallet", tags=["wallet"])


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _resolve_user_id(user: Optional[Dict[str, Any]], user_id: str) -> str:
    return user["id"] if user else user_id


class DepositRequest(BaseModel):
    user_id: str = "default_user"
    asset: str = "USDT"
    amount: float


class WithdrawRequest(BaseModel):
    user_id: str = "default_user"
    asset: str = "USDT"
    amount: float


class InitializeRequest(BaseModel):
    user_id: str = "default_user"
    amount: float = 1000.0


@router.get("/balances")
async def get_balances(user_id: Optional[str] = None, user: Dict[str, Any] = Depends(current_user)):
    """Get all asset balances (available + locked) for the authenticated user."""
    uid = user["id"]
    db = server.db
    try:
        balances = await wallet_service.get_balances(db, uid)
        return {"status": "ok", "user_id": uid, "balances": balances}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/summary")
async def get_portfolio_summary(user_id: Optional[str] = None, user: Dict[str, Any] = Depends(current_user)):
    """Portfolio summary: total value in USDT, per-asset with live prices."""
    uid = user["id"]
    db = server.db
    try:
        balances = await wallet_service.get_balances(db, uid)

        price_map = {}
        total_value = 0.0
        assets_detail = []

        for b in balances:
            asset = b["asset"]
            total_qty = b["total"]
            if total_qty == 0:
                continue
            if asset == "USDT":
                price = 1.0
                value_usdt = total_qty
            else:
                try:
                    ticker_res, _ = await ticker_24hr([f"{asset}USDT"])
                    price = float(ticker_res[0].get("lastPrice", 0)) if ticker_res else 0.0
                except Exception:
                    price = 0.0
                value_usdt = round(total_qty * price, 2)
            price_map[asset] = price
            total_value += value_usdt
            assets_detail.append({
                **b,
                "price_usdt": price,
                "value_usdt": round(value_usdt, 2),
            })

        # Separate AI Trading Capital Vault, Exchange status, and Paper Trading balance (never mixed!)
        ai_cap: Dict[str, Any] = {
            "mode": "LIVE",
            "allocated_usdt": 0.0,
            "reserved_usdt": 0.0,
            "available_usdt": 0.0,
            "profit_vault_usdt": 0.0,
            "profit_vault_inr": 0.0,
            "realized_pnl_usdt": 0.0,
            "realized_pnl_inr": 0.0,
            "unrealized_pnl_usdt": 0.0,
            "unrealized_pnl_inr": 0.0,
            "total_pnl_usdt": 0.0,
            "total_pnl_inr": 0.0,
            "open_positions_count": 0,
            "trading_fees_usdt": 0.0,
            "funding_fees_usdt": 0.0,
            "status": "STOPPED",
        }
        paper_sep: Dict[str, Any] = {
            "is_simulated": True,
            "cash_usdt": 0.0,
            "realized_pnl_usdt": 0.0,
            "unrealized_pnl_usdt": 0.0,
            "total_pnl_usdt": 0.0,
            "ai_allocated_usdt": 0.0,
            "ai_invested_usdt": 0.0,
            "ai_profit_vault_usdt": 0.0,
            "open_positions_count": 0,
        }
        ex_connected = 0
        total_unrealized = 0.0
        total_realized = 0.0
        try:
            cfg = await ai_trading_engine.get_or_create_config(db, uid)
            lv = await ai_trading_engine.get_or_create_vault(db, uid, "LIVE")
            pv = await ai_trading_engine.get_or_create_vault(db, uid, "PAPER")
            p_doc = await db.portfolios.find_one({"user_id": uid}, {"_id": 0})

            live_ai_open = await db.ai_trader_positions.find(
                {"user_id": uid, "mode": "LIVE", "status": "OPEN"}, {"_id": 0}
            ).to_list(50)
            live_ai_closed = await db.ai_trader_positions.find(
                {"user_id": uid, "mode": "LIVE", "status": "CLOSED"}, {"_id": 0}
            ).to_list(200)
            paper_ai_open = await db.ai_trader_positions.find(
                {"user_id": uid, "mode": "PAPER", "status": "OPEN"}, {"_id": 0}
            ).to_list(50)

            raw_positions = await db.positions.find({"user_id": uid}, {"_id": 0}).to_list(100)
            live_spot_open, live_spot_closed, paper_spot_open = [], [], []
            for p in raw_positions:
                env = str(p.get("environment") or "").upper()
                src = str(p.get("source") or "").lower()
                st = str(p.get("status") or "OPEN").upper()
                if env == "PAPER" or src == "paper" or (not env and not p.get("status")):
                    if st == "OPEN":
                        paper_spot_open.append(p)
                elif st == "CLOSED":
                    live_spot_closed.append(p)
                else:
                    live_spot_open.append(p)

            syms_needed = sorted({
                str(pos.get("symbol") or "").upper()
                for pos in (live_ai_open + paper_ai_open + paper_spot_open + live_spot_open)
                if pos.get("symbol")
            })
            sym_price_map: Dict[str, float] = {}
            if syms_needed:
                try:
                    t_rows, _ = await ticker_24hr(syms_needed)
                    for row in (t_rows or []):
                        s = str(row.get("symbol") or "").upper()
                        px = float(row.get("lastPrice") or row.get("price") or 0.0)
                        if s and px > 0:
                            sym_price_map[s] = px
                except Exception:
                    pass

            live_ai_unrealized = ai_trading_engine.sum_positions_unrealized_usdt(live_ai_open, sym_price_map)
            live_spot_unrealized = 0.0
            for sp in live_spot_open:
                if sp.get("symbol") and float(sp.get("quantity") or 0) > 0:
                    live_spot_unrealized += ai_trading_engine.sum_positions_unrealized_usdt([sp], sym_price_map)
                else:
                    live_spot_unrealized += float(sp.get("unrealized_pnl") or 0.0)

            live_ai_realized = float(lv.get("realized_pnl_usdt") or 0.0)
            if live_ai_realized == 0.0 and live_ai_closed:
                live_ai_realized = sum(float(c.get("realized_pnl_usdt") or 0.0) for c in live_ai_closed)
            live_spot_realized = sum(float(p.get("realized_pnl") or 0.0) for p in live_spot_closed)

            total_unrealized = round(live_ai_unrealized + live_spot_unrealized, 4)
            total_realized = round(live_ai_realized + live_spot_realized, 4)

            ai_cap = {
                "mode": "LIVE",
                "trader_status": cfg.get("status", "STOPPED"),
                "execution_mode": cfg.get("execution_mode", "PAPER"),
                "max_drawdown_pct": float(cfg.get("max_drawdown_pct", 15.0)),
                "allocated_usdt": round(float(lv.get("allocated_capital_usdt") or 0.0), 4),
                "allocated_inr": round(float(lv.get("allocated_capital_usdt") or 0.0) * INR_PER_USDT, 2),
                "reserved_usdt": round(float(lv.get("invested_capital_usdt") or 0.0), 4),
                "reserved_inr": round(float(lv.get("invested_capital_usdt") or 0.0) * INR_PER_USDT, 2),
                "available_usdt": round(float(lv.get("available_balance_usdt") or 0.0), 4),
                "available_inr": round(float(lv.get("available_balance_usdt") or 0.0) * INR_PER_USDT, 2),
                "profit_vault_usdt": round(float(lv.get("profit_vault_usdt") or 0.0), 4),
                "profit_vault_inr": round(float(lv.get("profit_vault_usdt") or 0.0) * INR_PER_USDT, 2),
                "realized_pnl_usdt": round(live_ai_realized, 4),
                "realized_pnl_inr": round(live_ai_realized * INR_PER_USDT, 2),
                "unrealized_pnl_usdt": round(live_ai_unrealized, 4),
                "unrealized_pnl_inr": round(live_ai_unrealized * INR_PER_USDT, 2),
                "total_pnl_usdt": round(live_ai_realized + live_ai_unrealized, 4),
                "total_pnl_inr": round((live_ai_realized + live_ai_unrealized) * INR_PER_USDT, 2),
                "open_positions_count": len(live_ai_open),
                "trading_fees_usdt": round(float(lv.get("total_fees_usdt") or 0.0), 6),
                "funding_fees_usdt": round(float(lv.get("funding_fees_usdt") or 0.0), 6),
            }

            paper_ai_unrealized = ai_trading_engine.sum_positions_unrealized_usdt(paper_ai_open, sym_price_map)
            paper_manual_unrealized = ai_trading_engine.sum_positions_unrealized_usdt(paper_spot_open, sym_price_map)
            paper_realized = round(
                float((p_doc or {}).get("realized_pnl") or 0.0) + float(pv.get("realized_pnl_usdt") or 0.0),
                4,
            )
            paper_unrealized = round(paper_ai_unrealized + paper_manual_unrealized, 4)
            paper_sep = {
                "is_simulated": True,
                "cash_usdt": round(float((p_doc or {}).get("cash") or 0.0), 2),
                "realized_pnl_usdt": paper_realized,
                "unrealized_pnl_usdt": paper_unrealized,
                "total_pnl_usdt": round(paper_realized + paper_unrealized, 4),
                "ai_allocated_usdt": round(float(pv.get("allocated_capital_usdt") or 0.0), 4),
                "ai_invested_usdt": round(float(pv.get("invested_capital_usdt") or 0.0), 4),
                "ai_profit_vault_usdt": round(float(pv.get("profit_vault_usdt") or 0.0), 4),
                "open_positions_count": len(paper_ai_open) + len(paper_spot_open),
            }
            ex_docs = await db.exchange_settings.find({"user_id": uid}, {"_id": 0}).to_list(20)
            ex_connected = sum(1 for d in ex_docs if d.get("last_test_status") == "ok")
        except Exception:
            pass

        usdt_avail = next((float(a.get("available") or 0.0) for a in assets_detail if a.get("asset") == "USDT"), 0.0)
        usdt_locked = next((float(a.get("locked") or 0.0) for a in assets_detail if a.get("asset") == "USDT"), 0.0)

        return {
            "status": "ok",
            "user_id": uid,
            "inr_per_usdt": INR_PER_USDT,
            "total_value_usdt": round(total_value, 2),
            "total_value_inr_equiv": round(total_value * INR_PER_USDT, 2),
            "usdt_available": round(usdt_avail, 4),
            "usdt_locked": round(usdt_locked, 4),
            "withdrawable_usdt": round(max(0.0, usdt_avail), 4),
            "withdrawable_inr_equiv": round(max(0.0, usdt_avail) * INR_PER_USDT, 2),
            "inr_available_equiv": round(usdt_avail * INR_PER_USDT, 2),
            "total_unrealized_pnl": round(total_unrealized, 4),
            "total_unrealized_pnl_inr": round(total_unrealized * INR_PER_USDT, 2),
            "total_realized_pnl": round(total_realized, 4),
            "total_realized_pnl_inr": round(total_realized * INR_PER_USDT, 2),
            "net_pnl": round(total_realized + total_unrealized, 4),
            "ai_capital": ai_cap,
            "exchange_summary": {"connected_count": ex_connected},
            "paper_trading_separate": paper_sep,
            "assets": assets_detail,
            "updated_at": _now(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/deposit")
async def deposit(_req: DepositRequest):
    """Simulated deposits are disabled; use a real payment gateway endpoint."""
    raise HTTPException(
        status_code=410,
        detail="Simulated deposits are disabled. Fund your wallet via Razorpay, Cashfree, or Stripe (/api/payment/*).",
    )


@router.post("/withdraw")
async def withdraw(_req: WithdrawRequest):
    """Simulated withdrawals are disabled; use real payout or withdrawal endpoints."""
    raise HTTPException(
        status_code=410,
        detail="Simulated withdrawals are disabled. Use /api/payment/payout/request or /api/withdrawals/request.",
    )


@router.get("/transactions")
async def get_transactions(
    user_id: Optional[str] = None,
    limit: int = 50,
    user: Dict[str, Any] = Depends(current_user),
):
    uid = user["id"]
    try:
        txns = await ledger_service.get_ledger_history(server.db, uid, limit)
        return {"status": "ok", "user_id": uid, "transactions": txns, "count": len(txns)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/initialize")
async def initialize_wallet(_req: InitializeRequest):
    """Simulated wallet initialization is disabled; fund wallet via payment gateway."""
    raise HTTPException(
        status_code=410,
        detail="Simulated wallet initialization is disabled. Fund your wallet via Razorpay, Cashfree, or Stripe.",
    )


@router.get("/deposit-history")
async def deposit_history(
    user_id: Optional[str] = None,
    limit: int = 50,
    user: Dict[str, Any] = Depends(current_user),
):
    uid = user["id"]
    db = server.db
    try:
        deps = await db.deposits.find({"user_id": uid}, {"_id": 0}).sort("created_at", -1).limit(limit).to_list(limit)
        ltxs = await db.ledger_transactions.find({"user_id": uid, "type": "DEPOSIT"}, {"_id": 0}).sort("created_at", -1).limit(limit).to_list(limit)

        seen_ids = set()
        combined = []
        for d in deps:
            did = d.get("id") or d.get("ledger_transaction_id")
            if did and did not in seen_ids:
                seen_ids.add(did)
                combined.append(d)

        for tx in ltxs:
            ref_id = tx.get("reference_id") or tx.get("id")
            if ref_id not in seen_ids:
                seen_ids.add(ref_id)
                meta = tx.get("metadata") or {}
                combined.append({
                    "id": tx.get("id"),
                    "user_id": tx.get("user_id"),
                    "asset": meta.get("asset", "USDT"),
                    "amount": float(meta.get("amount", 0)),
                    "fee": float(meta.get("fee", 0)),
                    "net_amount": float(meta.get("amount", 0)),
                    "status": "CREDITED",
                    "simulated": bool(meta.get("simulated", False)),
                    "tx_hash": f"TX_{tx.get('id')[:8].upper()}",
                    "ledger_transaction_id": tx.get("id"),
                    "created_at": tx.get("created_at"),
                    "confirmed_at": tx.get("created_at"),
                })

        combined.sort(key=lambda x: str(x.get("created_at", "")), reverse=True)
        return {"status": "ok", "user_id": uid, "deposits": combined[:limit], "count": len(combined)}
    except Exception:
        return {"status": "ok", "user_id": uid, "deposits": [], "count": 0}


@router.get("/withdrawal-history")
async def withdrawal_history(
    user_id: Optional[str] = None,
    limit: int = 50,
    user: Dict[str, Any] = Depends(current_user),
):
    uid = user["id"]
    db = server.db
    try:
        wds = await db.withdrawals.find({"user_id": uid}, {"_id": 0}).sort("created_at", -1).limit(limit).to_list(limit)
        ltxs = await db.ledger_transactions.find({"user_id": uid, "type": "WITHDRAWAL"}, {"_id": 0}).sort("created_at", -1).limit(limit).to_list(limit)

        seen_ids = set()
        combined = []
        for w in wds:
            wid = w.get("id") or w.get("ledger_transaction_id")
            if wid and wid not in seen_ids:
                seen_ids.add(wid)
                combined.append(w)

        for tx in ltxs:
            ref_id = tx.get("reference_id") or tx.get("id")
            if ref_id not in seen_ids:
                seen_ids.add(ref_id)
                meta = tx.get("metadata") or {}
                amt = float(meta.get("amount", 0))
                fee = float(meta.get("fee", 0))
                combined.append({
                    "id": tx.get("id"),
                    "user_id": tx.get("user_id"),
                    "asset": meta.get("asset", "USDT"),
                    "amount": amt,
                    "fee": fee,
                    "net_amount": amt - fee,
                    "status": "COMPLETED",
                    "tx_hash": f"TX_{tx.get('id')[:8].upper()}",
                    "ledger_transaction_id": tx.get("id"),
                    "created_at": tx.get("created_at"),
                    "completed_at": tx.get("created_at"),
                })

        combined.sort(key=lambda x: str(x.get("created_at", "")), reverse=True)
        return {"status": "ok", "user_id": uid, "withdrawals": combined[:limit], "count": len(combined)}
    except Exception:
        return {"status": "ok", "user_id": uid, "withdrawals": [], "count": 0}


# ── AI Trading Capital Management, Reconciliation, Beneficiaries & CSV Export ─

class WalletCapitalRequest(BaseModel):
    amount: float = Field(..., gt=0)
    currency: str = Field("INR", description="INR | USDT")
    mode: str = Field("LIVE", description="LIVE | PAPER")
    user_confirmed: bool = Field(False, description="Explicit fresh confirmation required for allocation")


class AllowlistAddressRequest(BaseModel):
    network: str = Field(..., max_length=16)
    address: str = Field(..., min_length=10, max_length=128)
    label: str = Field(..., min_length=2, max_length=64)


class BeneficiaryRequest(BaseModel):
    mode: str = Field("UPI", description="UPI | BANK")
    label: str = Field(..., min_length=2, max_length=64)
    account_holder: str = Field(..., min_length=2, max_length=80)
    upi_id: Optional[str] = None
    bank_account: Optional[str] = None
    ifsc: Optional[str] = None


@router.get("/reconcile")
async def reconcile_wallet(user: Dict[str, Any] = Depends(current_user)):
    """Check internal wallet_balances against immutable double-entry ledger_entries."""
    res = await ledger_service.reconcile_user_ledger(server.db, user["id"])
    return {"status": "ok", **res}


@router.get("/allocation-authorizations")
async def list_allocation_authorizations(user: Dict[str, Any] = Depends(current_user)):
    rows = await server.db.allocation_authorizations.find({"user_id": user["id"]}, {"_id": 0}).sort("authorized_at", -1).limit(50).to_list(50)
    return {"status": "ok", "authorizations": rows}


@router.post("/allocate-ai")
async def allocate_wallet_to_ai(req: WalletCapitalRequest, user: Dict[str, Any] = Depends(current_user)):
    if not req.user_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Explicit user confirmation is required before allocating wallet funds to AI trading.",
        )
    if req.mode.upper() == "LIVE":
        from services.trading_account_service import check_live_trading_allowed
        ok, _st, reason = await check_live_trading_allowed(server.db, user["id"])
        if not ok:
            raise HTTPException(status_code=403, detail=reason)
    try:
        res = await ai_trading_engine.allocate_capital(
            server.db, user["id"], amount=req.amount, currency=req.currency, mode=req.mode.upper()
        )
        await emit_notification(
            server.db,
            user_id=user["id"],
            kind="system",
            event_type="CAPITAL_ALLOCATED",
            category="SYSTEM",
            title=f"[CAPITAL ALLOCATED] {req.currency.upper()} {req.amount:,.2f} ({req.mode.upper()})",
            body="Explicitly authorized by user and posted to immutable AI Allocation Ledger.",
            status="INFO",
            dedup_ttl=5.0,
        )
        return {"status": "ok", **res}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/withdrawal-allowlist")
async def list_withdrawal_allowlist(user: Dict[str, Any] = Depends(current_user)):
    rows = await server.db.withdrawal_allowlist.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).to_list(50)
    return {"status": "ok", "allowlist": rows}


@router.post("/withdrawal-allowlist")
async def add_withdrawal_allowlist(req: AllowlistAddressRequest, user: Dict[str, Any] = Depends(current_user)):
    from services import withdrawal_service
    net_u = req.network.strip().upper()
    addr = req.address.strip()
    ok, err = withdrawal_service.validate_destination_address(net_u, addr)
    if not ok:
        raise HTTPException(status_code=400, detail=err)
    doc = {
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "network": net_u,
        "address": addr,
        "label": req.label.strip(),
        "created_at": _now(),
    }
    await server.db.withdrawal_allowlist.insert_one(dict(doc))
    await emit_notification(
        server.db,
        user_id=user["id"],
        kind="system",
        event_type="ALLOWLIST_ADDED",
        category="SYSTEM",
        title=f"[SECURITY] Withdrawal Address Allowlisted ({net_u})",
        body=f"{doc['label']}: {addr[:6]}…{addr[-4:]}. Review immediately if unauthorized.",
        status="RISK ALERT",
        dedup_ttl=5.0,
    )
    return {"status": "ok", "entry": doc}


@router.delete("/withdrawal-allowlist/{entry_id}")
async def delete_withdrawal_allowlist(entry_id: str, user: Dict[str, Any] = Depends(current_user)):
    r = await server.db.withdrawal_allowlist.delete_one({"id": entry_id, "user_id": user["id"]})
    if getattr(r, "deleted_count", 0) == 0:
        raise HTTPException(status_code=404, detail="Allowlist entry not found")
    return {"status": "ok", "deleted": entry_id}


@router.post("/release-ai")
async def release_wallet_from_ai(req: WalletCapitalRequest, user: Dict[str, Any] = Depends(current_user)):
    try:
        res = await ai_trading_engine.withdraw_from_vault(
            server.db, user["id"], target="CAPITAL", amount=req.amount, currency=req.currency, mode=req.mode.upper()
        )
        await emit_notification(
            server.db,
            user_id=user["id"],
            kind="system",
            event_type="CAPITAL_RELEASED",
            category="SYSTEM",
            title=f"[CAPITAL RELEASED] {req.currency.upper()} {req.amount:,.2f} ({req.mode.upper()})",
            body="Uninvested AI trading capital returned to wallet available balance.",
            status="INFO",
            dedup_ttl=5.0,
        )
        return {"status": "ok", **res}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/beneficiaries")
async def list_beneficiaries(user: Dict[str, Any] = Depends(current_user)):
    rows = await server.db.payout_beneficiaries.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).to_list(50)
    return {"status": "ok", "beneficiaries": rows}


@router.post("/beneficiaries")
async def add_beneficiary(req: BeneficiaryRequest, user: Dict[str, Any] = Depends(current_user)):
    mode_u = req.mode.upper()
    if mode_u == "UPI":
        if not req.upi_id or not re.match(r"^[a-zA-Z0-9._-]{2,64}@[a-zA-Z0-9]{2,32}$", req.upi_id.strip()):
            raise HTTPException(status_code=400, detail="Enter a valid UPI ID (e.g. name@okbank)")
        masked = req.upi_id.strip()
    elif mode_u == "BANK":
        acc = (req.bank_account or "").strip()
        ifsc = (req.ifsc or "").strip().upper()
        if not re.match(r"^\d{8,20}$", acc):
            raise HTTPException(status_code=400, detail="Enter a valid bank account number (8-20 digits)")
        if not re.match(r"^[A-Z]{4}0[A-Z0-9]{6}$", ifsc):
            raise HTTPException(status_code=400, detail="Enter a valid 11-character IFSC code")
        masked = f"••••{acc[-4:]} ({ifsc})"
    else:
        raise HTTPException(status_code=400, detail="mode must be UPI or BANK")

    doc = {
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "mode": mode_u,
        "label": req.label.strip(),
        "account_holder": req.account_holder.strip(),
        "destination_masked": masked,
        "verification_status": "PENDING_PROVIDER_CHECK",
        "created_at": _now(),
    }
    await server.db.payout_beneficiaries.insert_one(dict(doc))
    await emit_notification(
        server.db,
        user_id=user["id"],
        kind="system",
        event_type="BENEFICIARY_ADDED",
        category="SYSTEM",
        title=f"[SECURITY] New Payout Beneficiary Added ({mode_u})",
        body=f"{doc['label']} ({masked}) saved. Review immediately if you did not authorize this.",
        status="RISK ALERT",
        dedup_ttl=5.0,
    )
    return {"status": "ok", "beneficiary": doc}


@router.delete("/beneficiaries/{beneficiary_id}")
async def delete_beneficiary(beneficiary_id: str, user: Dict[str, Any] = Depends(current_user)):
    r = await server.db.payout_beneficiaries.delete_one({"id": beneficiary_id, "user_id": user["id"]})
    if getattr(r, "deleted_count", 0) == 0:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
    return {"status": "ok", "deleted": beneficiary_id}


@router.get("/export")
async def export_wallet_csv(
    kind: str = Query("ledger", description="ledger | deposits | withdrawals | payments"),
    user: Dict[str, Any] = Depends(current_user),
):
    db = server.db
    uid = user["id"]
    buf = io.StringIO()
    w = csv.writer(buf)
    k = kind.lower()
    if k == "deposits":
        rows = await db.deposits.find({"user_id": uid}, {"_id": 0}).sort("created_at", -1).to_list(500)
        w.writerow(["created_at", "id", "asset", "amount", "fee", "status", "reference"])
        for r in rows:
            w.writerow([r.get("created_at"), r.get("id"), r.get("asset"), r.get("amount"), r.get("fee"), r.get("status"), r.get("tx_hash") or r.get("ledger_transaction_id")])
    elif k == "withdrawals":
        rows = await db.withdrawals.find({"user_id": uid}, {"_id": 0}).sort("created_at", -1).to_list(500)
        w.writerow(["created_at", "id", "asset", "network", "amount", "fee", "net_amount", "status", "destination"])
        for r in rows:
            w.writerow([r.get("created_at"), r.get("id"), r.get("asset"), r.get("network"), r.get("amount"), r.get("fee"), r.get("net_amount"), r.get("status"), r.get("destination_address")])
    elif k == "payments":
        rows = await db.payment_transactions.find({"user_id": uid}, {"_id": 0}).sort("created_at", -1).to_list(500)
        w.writerow(["created_at", "id", "session_id", "amount", "currency", "status", "payment_status"])
        for r in rows:
            w.writerow([r.get("created_at"), r.get("id"), r.get("session_id"), r.get("amount"), r.get("currency"), r.get("status"), r.get("payment_status")])
    else:
        rows = await db.ledger_transactions.find({"user_id": uid}, {"_id": 0}).sort("created_at", -1).to_list(500)
        w.writerow(["created_at", "id", "type", "reference_type", "reference_id", "status", "balanced"])
        for r in rows:
            w.writerow([r.get("created_at"), r.get("id"), r.get("type"), r.get("reference_type"), r.get("reference_id"), r.get("status"), r.get("balanced", True)])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="signalforge_wallet_{k}.csv"'},
    )
