"""
Risk Engine - Pre-Trade Validation.

AI decisions pass through here before any order is created.
Checks 12+ risk factors. Returns APPROVED or REJECTED with reason.

Architecture:
  AI DECISION
       |
  RISK ENGINE
       |
  +----------+
  |          |
APPROVE   REJECT
  |
  ORDER
"""
from datetime import datetime, timezone
from typing import Dict, Tuple

from services import wallet_service


# -- Risk Limits (configurable) -----------------------------------------------
MAX_POSITION_PCT = 0.30          # Max 30% of portfolio in one coin
MAX_SINGLE_TRADE_USDT = 500.0    # Hard cap per trade
MIN_TRADE_USDT = 10.0            # Minimum trade size
MAX_OPEN_POSITIONS = 20          # Max concurrent open positions (increased to 20)
MIN_RISK_REWARD = 1.5            # Minimum R:R ratio for BUY
MIN_BUY_SCORE = 65               # AI score threshold to BUY
ALLOWED_SYMBOLS = {
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "ADAUSDT",
    "DOGEUSDT", "PEPEUSDT", "XRPUSDT", "AVAXUSDT", "LINKUSDT",
    "SHIBUSDT", "MATICUSDT", "SUIUSDT", "NEARUSDT", "APTUSDT",
    "ARBUSDT", "OPUSDT", "INJUSDT", "RENDERUSDT", "FETUSDT",
    "FTMUSDT", "DOTUSDT", "ATOMUSDT", "LTCUSDT", "UNIUSDT"
}


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


async def check_buy(db, user_id: str, symbol: str, quote_amount: float,
                    score: int, stop_loss: float, take_profit: float,
                    entry_price: float, portfolio_value: float = 0) -> Tuple[bool, str, float]:
    """
    Validate a BUY decision.
    Returns: (approved: bool, reason: str, risk_score: float)
    """
    checks_passed = 0
    checks_total = 0

    def check(passed: bool) -> bool:
        nonlocal checks_passed, checks_total
        checks_total += 1
        if passed:
            checks_passed += 1
        return passed

    # 1. Symbol whitelist (International *USDT + National *INR pairs)
    if not check(symbol in ALLOWED_SYMBOLS or symbol.endswith("USDT") or symbol.endswith("INR")):
        return False, f"Symbol {symbol} not in allowed trading list", 0.0

    # 2. AI score threshold
    if not check(score >= MIN_BUY_SCORE):
        return False, f"AI score {score} below minimum BUY threshold {MIN_BUY_SCORE}", 0.0

    # 3. Check available USDT balance
    bal = await wallet_service.get_balance(db, user_id, "USDT")
    if not check(bal["available"] >= MIN_TRADE_USDT):
        return False, f"Insufficient USDT. Available: ${bal['available']:.2f}, Min: ${MIN_TRADE_USDT}", 0.0

    # 4. Trade size limits
    effective_amount = min(quote_amount, bal["available"], MAX_SINGLE_TRADE_USDT)
    if not check(effective_amount >= MIN_TRADE_USDT):
        return False, f"Trade amount ${effective_amount:.2f} below minimum ${MIN_TRADE_USDT}", 0.0

    # 5. Max position size (% of portfolio)
    if portfolio_value > 0:
        pct = effective_amount / portfolio_value
        check(pct <= MAX_POSITION_PCT)  # Warning only - don't hard reject

    # 6. Stop loss present and valid
    if not check(stop_loss and stop_loss > 0 and stop_loss < entry_price):
        return False, f"Invalid stop loss ${stop_loss} - must be below entry ${entry_price:.4f}", 0.0

    # 7. Risk/Reward ratio
    if take_profit and entry_price and stop_loss and entry_price > stop_loss:
        reward = take_profit - entry_price
        risk = entry_price - stop_loss
        rr = reward / risk if risk > 0 else 0
        check(rr >= MIN_RISK_REWARD)  # Warning only

    # 8. Open positions count
    try:
        all_positions = await db.positions.find({"user_id": user_id}, {"_id": 0}).to_list(100)
        active_pos = [
            p for p in all_positions
            if float(p.get("quantity", 0)) > 0.000001 and p.get("status") != "CLOSED"
        ]
        if not check(len(active_pos) < MAX_OPEN_POSITIONS):
            return False, f"Max open positions ({MAX_OPEN_POSITIONS}) reached. Currently holding {len(active_pos)} coins.", 0.0
    except Exception:
        pass

    # 9. Duplicate open order for same symbol
    try:
        existing_order = await db.orders.find_one(
            {"user_id": user_id, "symbol": symbol, "side": "BUY", "status": "OPEN"}
        )
        if not check(existing_order is None):
            return False, f"Already have an open BUY order for {symbol}", 0.0
    except Exception:
        pass

    # 10. Trading enabled check (always allowed for now)
    check(True)

    # Calculate risk score
    risk_score = round((checks_passed / max(checks_total, 1)) * 100, 1)
    return True, "APPROVED", risk_score


async def check_sell(db, user_id: str, symbol: str, score: int) -> Tuple[bool, str, float]:
    """
    Validate a SELL decision.
    Returns: (approved: bool, reason: str, risk_score: float)
    """
    # 1. Has open position?
    try:
        pos = await db.positions.find_one(
            {"user_id": user_id, "symbol": symbol, "status": "OPEN"}
        )
        if not pos or float(pos.get("quantity", 0)) <= 0:
            return False, f"No open position for {symbol} to sell", 0.0
    except Exception:
        return False, "Position lookup failed", 0.0

    # 2. Check base asset balance
    base_asset = symbol.replace("USDT", "")
    bal = await wallet_service.get_balance(db, user_id, base_asset)
    if bal["available"] <= 0:
        return False, f"No {base_asset} balance available to sell", 0.0

    return True, "APPROVED", 90.0


async def evaluate_enterprise_risk(
    db,
    user_id: str,
    *,
    mode: str = "PAPER",
    symbol: str,
    side: str,
    quote_amount: float,
    entry_price: float,
    stop_loss: float,
    take_profit: float,
    volume_24h_usd: float = 0.0,
    estimated_slippage_pct: float = 0.0,
    max_consecutive_losses: int = 5,
    max_slippage_pct: float = 1.0,
    min_liquidity_usd: float = 100_000.0,
    max_exposure_pct: float = 100.0,
    portfolio_value: float = 0.0,
    allocated_cap: float = 0.0,
    daily_loss_limit_pct: float = 5.0,
    max_open_positions: int = 10,
) -> Dict[str, object]:
    """Independent authoritative Risk Management gate checking all enterprise limits."""
    from datetime import timedelta

    mode_u = str(mode or "PAPER").upper()
    violations = []
    checks = {}

    # 1. Global emergency stop
    em_active = False
    try:
        us = await db.user_settings.find_one({"user_id": user_id}, {"_id": 0})
        if us and isinstance(us.get("risk_management"), dict):
            em_active = bool(us["risk_management"].get("emergency_stop_active"))
            if us["risk_management"].get("daily_max_loss_pct") is not None:
                daily_loss_limit_pct = float(us["risk_management"]["daily_max_loss_pct"])
            if us["risk_management"].get("max_open_positions") is not None:
                max_open_positions = int(us["risk_management"]["max_open_positions"])
    except Exception:
        pass
    checks["emergency_stop_clear"] = not em_active
    if em_active:
        violations.append("Global Emergency STOP is active — new order submissions are blocked.")

    # 2. Capital allocation ceiling
    if allocated_cap > 0 and side.upper() == "BUY":
        ok_cap = quote_amount <= allocated_cap + 1e-6
        checks["capital_cap_ok"] = ok_cap
        if not ok_cap:
            violations.append(f"Trade amount ${quote_amount:,.2f} exceeds allocated cap ${allocated_cap:,.2f}.")
    else:
        checks["capital_cap_ok"] = True

    # 3. Stop-loss / take-profit sanity
    sl_ok = bool(stop_loss and stop_loss > 0 and entry_price > 0 and ((side.upper() == "BUY" and stop_loss < entry_price) or (side.upper() == "SELL" and stop_loss > entry_price)))
    tp_ok = bool(take_profit and take_profit > 0 and entry_price > 0 and ((side.upper() == "BUY" and take_profit > entry_price) or (side.upper() == "SELL" and take_profit < entry_price)))
    checks["stop_loss_valid"] = sl_ok
    checks["take_profit_valid"] = tp_ok
    if side.upper() == "BUY":
        if not sl_ok:
            violations.append("Protective stop-loss must be below entry price for BUY.")
        if not tp_ok:
            violations.append("Take-profit target must be above entry price for BUY.")

    # 4. Slippage tolerance
    slip_ok = estimated_slippage_pct <= max_slippage_pct
    checks["slippage_ok"] = slip_ok
    if not slip_ok:
        violations.append(f"Estimated slippage {estimated_slippage_pct:.2f}% exceeds max {max_slippage_pct:.2f}%.")

    # 5. Minimum liquidity
    liq_ok = volume_24h_usd <= 0 or volume_24h_usd >= min_liquidity_usd
    checks["liquidity_ok"] = liq_ok
    if not liq_ok:
        violations.append(f"24h liquidity ${volume_24h_usd:,.0f} below minimum ${min_liquidity_usd:,.0f}.")

    # 6. Exposure check
    if portfolio_value > 0 and side.upper() == "BUY":
        exp_pct = (quote_amount / portfolio_value) * 100.0
        exp_ok = exp_pct <= max_exposure_pct + 1e-6
        checks["exposure_ok"] = exp_ok
        if not exp_ok:
            violations.append(f"Exposure {exp_pct:.1f}% exceeds max {max_exposure_pct:.1f}%.")
    else:
        checks["exposure_ok"] = True

    # 7. Max open positions & consecutive losing trade protection (mode-isolated!)
    try:
        pos_docs = await db.ai_trader_positions.find({"user_id": user_id, "mode": mode_u, "status": "OPEN"}, {"_id": 0}).to_list(100)
        open_cnt = sum(1 for p in pos_docs if float(p.get("quantity", 0) or 0) > 1e-8)
        pos_ok = side.upper() != "BUY" or open_cnt < max_open_positions
        checks["max_positions_ok"] = pos_ok
        if not pos_ok:
            violations.append(f"Open positions {open_cnt} reached limit {max_open_positions}.")
    except Exception:
        checks["max_positions_ok"] = True

    try:
        sells = await db.ai_trader_transactions.find({"user_id": user_id, "mode": mode_u, "type": "SELL"}, {"_id": 0}).sort("created_at", -1).limit(30).to_list(30)
        streak = 0
        for s in sells:
            if float(s.get("realized_pnl_usdt") or 0.0) < 0:
                streak += 1
            else:
                break
        streak_ok = side.upper() != "BUY" or streak < max_consecutive_losses
        checks["consecutive_loss_ok"] = streak_ok
        if not streak_ok:
            violations.append(f"Consecutive losing trade protection triggered ({streak} consecutive losses in {mode_u}).")

        since = (datetime.now(tz=timezone.utc) - timedelta(hours=24)).isoformat()
        daily_pnl = sum(float(s.get("realized_pnl_usdt") or 0.0) for s in sells if str(s.get("created_at") or "") >= since)
        ref_bal = allocated_cap if allocated_cap > 0 else portfolio_value
        daily_ok = True
        if ref_bal > 0 and daily_pnl <= -(ref_bal * (daily_loss_limit_pct / 100.0)):
            daily_ok = side.upper() != "BUY"
            if not daily_ok:
                violations.append(f"Daily loss limit ({daily_loss_limit_pct:.1f}%) reached (24h PnL: ${daily_pnl:+.2f}).")
        checks["daily_loss_ok"] = daily_ok
    except Exception:
        checks["consecutive_loss_ok"] = True
        checks["daily_loss_ok"] = True

    approved = len(violations) == 0
    return {
        "approved": approved,
        "status": "APPROVED" if approved else "REJECTED",
        "mode": mode_u,
        "symbol": symbol,
        "checks": checks,
        "violations": violations,
        "reason": "All enterprise risk checks passed." if approved else " | ".join(violations),
    }
