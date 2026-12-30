"""AI Trade Intelligence & Trade Rejection Explanation Engine.

Upgraded institutional architecture preserving all 8 core modules:
1. Market Regime Detector (TRENDING | RANGING | HIGH_VOLATILITY)
2. Adaptive Strategy Selector (Momentum | Mean Reversion | Breakout)
3. De-Correlated Multi-Component Trade Quality Score Breakdown
4. Risk Engine & Security Guard (Real Margin, Exposure, Daily Loss, SL/TP, R:R)
5. "Why NOT this trade?" Trade Rejection Intelligence Engine
6. 4-Path Counterfactual Scenario Engine (BUY NOW | SELL NOW | WAIT | DO NOTHING)
7. Honest Trading Memory & Regime Performance Analytics (real records only)
8. Model Disagreement & Uncertainty Gauge

Status Separation Guarantee:
- AI RECOMMENDATION: BUY | SELL | WAIT
- STRATEGY VALIDATION: PASSED | FAILED
- RISK VALIDATION: APPROVED | REJECTED
- EXECUTION STATUS: NOT SUBMITTED | SUBMITTED | PARTIALLY FILLED | FILLED | FAILED
- FINAL DECISION: BUY | SELL | WAIT | REJECTED
"""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_MIN_QUALITY_SCORE = 75
DEFAULT_MIN_RR_RATIO = 1.5
HARD_CIRCUIT_BREAKER_RR = 1.3

_SEVERITY_RANK = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1, "INFO": 0, "NONE": -1}


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _num(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        f = float(val)
        if f != f:  # NaN
            return None
        return f
    except Exception:
        return None


def _fmt_ti_price(price: float, symbol: str = "") -> str:
    qsym = "₹" if str(symbol or "").upper().endswith("INR") else "$"
    p = float(price or 0.0)
    ap = abs(p)
    if 0 < ap < 0.0001:
        return f"{qsym}{p:,.10f}"
    if 0 < ap < 0.01:
        return f"{qsym}{p:,.8f}"
    if 0 < ap < 1.0:
        return f"{qsym}{p:,.6f}"
    return f"{qsym}{p:,.2f}"


def _norm_conf_pct(val: Any) -> Optional[float]:
    f = _num(val)
    if f is None:
        return None
    if 0.0 <= f <= 1.0:
        return round(f * 100.0, 2)
    return round(min(100.0, max(0.0, f)), 2)


# ── 1. Market Regime Detector ─────────────────────────────────────────────────

def detect_market_regime(indicators: Dict[str, Any]) -> Dict[str, Any]:
    """1. Market Regime Detector: TRENDING | RANGING | HIGH_VOLATILITY."""
    rsi = _num(indicators.get("rsi") if indicators.get("rsi") is not None else indicators.get("RSI") or indicators.get("rsi_14"))
    rsi_val = rsi if rsi is not None else 50.0
    volatility = _num(indicators.get("volatility"))
    vol_val = volatility if volatility is not None else 0.03
    sma20 = _num(indicators.get("sma20") if indicators.get("sma20") is not None else indicators.get("sma_20")) or 0.0
    sma50 = _num(indicators.get("sma50") if indicators.get("sma50") is not None else indicators.get("sma_50")) or 0.0
    price = _num(indicators.get("price") if indicators.get("price") is not None else indicators.get("close")) or 0.0
    atr_pct = _num(indicators.get("atr_pct"))

    dist_sma20 = abs(price - sma20) / sma20 if price > 0 and sma20 > 0 else 0.0
    dist_ma_spread = abs(sma20 - sma50) / sma50 if sma20 > 0 and sma50 > 0 else 0.0

    if vol_val > 0.05 or (atr_pct is not None and atr_pct > 3.5) or rsi_val > 78 or rsi_val < 22:
        regime = "HIGH_VOLATILITY"
        confidence = min(96, 80 + int(min(16, max(0.0, vol_val - 0.05) * 200)))
        desc = "Elevated volatility / extreme oscillator readings detected. Rapid swings require tighter risk filters."
    elif dist_sma20 > 0.025 or dist_ma_spread > 0.02:
        regime = "TRENDING"
        direction_hint = "Bullish" if (price >= sma20 and (sma50 == 0 or sma20 >= sma50)) else "Bearish"
        confidence = min(95, 76 + int(min(19, max(dist_sma20, dist_ma_spread) * 300)))
        desc = f"{direction_hint} directional displacement ({dist_sma20 * 100:.2f}% from SMA20). Trend continuation regime active."
    else:
        regime = "RANGING"
        confidence = min(90, 72 + int(max(0.0, (0.025 - dist_sma20) * 600)))
        desc = f"Price oscillating within a tight horizontal range ({dist_sma20 * 100:.2f}% from SMA20). Support/resistance bounds govern entries."

    return {
        "regime": regime,
        "confidence": confidence,
        "description": desc,
        "metrics": {
            "distance_from_sma20_pct": round(dist_sma20 * 100.0, 2),
            "ma_spread_pct": round(dist_ma_spread * 100.0, 2),
            "volatility": round(vol_val, 4),
            "atr_pct": round(atr_pct, 3) if atr_pct is not None else None,
        },
    }


# ── 2. Adaptive Strategy Selector ─────────────────────────────────────────────

def select_strategy_for_regime(regime: str) -> Dict[str, Any]:
    """2. Strategy Selector: Chooses optimal adaptive strategy based on active regime."""
    if regime == "TRENDING":
        return {
            "strategy": "Momentum / Trend Following",
            "type": "TREND",
            "rationale": "Directional move active. Requires EMA/SMA alignment and MACD momentum confirmation.",
        }
    elif regime == "RANGING":
        return {
            "strategy": "Mean Reversion",
            "type": "RANGE",
            "rationale": "Horizontal market active. Favors buying near support/lower band and selling near resistance/upper band.",
        }
    else:
        return {
            "strategy": "Volatility Breakout / Conservative",
            "type": "BREAKOUT",
            "rationale": "High volatility regime. Requires confirmed breakout, volume surge, and strict stop-loss / R:R discipline.",
        }


# ── Structure / Support-Resistance Helper ─────────────────────────────────────

def _compute_structure_levels(indicators: Dict[str, Any], price: float) -> Dict[str, Any]:
    high_24h = _num(indicators.get("high_24h"))
    low_24h = _num(indicators.get("low_24h"))
    bb_upper = _num(indicators.get("bb_upper"))
    bb_lower = _num(indicators.get("bb_lower"))
    vwap = _num(indicators.get("vwap"))

    res_candidates = [x for x in (high_24h, bb_upper) if x is not None and x > 0]
    sup_candidates = [x for x in (low_24h, bb_lower) if x is not None and x > 0]

    resistance = max(res_candidates) if res_candidates else None
    support = min(sup_candidates) if sup_candidates else None

    dist_res_pct = round(((resistance - price) / price) * 100.0, 2) if (resistance and price > 0) else None
    dist_sup_pct = round(((price - support) / price) * 100.0, 2) if (support and price > 0) else None
    near_resistance = dist_res_pct is not None and 0.0 <= dist_res_pct <= 1.2
    near_support = dist_sup_pct is not None and 0.0 <= dist_sup_pct <= 1.2

    vol_ratio = _num(indicators.get("volume_ratio"))
    breakout_up = bool(
        (bb_upper and price > bb_upper) or (high_24h and price >= high_24h * 0.998 and (vol_ratio is None or vol_ratio >= 1.2))
    )
    breakdown_dn = bool(
        (bb_lower and price < bb_lower) or (low_24h and price <= low_24h * 1.002 and (vol_ratio is None or vol_ratio >= 1.2))
    )

    return {
        "support": support,
        "resistance": resistance,
        "vwap": vwap,
        "distance_to_support_pct": dist_sup_pct,
        "distance_to_resistance_pct": dist_res_pct,
        "near_support": near_support,
        "near_resistance": near_resistance,
        "breakout_confirmed_up": breakout_up,
        "breakdown_confirmed_down": breakdown_dn,
    }


# ── 3. Trade Quality Factors (backward-compatible) ───────────────────────────

def evaluate_trade_quality_factors(
    indicators: Dict[str, Any],
    coin_meta: Dict[str, Any],
    signal_dict: Dict[str, Any],
) -> Dict[str, Any]:
    """Multi-factor score derived strictly from live technical & market metrics."""
    rsi = _num(indicators.get("rsi") if indicators.get("rsi") is not None else indicators.get("rsi_14"))
    rsi_val = rsi if rsi is not None else 50.0
    price = _num(indicators.get("price") or indicators.get("close") or coin_meta.get("current_price")) or 0.0
    sma20 = _num(indicators.get("sma20") or indicators.get("sma_20")) or 0.0
    sma50 = _num(indicators.get("sma50") or indicators.get("sma_50")) or 0.0
    ema12 = _num(indicators.get("ema12") or indicators.get("ema_12")) or 0.0
    ema26 = _num(indicators.get("ema26") or indicators.get("ema_26")) or 0.0
    macd_hist = _num(indicators.get("macd_hist")) or 0.0
    vol_ratio = _num(indicators.get("volume_ratio")) or 1.0
    volatility = _num(indicators.get("volatility")) or 0.03
    pct_24h = _num(coin_meta.get("price_change_percentage_24h") or indicators.get("pct_change_24h")) or 0.0
    vol = _num(coin_meta.get("total_volume") or indicators.get("volume_24h")) or 0.0
    vol_est = vol * price if 0 < vol < 1_000_000 and price > 100 else vol

    t_hits = sum([
        price > 0 and sma20 > 0 and price > sma20,
        price > 0 and sma50 > 0 and price > sma50,
        ema12 > 0 and ema26 > 0 and ema12 > ema26,
        macd_hist > 0,
        pct_24h > 0,
    ])
    trend_score = min(95, 32 + int(t_hits * 12.6))

    if 46 <= rsi_val <= 64 and macd_hist >= 0:
        momentum_score = 86
    elif 45 <= rsi_val <= 66:
        momentum_score = 74
    elif 30 <= rsi_val < 45:
        momentum_score = 52
    elif rsi_val < 30:
        momentum_score = 46
    elif rsi_val > 72:
        momentum_score = 32
    else:
        momentum_score = 58

    vol_base = 82 if vol_est > 100_000_000 else (72 if vol_est > 10_000_000 else (62 if vol > 0 else 42))
    vol_bonus = 10 if vol_ratio >= 1.5 else (6 if vol_ratio >= 1.15 else (-6 if vol_ratio < 0.6 else 0))
    volume_score = max(25, min(95, vol_base + vol_bonus))

    if vol_est > 250_000_000:
        liquidity_score = 92
    elif vol_est > 50_000_000:
        liquidity_score = 82
    elif vol_est > 5_000_000:
        liquidity_score = 72
    elif vol > 0:
        liquidity_score = 62
    else:
        liquidity_score = 45
    if volatility > 0.08:
        liquidity_score = max(35, liquidity_score - 12)

    structure_score = 45
    if price > 0 and sma20 > 0 and price > sma20:
        structure_score += 20
    if sma20 > 0 and sma50 > 0 and sma20 > sma50:
        structure_score += 18
    if ema12 > 0 and ema26 > 0 and ema12 > ema26:
        structure_score += 10
    structure_score = min(95, structure_score)

    sentiment_score = 55
    if rsi_val > 50 and pct_24h > 0 and macd_hist > 0:
        sentiment_score = 84
    elif rsi_val > 50 and pct_24h > 0:
        sentiment_score = 74
    elif rsi_val > 72:
        sentiment_score = 40
    elif rsi_val < 30:
        sentiment_score = 42
    elif pct_24h < -3.0:
        sentiment_score = 44

    entry = _num(signal_dict.get("entry_price") or price) or 0.0
    sl = _num(signal_dict.get("stop_loss")) or 0.0
    tp = _num(signal_dict.get("take_profit")) or 0.0
    if entry > 0 and sl > 0 and tp > 0 and abs(entry - sl) > 0:
        rr = abs(tp - entry) / abs(entry - sl)
        if rr >= 2.5:
            rr_score = 94
        elif rr >= 2.0:
            rr_score = 86
        elif rr >= 1.5:
            rr_score = 74
        elif rr >= 1.2:
            rr_score = 52
        else:
            rr_score = 28
    else:
        rr_score = 40

    total_score = int(
        0.20 * trend_score
        + 0.15 * momentum_score
        + 0.15 * volume_score
        + 0.10 * liquidity_score
        + 0.15 * structure_score
        + 0.10 * sentiment_score
        + 0.15 * rr_score
    )

    badge = "🟢 HIGH-QUALITY SETUP" if total_score >= 75 else "🟡 MODERATE SETUP" if total_score >= 50 else "🔴 WEAK SETUP"

    return {
        "score": total_score,
        "badge": badge,
        "disclaimer": f"{total_score}/100 represents model analytical score according to criteria, NOT guaranteed profit probability.",
        "factors": {
            "trend": trend_score,
            "momentum": momentum_score,
            "volume": volume_score,
            "liquidity": liquidity_score,
            "market_structure": structure_score,
            "sentiment": sentiment_score,
            "risk_reward": rr_score,
        },
    }


# ── 4. Risk Engine & Security Guard ───────────────────────────────────────────

def evaluate_risk_engine(
    account_balance: float = 1000.0,
    max_risk_pct: float = 1.0,
    entry_price: Optional[float] = None,
    stop_loss: Optional[float] = None,
    risk_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Risk Engine & Security Guard: Position Sizing, Max Risk, Margin, Exposure & Daily Loss."""
    ctx = risk_context or {}
    bal = float(ctx.get("account_balance", account_balance) or account_balance)
    mrp = float(ctx.get("max_risk_pct", max_risk_pct) or max_risk_pct)
    max_loss_usd = round(bal * (mrp / 100.0), 2)

    proposed_size = float(ctx.get("proposed_size_usd", 100.0) or 100.0)
    proposed_loss_usd = round(proposed_size * 0.02, 2)
    if entry_price and stop_loss and entry_price > 0:
        loss_pct = abs(entry_price - stop_loss) / entry_price
        proposed_loss_usd = round(proposed_size * loss_pct, 2)

    daily_loss_hit = bool(ctx.get("daily_loss_limit_reached", False))
    open_positions = int(ctx.get("open_positions", 0) or 0)
    max_open_positions = int(ctx.get("max_open_positions", 20) or 20)
    exposure_pct = _num(ctx.get("position_exposure_pct"))
    max_exposure_pct = float(ctx.get("max_exposure_pct", 30.0) or 30.0)
    min_required_margin = float(ctx.get("min_required_margin", 10.0) or 10.0)

    reasons: List[str] = []
    if bal < min_required_margin:
        reasons.append(f"Insufficient available margin (${bal:,.2f} < min ${min_required_margin:,.2f}).")
    if proposed_loss_usd > max_loss_usd:
        reasons.append(f"Proposed stop-loss risk ${proposed_loss_usd:,.2f} exceeds max allowed risk ${max_loss_usd:,.2f} ({mrp}% of ${bal:,.2f}).")
    if daily_loss_hit:
        reasons.append("Daily loss limit reached — new entries blocked.")
    if open_positions >= max_open_positions:
        reasons.append(f"Max open positions reached ({open_positions}/{max_open_positions}).")
    if exposure_pct is not None and exposure_pct > max_exposure_pct:
        reasons.append(f"Position exposure {exposure_pct:.1f}% exceeds max {max_exposure_pct:.1f}%.")

    accepted = len(reasons) == 0
    summary_reason = (
        f"Max allowed risk ${max_loss_usd:,.2f} ({mrp}% of ${bal:,.2f}). Proposed risk: ${proposed_loss_usd:,.2f}."
        if accepted
        else " ".join(reasons)
    )

    return {
        "account_balance": round(bal, 2),
        "max_risk_pct": round(mrp, 2),
        "max_loss_usd": max_loss_usd,
        "proposed_size_usd": round(proposed_size, 2),
        "proposed_loss_usd": proposed_loss_usd,
        "open_positions": open_positions,
        "max_open_positions": max_open_positions,
        "daily_loss_limit_reached": daily_loss_hit,
        "position_exposure_pct": exposure_pct,
        "status": "APPROVED" if accepted else "REJECTED",
        "violations": reasons,
        "reason": summary_reason,
    }


def evaluate_risk_execution_check(
    signal_dict: Dict[str, Any],
    account_balance: float = 10000.0,
    risk_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Pre-order Risk Execution Checklist before placing any order."""
    ctx = risk_context or {}
    bal = float(ctx.get("account_balance", account_balance) or account_balance)
    entry = _num(signal_dict.get("entry_price"))
    sl = _num(signal_dict.get("stop_loss"))
    tp = _num(signal_dict.get("take_profit"))
    action = str(signal_dict.get("action") or "HOLD").upper()
    risk_level = str(signal_dict.get("risk_level") or "medium").lower()
    open_pos = int(ctx.get("open_positions", 0) or 0)
    max_pos = int(ctx.get("max_open_positions", 20) or 20)
    daily_loss_hit = bool(ctx.get("daily_loss_limit_reached", False))

    sl_valid = bool(sl is not None and sl > 0)
    if sl_valid and entry and entry > 0:
        if action == "BUY":
            sl_valid = sl < entry
        elif action == "SELL":
            sl_valid = sl > entry

    checks = {
        "max_position_size_ok": open_pos < max_pos,
        "stop_loss_available": sl_valid,
        "take_profit_available": bool(tp is not None and tp > 0),
        "daily_loss_limit_ok": not daily_loss_hit,
        "market_volatility_ok": risk_level != "high",
        "enough_balance_ok": bal > 100.0 if not ctx.get("min_required_margin") else bal >= float(ctx["min_required_margin"]),
    }
    all_passed = all(checks.values())

    return {
        "checks": checks,
        "status": "APPROVED" if all_passed else "BLOCKED",
        "rationale": "All pre-order security checks passed." if all_passed else "Failed one or more pre-order risk execution checks.",
    }


# ── 5. Individual Five-Agent Decision Engine (Enriched) ───────────────────────

def evaluate_five_agents(
    indicators: Dict[str, Any],
    coin_meta: Dict[str, Any],
    signal_dict: Dict[str, Any],
) -> Dict[str, Any]:
    """5 Core AI Agents evaluating distinct market dimensions with passed/failed audit lists."""
    rsi = _num(indicators.get("rsi") if indicators.get("rsi") is not None else indicators.get("RSI") or indicators.get("rsi_14"))
    rsi_val = rsi if rsi is not None else 50.0
    price = _num(indicators.get("price") or indicators.get("close") or coin_meta.get("current_price")) or 0.0
    sma20 = _num(indicators.get("sma20") or indicators.get("sma_20")) or 0.0
    sma50 = _num(indicators.get("sma50") or indicators.get("sma_50")) or 0.0
    ema12 = _num(indicators.get("ema12") or indicators.get("ema_12")) or 0.0
    ema26 = _num(indicators.get("ema26") or indicators.get("ema_26")) or 0.0
    macd_hist = _num(indicators.get("macd_hist")) or 0.0
    volatility = _num(indicators.get("volatility")) or 0.03
    vol_ratio = _num(indicators.get("volume_ratio"))

    vol = _num(coin_meta.get("total_volume") or indicators.get("volume_24h")) or 0.0
    pct_24h = _num(coin_meta.get("price_change_percentage_24h") or indicators.get("pct_change_24h")) or 0.0
    risk_level = str(signal_dict.get("risk_level") or "medium").lower()
    action = str(signal_dict.get("action") or "HOLD").upper()

    entry = _num(signal_dict.get("entry_price") or price) or 100.0
    sl = _num(signal_dict.get("stop_loss")) or (entry * 0.98 if action != "SELL" else entry * 1.02)
    tp = _num(signal_dict.get("take_profit")) or (entry * 1.05 if action != "SELL" else entry * 0.95)
    sym_u = str(coin_meta.get("symbol") or "").upper()
    qsym = "₹" if sym_u.endswith("INR") else "$"

    # A. Trend Agent
    t_passed: List[str] = []
    t_failed: List[str] = []
    trend_signals = 0
    if price > 0 and sma20 > 0:
        if price > sma20:
            trend_signals += 1
            t_passed.append(f"Price above SMA20 ({_fmt_ti_price(price, sym_u)} > {_fmt_ti_price(sma20, sym_u)})")
        else:
            t_failed.append(f"Price below SMA20 ({_fmt_ti_price(price, sym_u)} < {_fmt_ti_price(sma20, sym_u)})")
    if price > 0 and sma50 > 0:
        if price > sma50:
            trend_signals += 1
            t_passed.append(f"Price above SMA50 ({_fmt_ti_price(price, sym_u)} > {_fmt_ti_price(sma50, sym_u)})")
        else:
            t_failed.append(f"Price below SMA50 ({_fmt_ti_price(price, sym_u)} < {_fmt_ti_price(sma50, sym_u)})")
    if ema12 > 0 and ema26 > 0:
        if ema12 > ema26:
            trend_signals += 1
            t_passed.append(f"EMA12 above EMA26 ({_fmt_ti_price(ema12, sym_u)} > {_fmt_ti_price(ema26, sym_u)})")
        else:
            t_failed.append(f"EMA12 below EMA26 ({_fmt_ti_price(ema12, sym_u)} <= {_fmt_ti_price(ema26, sym_u)})")
    if macd_hist > 0:
        trend_signals += 1
        t_passed.append(f"MACD histogram positive ({macd_hist:+.4f})")
    elif indicators.get("macd_hist") is not None:
        t_failed.append(f"MACD histogram non-positive ({macd_hist:+.4f})")
    if pct_24h > 0:
        trend_signals += 1
        t_passed.append(f"24h change positive ({pct_24h:+.2f}%)")
    elif coin_meta.get("price_change_percentage_24h") is not None or indicators.get("pct_change_24h") is not None:
        t_failed.append(f"24h change negative/flat ({pct_24h:+.2f}%)")

    trend_score = min(95, 40 + int(trend_signals / 5 * 55))
    trend_state = "UP" if trend_score >= 70 else "DOWN" if trend_score <= 45 else "NEUTRAL"
    trend_rec = "BUY" if trend_state == "UP" else ("SELL" if trend_state == "DOWN" else "WAIT")
    trend_res = "PASS" if (action == "BUY" and trend_state == "UP") or (action == "SELL" and trend_state == "DOWN") else ("WARN" if trend_state == "NEUTRAL" else "FAIL")
    trend_rationale = f"Price ({_fmt_ti_price(price, sym_u)}) relative to SMA20 ({_fmt_ti_price(sma20, sym_u)}) indicates {trend_state.lower()} momentum ({trend_signals}/5 bullish checks)."

    # B. Liquidity Agent
    vol_usd_estimate = vol * price if vol > 0 and vol < 1_000_000 and price > 100 else vol
    l_passed: List[str] = []
    l_failed: List[str] = []
    if vol_usd_estimate > 500_000_000:
        liquidity_score = 92
        l_passed.append(f"Deep 24h liquidity ({qsym}{vol_usd_estimate:,.0f} > {qsym}500M)")
    elif vol_usd_estimate > 50_000_000:
        liquidity_score = 82
        l_passed.append(f"Strong 24h liquidity ({qsym}{vol_usd_estimate:,.0f} > {qsym}50M)")
    elif vol_usd_estimate > 5_000_000:
        liquidity_score = 72
        l_passed.append(f"Adequate 24h liquidity ({qsym}{vol_usd_estimate:,.0f} > {qsym}5M)")
    elif vol > 0:
        liquidity_score = 65
        l_passed.append(f"Active traded market volume ({qsym}{vol_usd_estimate:,.0f})")
        l_failed.append(f"Liquidity below institutional tier ({qsym}5M)")
    else:
        liquidity_score = 50
        l_failed.append("24h volume feed unavailable or zero")
    liquidity_state = "GOOD" if liquidity_score >= 75 else "FAIR" if liquidity_score >= 60 else "POOR"
    liq_rec = "BUY" if action == "BUY" and liquidity_score >= 65 else ("SELL" if action == "SELL" and liquidity_score >= 65 else "WAIT")
    liq_res = "PASS" if liquidity_score >= 70 else ("WARN" if liquidity_score >= 60 else "FAIL")

    # C. Volume Agent
    v_passed: List[str] = []
    v_failed: List[str] = []
    if vol_usd_estimate > 200_000_000:
        volume_score = 88
        v_passed.append(f"High 24h turnover ({qsym}{vol_usd_estimate:,.0f})")
    elif vol_usd_estimate > 20_000_000:
        volume_score = 78
        v_passed.append(f"Healthy 24h turnover ({qsym}{vol_usd_estimate:,.0f})")
    elif vol_usd_estimate > 2_000_000:
        volume_score = 70
        v_passed.append(f"Moderate 24h turnover ({qsym}{vol_usd_estimate:,.0f})")
    elif vol > 0:
        volume_score = 62
        v_failed.append(f"Below-average dollar turnover ({qsym}{vol_usd_estimate:,.0f})")
    else:
        volume_score = 45
        v_failed.append("No measurable trading volume detected")
    if vol_ratio is not None:
        if vol_ratio >= 1.15:
            v_passed.append(f"Relative volume surge ({vol_ratio:.2f}x 20-bar avg)")
        elif vol_ratio < 0.75:
            volume_score = max(30, volume_score - 10)
            v_failed.append(f"Thin relative volume ({vol_ratio:.2f}x < 0.75x avg)")
        else:
            v_passed.append(f"Normal relative volume ({vol_ratio:.2f}x 20-bar avg)")
    volume_state = "HIGH" if volume_score >= 75 else "NORMAL" if volume_score >= 55 else "LOW"
    vol_rec = action if volume_score >= 65 and action in ("BUY", "SELL") else "WAIT"
    vol_res = "PASS" if volume_score >= 70 else ("WARN" if volume_score >= 55 else "FAIL")

    # D. Sentiment Agent
    s_passed: List[str] = []
    s_failed: List[str] = []
    if rsi_val > 50 and pct_24h > 1.0 and macd_hist > 0:
        sentiment_score = 85
        s_passed.append(f"Bullish confluence: RSI {rsi_val:.1f} > 50, 24h {pct_24h:+.2f}%, MACD+ ")
    elif rsi_val > 50 and pct_24h > 0:
        sentiment_score = 78
        s_passed.append(f"Positive bias: RSI {rsi_val:.1f} > 50 with positive 24h return ({pct_24h:+.2f}%)")
    elif rsi_val < 30:
        sentiment_score = 40
        s_failed.append(f"RSI oversold ({rsi_val:.1f} < 30) — capitulation / weak sentiment")
    elif rsi_val > 70:
        sentiment_score = 42
        s_failed.append(f"RSI overbought ({rsi_val:.1f} > 70) — reversal risk elevated")
    elif rsi_val < 40:
        sentiment_score = 48
        s_failed.append(f"Weak bearish RSI ({rsi_val:.1f} < 40)")
    else:
        sentiment_score = 62
        s_passed.append(f"Balanced RSI zone ({rsi_val:.1f})")
        s_failed.append("No decisive sentiment confluence (>1% 24h + MACD confirmation)")
    sentiment_state = "POSITIVE" if sentiment_score >= 70 else "NEGATIVE" if sentiment_score <= 45 else "NEUTRAL"
    sent_rec = "BUY" if sentiment_state == "POSITIVE" else ("SELL" if sentiment_state == "NEGATIVE" and rsi_val > 70 else "WAIT")
    sent_res = "PASS" if sentiment_score >= 70 else ("WARN" if sentiment_score >= 50 else "FAIL")

    # E. Risk Agent
    risk_pct = round(abs(entry - sl) / entry * 100.0, 2) if entry > 0 else 2.0
    reward_pct = round(abs(tp - entry) / entry * 100.0, 2) if entry > 0 else 5.0
    rr_ratio = round(reward_pct / max(risk_pct, 0.01), 2)
    r_passed: List[str] = []
    r_failed: List[str] = []

    if risk_level == "high":
        r_failed.append("Signal risk level flagged as HIGH")
    else:
        r_passed.append(f"Signal risk level acceptable ({risk_level.upper()})")
    if rr_ratio >= DEFAULT_MIN_RR_RATIO:
        r_passed.append(f"Reward-to-risk ratio meets min (1:{rr_ratio:.2f} >= 1:{DEFAULT_MIN_RR_RATIO:.1f})")
    else:
        r_failed.append(f"Reward-to-risk ratio below min (1:{rr_ratio:.2f} < 1:{DEFAULT_MIN_RR_RATIO:.1f})")
    if volatility > 0.08:
        r_failed.append(f"Extreme volatility ({volatility:.4f} > 0.0800)")
    else:
        r_passed.append(f"Volatility within tolerance ({volatility:.4f} <= 0.0800)")

    if risk_level == "high" or rr_ratio < HARD_CIRCUIT_BREAKER_RR:
        risk_score = 25
    elif volatility > 0.08:
        risk_score = 40
    elif rr_ratio >= 2.5 and risk_level == "low":
        risk_score = 92
    elif rr_ratio >= 2.0:
        risk_score = 85
    elif rr_ratio >= 1.5:
        risk_score = 72
    else:
        risk_score = 45

    risk_state = "LOW_RISK" if risk_score >= 70 else "HIGH_RISK"
    risk_rec = action if (risk_score >= 60 and action in ("BUY", "SELL")) else "REJECT"
    risk_res = "PASS" if risk_score >= 70 else ("WARN" if risk_score >= 50 else "FAIL")

    return {
        "trend": {
            "name": "Trend Agent",
            "score": trend_score,
            "confidence": trend_score,
            "state": trend_state,
            "recommendation": trend_rec,
            "analysis_result": trend_res,
            "caused_rejection": trend_res == "FAIL",
            "question": "Is the asset generally trending UP or DOWN?",
            "rationale": trend_rationale,
            "explanation": trend_rationale,
            "passed_conditions": t_passed,
            "failed_conditions": t_failed,
        },
        "liquidity": {
            "name": "Liquidity Agent",
            "score": liquidity_score,
            "confidence": liquidity_score,
            "state": liquidity_state,
            "recommendation": liq_rec,
            "analysis_result": liq_res,
            "caused_rejection": liq_res == "FAIL",
            "question": "Is there enough order book / dollar volume to enter safely?",
            "rationale": f"24h volume of {qsym}{vol_usd_estimate:,.0f} provides {liquidity_state.lower()} execution depth.",
            "explanation": f"24h volume of {qsym}{vol_usd_estimate:,.0f} provides {liquidity_state.lower()} execution depth.",
            "passed_conditions": l_passed,
            "failed_conditions": l_failed,
        },
        "volume": {
            "name": "Volume Agent",
            "score": volume_score,
            "confidence": volume_score,
            "state": volume_state,
            "recommendation": vol_rec,
            "analysis_result": vol_res,
            "caused_rejection": vol_res == "FAIL",
            "question": "Are traders actively confirming this price move?",
            "rationale": f"Volume activity is rated {volume_state}" + (f" ({vol_ratio:.2f}x 20-bar avg)." if vol_ratio is not None else "."),
            "explanation": f"Volume activity is rated {volume_state}" + (f" ({vol_ratio:.2f}x 20-bar avg)." if vol_ratio is not None else "."),
            "passed_conditions": v_passed,
            "failed_conditions": v_failed,
        },
        "sentiment": {
            "name": "Sentiment Agent",
            "score": sentiment_score,
            "confidence": sentiment_score,
            "state": sentiment_state,
            "recommendation": sent_rec,
            "analysis_result": sent_res,
            "caused_rejection": sent_res == "FAIL",
            "question": "Does momentum/positioning reflect positive or negative bias?",
            "rationale": f"Market momentum (RSI {rsi_val:.1f}, 24h change {pct_24h:+.2f}%) reflects {sentiment_state.lower()} sentiment.",
            "explanation": f"Market momentum (RSI {rsi_val:.1f}, 24h change {pct_24h:+.2f}%) reflects {sentiment_state.lower()} sentiment.",
            "passed_conditions": s_passed,
            "failed_conditions": s_failed,
        },
        "risk": {
            "name": "Risk Agent",
            "score": risk_score,
            "confidence": risk_score,
            "state": risk_state,
            "recommendation": risk_rec,
            "analysis_result": risk_res,
            "caused_rejection": risk_res == "FAIL",
            "question": "Even if trend aligns, is the downside risk acceptable?",
            "entry": entry,
            "stop_loss": sl,
            "target": tp,
            "risk_pct": risk_pct,
            "reward_pct": reward_pct,
            "rr_ratio": rr_ratio,
            "rationale": f"Risk {risk_pct}% vs Reward {reward_pct}% yields R:R 1:{rr_ratio:.2f}.",
            "explanation": f"Risk {risk_pct}% vs Reward {reward_pct}% yields R:R 1:{rr_ratio:.2f} (min required 1:{DEFAULT_MIN_RR_RATIO:.1f}).",
            "passed_conditions": r_passed,
            "failed_conditions": r_failed,
        },
    }


# ── De-Correlated Rejection Score Breakdown ───────────────────────────────────

def build_rejection_score_breakdown(
    indicators: Dict[str, Any],
    coin_meta: Dict[str, Any],
    agents: Dict[str, Any],
    regime_info: Dict[str, Any],
    strategy_info: Dict[str, Any],
    risk_engine_info: Dict[str, Any],
    structure: Dict[str, Any],
    action: str,
    min_required_score: int = DEFAULT_MIN_QUALITY_SCORE,
) -> Dict[str, Any]:
    """De-correlated 6-family scoring breakdown avoiding double-counting correlated indicators."""
    rsi = _num(indicators.get("rsi") if indicators.get("rsi") is not None else indicators.get("rsi_14"))
    rsi_val = rsi if rsi is not None else 50.0
    price = _num(indicators.get("price") or indicators.get("close") or coin_meta.get("current_price")) or 0.0
    bb_upper = _num(indicators.get("bb_upper"))
    bb_lower = _num(indicators.get("bb_lower"))
    macd_hist = _num(indicators.get("macd_hist")) or 0.0
    pct_24h = _num(coin_meta.get("price_change_percentage_24h") or indicators.get("pct_change_24h")) or 0.0
    volatility = _num(indicators.get("volatility")) or 0.03
    sma50 = _num(indicators.get("sma50") or indicators.get("sma_50"))
    vwap = _num(indicators.get("vwap"))

    # 1. Technical (Oscillator / Band Location — no EMA/SMA overlap)
    tech = 62
    if action == "BUY":
        if 45 <= rsi_val <= 65:
            tech = 84
        elif 30 <= rsi_val < 45:
            tech = 68
        elif rsi_val > 70:
            tech = 32
        elif rsi_val < 30:
            tech = 48
        if bb_upper and price >= bb_upper:
            tech = max(25, tech - 18)
        elif bb_lower and price <= bb_lower * 1.01:
            tech = min(92, tech + 10)
    elif action == "SELL":
        if rsi_val >= 65:
            tech = 82
        elif 35 <= rsi_val <= 55:
            tech = 64
        elif rsi_val < 30:
            tech = 32
        if bb_lower and price <= bb_lower:
            tech = max(25, tech - 18)
    else:
        tech = 52 if 40 <= rsi_val <= 60 else 44
    tech_exp = f"Oscillator RSI ({rsi_val:.1f}) and Bollinger Band location — isolated from moving averages to prevent double-counting."

    # 2. Momentum (MACD histogram + 24h slope)
    if action == "BUY":
        mom = 86 if (macd_hist > 0 and pct_24h > 0) else (64 if macd_hist > 0 or pct_24h > 0 else 38)
    elif action == "SELL":
        mom = 86 if (macd_hist < 0 and pct_24h < 0) else (64 if macd_hist < 0 or pct_24h < 0 else 38)
    else:
        mom = 50
    mom_exp = f"Rate-of-change family: MACD hist {macd_hist:+.4f}, 24h delta {pct_24h:+.2f}%."

    # 3. Market Condition (Volatility stability + Regime clarity + VWAP/SMA50 structure)
    mc = 70 if regime_info["regime"] == "TRENDING" else (58 if regime_info["regime"] == "RANGING" else 38)
    if volatility > 0.08:
        mc = max(22, mc - 20)
    elif volatility < 0.045:
        mc = min(92, mc + 10)
    if vwap and price > 0:
        if (action == "BUY" and price >= vwap) or (action == "SELL" and price <= vwap):
            mc = min(95, mc + 8)
        elif action in ("BUY", "SELL"):
            mc = max(25, mc - 8)
    elif sma50 and price > 0 and ((action == "BUY" and price > sma50) or (action == "SELL" and price < sma50)):
        mc = min(95, mc + 6)
    mc_exp = f"Regime {regime_info['regime']} with volatility {volatility:.4f}" + (" and VWAP alignment." if vwap else ".")

    # 4. Volume (Participation + Liquidity — merged into single non-redundant family)
    vol_score = int(round((agents["volume"]["score"] * 0.6) + (agents["liquidity"]["score"] * 0.4)))
    vol_exp = "Blended participation score (60% relative volume surge, 40% 24h liquidity depth) so volume is counted once."

    # 5. Strategy Alignment
    strat_type = strategy_info.get("type", "RANGE")
    if strat_type == "TREND":
        strat_ok = (action == "BUY" and agents["trend"]["state"] == "UP") or (action == "SELL" and agents["trend"]["state"] == "DOWN")
        strat_score = 86 if strat_ok else (52 if agents["trend"]["state"] == "NEUTRAL" else 32)
    elif strat_type == "BREAKOUT":
        br_ok = (action == "BUY" and structure["breakout_confirmed_up"]) or (action == "SELL" and structure["breakdown_confirmed_down"])
        strat_score = 84 if br_ok else 42
    else:  # RANGE / Mean Reversion
        mr_ok = (action == "BUY" and (structure["near_support"] or rsi_val <= 42)) or (action == "SELL" and (structure["near_resistance"] or rsi_val >= 58))
        strat_score = 80 if mr_ok else (56 if action in ("BUY", "SELL") else 46)
    strat_exp = f"Rule match for {strategy_info['strategy']} in {regime_info['regime']} regime."

    # 6. Risk Assessment
    base_risk = int(agents["risk"]["score"])
    if risk_engine_info.get("status") != "APPROVED":
        base_risk = min(base_risk, 35)
    risk_exp = f"R:R 1:{agents['risk']['rr_ratio']:.2f}, Risk Engine: {risk_engine_info.get('status')}."

    weights = [
        ("technical", "Technical (RSI / Bands)", 0.22, tech, 65, tech_exp),
        ("momentum", "Momentum (MACD / 24h)", 0.18, mom, 60, mom_exp),
        ("market_condition", "Market Condition & Regime", 0.18, mc, 60, mc_exp),
        ("volume", "Volume & Liquidity", 0.15, vol_score, 65, vol_exp),
        ("strategy", "Strategy Alignment", 0.12, strat_score, 65, strat_exp),
        ("risk", "Risk & R:R Assessment", 0.15, base_risk, 70, risk_exp),
    ]

    components = []
    final_score_f = 0.0
    for key, label, weight, raw, thr, exp in weights:
        contrib = round(raw * weight, 2)
        final_score_f += contrib
        components.append({
            "key": key,
            "label": label,
            "weight": weight,
            "weight_pct": int(round(weight * 100)),
            "score": int(raw),
            "threshold": thr,
            "passed": raw >= thr,
            "contribution": contrib,
            "explanation": exp,
        })

    final_score = int(round(final_score_f))
    return {
        "components": components,
        "final_score": final_score,
        "required_threshold": int(min_required_score),
        "passes_threshold": final_score >= int(min_required_score),
        "double_count_note": (
            "Correlated indicators are grouped into 6 orthogonal families (Oscillator/Bands, Rate-of-Change, "
            "Volatility/Regime, Blended Volume+Liquidity, Strategy Rules, Risk/R:R) so no signal is double-counted."
        ),
    }


# ── Comprehensive Structured Rejection Rule Engine ────────────────────────────

def evaluate_rejection_conditions(
    *,
    action: str,
    indicators: Dict[str, Any],
    coin_meta: Dict[str, Any],
    signal_dict: Dict[str, Any],
    agents: Dict[str, Any],
    regime_info: Dict[str, Any],
    strategy_info: Dict[str, Any],
    risk_engine_info: Dict[str, Any],
    risk_check: Dict[str, Any],
    score_breakdown: Dict[str, Any],
    composite_score: int,
    structure: Dict[str, Any],
    min_required_score: int = DEFAULT_MIN_QUALITY_SCORE,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Evaluate all applicable real-data conditions across Technical, Market, Strategy, and Risk.

    Returns (failed_conditions, passed_conditions). Only emits a rule when its real input exists.
    """
    passed: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []

    def add(code: str, category: str, title: str, ok: bool, severity: str, actual: str, threshold: str, detail: str, improvement: str, agent: str):
        item = {
            "code": code,
            "category": category,
            "title": title,
            "passed": ok,
            "severity": severity if not ok else "INFO",
            "actual": actual,
            "threshold": threshold,
            "detail": detail,
            "required_improvement": improvement if not ok else "",
            "agent": agent,
        }
        (passed if ok else failed).append(item)

    sym_u = str(coin_meta.get("symbol") or "").upper()
    price = _num(indicators.get("price") or indicators.get("close") or coin_meta.get("current_price")) or 0.0
    rsi = _num(indicators.get("rsi") if indicators.get("rsi") is not None else indicators.get("RSI") or indicators.get("rsi_14"))
    macd_hist = _num(indicators.get("macd_hist"))
    ema12 = _num(indicators.get("ema12") or indicators.get("ema_12"))
    ema26 = _num(indicators.get("ema26") or indicators.get("ema_26"))
    sma20 = _num(indicators.get("sma20") or indicators.get("sma_20"))
    sma50 = _num(indicators.get("sma50") or indicators.get("sma_50"))
    vol_ratio = _num(indicators.get("volume_ratio"))
    volatility = _num(indicators.get("volatility"))
    pct_24h = _num(coin_meta.get("price_change_percentage_24h") or indicators.get("pct_change_24h"))
    vol = _num(coin_meta.get("total_volume") or indicators.get("volume_24h")) or 0.0
    vol_est = vol * price if 0 < vol < 1_000_000 and price > 100 else vol
    rr_ratio = float(agents["risk"]["rr_ratio"])
    risk_level = str(signal_dict.get("risk_level") or "medium").lower()
    risk_score = int(agents["risk"]["score"])
    entry = _num(signal_dict.get("entry_price") or price)
    sl = _num(signal_dict.get("stop_loss"))

    # A. TECHNICAL ANALYSIS
    if rsi is not None:
        if rsi > 70:
            add("RSI_OVERBOUGHT", "TECHNICAL", "RSI Overbought Condition", False, "HIGH",
                f"{rsi:.1f}", "<= 70.0", f"RSI ({rsi:.1f}) is in overbought territory, increasing pullback risk.",
                "Wait for RSI to cool below 65 before considering entry.", "Sentiment Agent")
        elif rsi < 30:
            add("RSI_OVERSOLD", "TECHNICAL", "RSI Oversold Condition", False, "MEDIUM",
                f"{rsi:.1f}", ">= 30.0", f"RSI ({rsi:.1f}) is oversold — breakdown / falling-knife risk active.",
                "Wait for RSI reclaim above 35 with stabilization candle.", "Sentiment Agent")
        elif action == "BUY" and not (40 <= rsi <= 68):
            add("RSI_OUT_OF_BAND", "TECHNICAL", "RSI Outside Optimal BUY Zone", False, "LOW",
                f"{rsi:.1f}", "40.0 - 68.0", f"RSI ({rsi:.1f}) sits outside optimal bullish momentum band.",
                "Wait for RSI to establish cleanly inside 45–65.", "Sentiment Agent")
        else:
            add("RSI_OK", "TECHNICAL", "RSI Band Healthy", True, "INFO",
                f"{rsi:.1f}", "30.0 - 70.0", f"RSI ({rsi:.1f}) is within acceptable non-extreme limits.", "", "Sentiment Agent")

    if macd_hist is not None:
        if action == "BUY":
            ok = macd_hist > 0
            add("MACD_NO_CONFIRMATION", "TECHNICAL", "MACD Bullish Confirmation", ok, "MEDIUM",
                f"{macd_hist:+.4f}", "> 0.0000",
                "MACD histogram is positive confirming upward impulse." if ok else "MACD histogram is negative/flat; bullish momentum is unconfirmed.",
                "Wait for MACD histogram crossover above 0.", "Trend Agent")
        elif action == "SELL":
            ok = macd_hist < 0
            add("MACD_NO_CONFIRMATION", "TECHNICAL", "MACD Bearish Confirmation", ok, "MEDIUM",
                f"{macd_hist:+.4f}", "< 0.0000",
                "MACD histogram is negative confirming downward impulse." if ok else "MACD histogram is positive/flat; bearish pressure is unconfirmed.",
                "Wait for MACD histogram turn below 0.", "Trend Agent")

    if ema12 is not None and ema26 is not None and ema12 > 0 and ema26 > 0:
        bull_ema = ema12 > ema26
        if action == "BUY":
            add("EMA_TREND_DISAGREEMENT", "TECHNICAL", "EMA12/26 Trend Alignment", bull_ema, "MEDIUM",
                f"EMA12 {_fmt_ti_price(ema12, sym_u)} vs EMA26 {_fmt_ti_price(ema26, sym_u)}", "EMA12 > EMA26",
                "Short-term EMA leads long-term EMA (bullish)." if bull_ema else "EMA12 is below EMA26, disagreeing with a BUY direction.",
                "Wait for EMA12 bullish crossover above EMA26.", "Trend Agent")
        elif action == "SELL":
            add("EMA_TREND_DISAGREEMENT", "TECHNICAL", "EMA12/26 Trend Alignment", not bull_ema, "MEDIUM",
                f"EMA12 {_fmt_ti_price(ema12, sym_u)} vs EMA26 {_fmt_ti_price(ema26, sym_u)}", "EMA12 < EMA26",
                "Short-term EMA trails long-term EMA (bearish)." if not bull_ema else "EMA12 is above EMA26, disagreeing with a SELL direction.",
                "Wait for EMA12 bearish cross below EMA26.", "Trend Agent")

    if pct_24h is not None and abs(pct_24h) < 0.4 and action in ("BUY", "SELL"):
        add("WEAK_MOMENTUM", "TECHNICAL", "Weak Price Momentum", False, "LOW",
            f"{pct_24h:+.2f}%", "|Δ24h| >= 0.40%",
            f"24h price velocity ({pct_24h:+.2f}%) is flat, offering limited directional follow-through.",
            "Wait for expansion beyond ±0.40% with volume confirmation.", "Trend Agent")

    if strategy_info["type"] == "BREAKOUT" and action == "BUY" and not structure["breakout_confirmed_up"]:
        add("NO_BREAKOUT_CONFIRMATION", "TECHNICAL", "Missing Breakout Confirmation", False, "MEDIUM",
            _fmt_ti_price(price, sym_u), f"> {_fmt_ti_price(structure['resistance'] or price, sym_u)}",
            "Price has not decisively closed above upper band / 24h resistance with volume.",
            "Wait for candle close above resistance with relative volume >= 1.2x.", "Volume Agent")

    if action == "BUY" and structure["near_resistance"]:
        add("NEAR_RESISTANCE", "TECHNICAL", "Unfavorable Overhead Resistance", False, "MEDIUM",
            f"{structure['distance_to_resistance_pct']:.2f}% below resistance", ">= 1.20% headroom",
            f"Price sits only {structure['distance_to_resistance_pct']:.2f}% below resistance ({_fmt_ti_price(structure['resistance'], sym_u)}).",
            "Wait for either breakout above resistance or pullback toward support.", "Trend Agent")
    elif action == "SELL" and structure["near_support"]:
        add("NEAR_SUPPORT", "TECHNICAL", "Unfavorable Support Floor", False, "MEDIUM",
            f"{structure['distance_to_support_pct']:.2f}% above support", ">= 1.20% room",
            f"Price sits only {structure['distance_to_support_pct']:.2f}% above support ({_fmt_ti_price(structure['support'], sym_u)}).",
            "Wait for breakdown below support or bounce into resistance.", "Trend Agent")

    # B. MARKET CONDITIONS
    if vol_ratio is not None:
        ok = vol_ratio >= 0.75
        add("LOW_TRADING_VOLUME", "MARKET", "Trading Volume Participation", ok, "MEDIUM",
            f"{vol_ratio:.2f}x 20-bar avg", ">= 0.75x",
            f"Relative volume ({vol_ratio:.2f}x) confirms active participation." if ok else f"Insufficient volume ({vol_ratio:.2f}x < 0.75x 20-bar average); breakout/reversal conviction is weak.",
            "Wait for relative volume to rise above 1.0x (ideally >= 1.2x).", "Volume Agent")
    elif vol_est > 0 and vol_est < 2_000_000:
        add("LOW_TRADING_VOLUME", "MARKET", "Dollar Volume Liquidity Floor", False, "MEDIUM",
            f"${vol_est:,.0f}", ">= $2,000,000", "24h market volume is thin, increasing slippage risk.",
            "Prefer higher-liquidity pairs or wait for volume expansion.", "Liquidity Agent")

    if volatility is not None:
        ok = volatility <= 0.05 and risk_level != "high"
        if risk_level == "high" or volatility > 0.08:
            add("EXCESSIVE_VOLATILITY", "MARKET", "Volatility Within Safe Bounds", False, "CRITICAL",
                f"{volatility:.4f} (risk={risk_level})", "<= 0.0500",
                "Extreme volatility / flash move regime detected; stop-out risk is elevated.",
                "Wait for volatility to cool below 0.05 and risk level to normalize.", "Risk Agent")
        elif volatility > 0.05:
            add("EXCESSIVE_VOLATILITY", "MARKET", "Elevated Volatility Warning", False, "HIGH",
                f"{volatility:.4f}", "<= 0.0500",
                "Market volatility is above normal threshold; wider stops would compress R:R.",
                "Wait for volatility compression below 0.05.", "Risk Agent")
        else:
            add("VOLATILITY_OK", "MARKET", "Volatility Stable", ok, "INFO",
                f"{volatility:.4f}", "<= 0.0500", "Market volatility sits inside stable execution bounds.", "", "Risk Agent")

    if regime_info["regime"] == "RANGING":
        if action in ("BUY", "SELL") and not (structure["near_support"] or structure["near_resistance"]):
            add("SIDEWAYS_CHOP", "MARKET", "Sideways Market Conditions", False, "MEDIUM",
                f"RANGING ({regime_info['metrics']['distance_from_sma20_pct']}% from SMA20)", "Near bound or TRENDING",
                "Price is chopping mid-range without clear directional edge.",
                "Wait for clean move to range support/resistance or transition to TRENDING.", "Trend Agent")
    elif regime_info["regime"] == "HIGH_VOLATILITY":
        add("UNFAVORABLE_REGIME", "MARKET", "Unfavorable Market Regime", False, "HIGH",
            "HIGH_VOLATILITY", "TRENDING or calm RANGING",
            "Current regime increases whipsaw probability for standard directional entries.",
            "Wait for regime stabilization before entering.", "Risk Agent")

    if sma20 is not None and sma50 is not None and sma20 > 0 and sma50 > 0:
        if action == "BUY" and price > 0 and ((price > sma20) != (price > sma50)):
            add("UNCLEAR_STRUCTURE", "MARKET", "Mixed Moving Average Structure", False, "LOW",
                "Price straddles SMA20/SMA50", "Aligned above both MAs",
                "Price sits between SMA20 and SMA50, signaling conflicted short/medium structure.",
                "Wait for price to reclaim both SMA20 and SMA50 cleanly.", "Trend Agent")

    # C. STRATEGY CONDITIONS
    strat_comp = next((c for c in score_breakdown["components"] if c["key"] == "strategy"), None)
    if strat_comp and not strat_comp["passed"]:
        add("STRATEGY_MISMATCH", "STRATEGY", "Strategy-Regime Rule Match", False, "MEDIUM",
            f"{strat_comp['score']}/100 ({strategy_info['strategy']})", f">= {strat_comp['threshold']}/100",
            f"Current price action does not satisfy entry criteria for {strategy_info['strategy']}.",
            f"Wait for {strategy_info['strategy']} setup confirmation or a matching regime.", "Trend Agent")
    elif strat_comp:
        add("STRATEGY_MATCH", "STRATEGY", "Strategy-Regime Rule Match", True, "INFO",
            f"{strat_comp['score']}/100", f">= {strat_comp['threshold']}/100",
            f"Signal aligns with {strategy_info['strategy']}.", "", "Trend Agent")

    if action not in ("BUY", "SELL"):
        add("INCOMPLETE_CONFIRMATION", "STRATEGY", "Directional Entry Confirmation", False, "MEDIUM",
            action, "BUY or SELL",
            "AI recommendation is HOLD/WAIT — no directional trigger is currently active.",
            "Wait for an actionable BUY or SELL signal with supporting confluence.", "Trend Agent")
    else:
        add("DIRECTIONAL_TRIGGER", "STRATEGY", "Directional Entry Trigger", True, "INFO",
            action, "BUY or SELL", f"Model issued directional {action} setup.", "", "Trend Agent")

    if composite_score < min_required_score:
        sev = "HIGH" if composite_score < 50 else "MEDIUM"
        add("INSUFFICIENT_SETUP_QUALITY", "STRATEGY", "Trade Quality Threshold", False, sev,
            f"{composite_score}/100", f">= {min_required_score}/100",
            f"Composite Trade Quality Score ({composite_score}/100) falls below minimum required conviction ({min_required_score}/100).",
            f"Wait for quality score to improve by +{min_required_score - composite_score} pts via stronger trend/volume/R:R.", "Trend Agent")
    else:
        add("QUALITY_THRESHOLD_OK", "STRATEGY", "Trade Quality Threshold", True, "INFO",
            f"{composite_score}/100", f">= {min_required_score}/100",
            f"Setup quality score ({composite_score}/100) clears minimum threshold.", "", "Trend Agent")

    # D. RISK MANAGEMENT
    if risk_score < 50 or rr_ratio < HARD_CIRCUIT_BREAKER_RR:
        add("CIRCUIT_BREAKER_TRIPPED", "RISK", "Hard Risk Circuit Breaker", False, "CRITICAL",
            f"Risk Score {risk_score}/100 · R:R 1:{rr_ratio:.2f}", f"Risk >= 50 · R:R >= 1:{HARD_CIRCUIT_BREAKER_RR:.1f}",
            f"Risk Circuit Breaker blocked trade — Risk Score ({risk_score}/100) or R:R (1:{rr_ratio:.2f}) breaches hard safety floor.",
            f"Do not force entry. Require R:R >= 1:{DEFAULT_MIN_RR_RATIO:.1f} and Risk Score >= 60.", "Risk Agent")

    if rr_ratio < DEFAULT_MIN_RR_RATIO:
        add("POOR_RISK_REWARD", "RISK", "Reward-to-Risk Ratio", False, "HIGH",
            f"1:{rr_ratio:.2f}", f">= 1:{DEFAULT_MIN_RR_RATIO:.1f}",
            f"Reward-to-risk ratio (1:{rr_ratio:.2f}) is below minimum required 1:{DEFAULT_MIN_RR_RATIO:.1f}.",
            f"Wait for better entry pullback or wider verified target yielding >= 1:{DEFAULT_MIN_RR_RATIO:.1f}.", "Risk Agent")
    else:
        add("RISK_REWARD_OK", "RISK", "Reward-to-Risk Ratio", True, "INFO",
            f"1:{rr_ratio:.2f}", f">= 1:{DEFAULT_MIN_RR_RATIO:.1f}",
            f"R:R ratio (1:{rr_ratio:.2f}) satisfies minimum risk-reward standard.", "", "Risk Agent")

    sl_valid = bool(sl is not None and sl > 0)
    if sl_valid and entry and entry > 0:
        if action == "BUY":
            sl_valid = sl < entry
        elif action == "SELL":
            sl_valid = sl > entry
    add("INVALID_STOP_LOSS", "RISK", "Stop-Loss Placement Valid", sl_valid, "CRITICAL",
        _fmt_ti_price(sl, sym_u) if sl else "Missing",
        "< entry (BUY) / > entry (SELL)",
        "Stop-loss is placed on the protective side of entry." if sl_valid else "Stop-loss is missing or placed on the invalid side of entry.",
        "Configure a valid protective stop-loss before considering execution.", "Risk Agent")

    if risk_engine_info.get("daily_loss_limit_reached"):
        add("DAILY_LOSS_LIMIT_REACHED", "RISK", "Daily Loss Limit Guard", False, "CRITICAL",
            "Limit reached", "Within daily cap",
            "Daily maximum loss limit reached — automated trading suspended for capital protection.",
            "Wait until next UTC trading day or reset risk review.", "Risk Agent")
    else:
        add("DAILY_LOSS_OK", "RISK", "Daily Loss Limit Guard", True, "INFO",
            "Within limit", "Within daily cap", "Account daily loss guard is clear.", "", "Risk Agent")

    if risk_engine_info["open_positions"] >= risk_engine_info["max_open_positions"]:
        add("POSITION_EXPOSURE_HIGH", "RISK", "Max Open Positions Limit", False, "HIGH",
            f"{risk_engine_info['open_positions']}", f"< {risk_engine_info['max_open_positions']}",
            "Concurrent open positions reached configured maximum.",
            "Close or reduce an existing position before opening a new trade.", "Risk Agent")

    if risk_engine_info["account_balance"] < 10.0:
        add("INSUFFICIENT_MARGIN", "RISK", "Available Capital / Margin", False, "CRITICAL",
            f"${risk_engine_info['account_balance']:,.2f}", ">= $10.00",
            "Available trading capital is below minimum trade requirement.",
            "Allocate/deposit capital into the trading vault before retrying.", "Risk Agent")
    elif risk_engine_info["proposed_loss_usd"] > risk_engine_info["max_loss_usd"]:
        add("MAX_RISK_EXCEEDED", "RISK", "Maximum Risk Per Trade", False, "HIGH",
            f"${risk_engine_info['proposed_loss_usd']:,.2f}", f"<= ${risk_engine_info['max_loss_usd']:,.2f}",
            f"Proposed loss (${risk_engine_info['proposed_loss_usd']:,.2f}) exceeds max risk per trade (${risk_engine_info['max_loss_usd']:,.2f}).",
            "Reduce position size or tighten entry nearer invalidation level.", "Risk Agent")
    else:
        add("MAX_RISK_OK", "RISK", "Maximum Risk Per Trade", True, "INFO",
            f"${risk_engine_info['proposed_loss_usd']:,.2f}", f"<= ${risk_engine_info['max_loss_usd']:,.2f}",
            "Proposed dollar risk fits inside configured max risk per trade.", "", "Risk Agent")

    # Sort failures highest severity first
    failed.sort(key=lambda x: _SEVERITY_RANK.get(x["severity"], 0), reverse=True)
    return failed, passed


# ── Legacy Refusal Strings (backward compatible) ──────────────────────────────

def generate_refusal_reasons(
    trade_score: int,
    rr_ratio: float,
    indicators: Dict[str, Any],
    risk_level: str,
) -> List[str]:
    """Concise string refusal summary (kept for existing callers)."""
    rejections = []
    rsi = float(indicators.get("rsi") or 50.0)
    if rr_ratio < 1.3:
        rejections.append(f"❌ Poor Risk/Reward ratio (1:{rr_ratio:.1f} < min 1:1.5 required)")
    if risk_level == "high":
        rejections.append("❌ Volatility too high (Flash crash / extreme volatility detected)")
    if rsi > 70:
        rejections.append(f"❌ Overbought conditions (RSI {rsi:.1f} near key resistance zone)")
    elif rsi < 30:
        rejections.append(f"❌ Oversold conditions (RSI {rsi:.1f} near support breakdown)")
    if trade_score < 60:
        rejections.append(f"❌ Liquidity / Volume deteriorating (Trade Score {trade_score}/100)")
    if not rejections and trade_score < 75:
        rejections.append(f"⏳ Setup score ({trade_score}/100) below high-conviction threshold (75/100)")
    return rejections


# ── 6. Counterfactual Scenario Engine (4 Parallel Paths) ──────────────────────

def evaluate_counterfactual_engine(
    signal_action: str,
    rr_ratio: float,
    trade_score: int,
    indicators: Optional[Dict[str, Any]] = None,
    signal_dict: Optional[Dict[str, Any]] = None,
    symbol: str = "",
) -> Dict[str, Any]:
    """4-Path Counterfactual Scenario Engine: BUY NOW vs SELL NOW vs WAIT vs DO NOTHING.

    Clearly flagged as estimated scenario projections, NOT actual trading results.
    """
    ind = indicators or {}
    sig = signal_dict or {}
    price = _num(ind.get("price") or ind.get("close") or sig.get("entry_price")) or 0.0
    atr = _num(ind.get("atr_14")) or (price * 0.018 if price > 0 else 0.0)
    risk_dist = atr * 1.2 if atr > 0 else (price * 0.02 if price > 0 else 0.0)
    rew_dist = risk_dist * max(1.0, rr_ratio if rr_ratio > 0 else 1.5)
    buy_sl = round(price - risk_dist, 8) if price > 0 else None
    buy_tp = round(price + rew_dist, 8) if price > 0 else None
    sell_sl = round(price + risk_dist, 8) if price > 0 else None
    sell_tp = round(price - rew_dist, 8) if price > 0 else None
    risk_pct = round((risk_dist / price) * 100.0, 2) if price > 0 else 2.0
    rew_pct = round((rew_dist / price) * 100.0, 2) if price > 0 else round(2.0 * max(1.0, rr_ratio), 2)
    est_rr = round(rew_pct / max(risk_pct, 0.01), 2)
    high_res = _num(ind.get("high_24h") or ind.get("bb_upper"))
    low_sup = _num(ind.get("low_24h") or ind.get("bb_lower"))

    buy_risk_lbl = "HIGH" if (rr_ratio < 1.5 or signal_action == "SELL" or trade_score < 60) else "MEDIUM"
    buy_rew_lbl = "HIGH" if (trade_score >= 75 and signal_action == "BUY") else "MEDIUM"
    sell_risk_lbl = "HIGH" if (rr_ratio < 1.5 or signal_action == "BUY" or trade_score < 60) else "MEDIUM"
    sell_rew_lbl = "HIGH" if (trade_score >= 75 and signal_action == "SELL") else "MEDIUM"

    scenarios = [
        {
            "action": "ENTER BUY NOW",
            "risk": buy_risk_lbl,
            "reward": buy_rew_lbl,
            "estimated_entry": _fmt_ti_price(price, symbol) if price > 0 else "Market price",
            "potential_risk": f"-{risk_pct:.2f}% (SL {_fmt_ti_price(buy_sl, symbol)})" if buy_sl else f"-{risk_pct:.2f}%",
            "potential_reward": f"+{rew_pct:.2f}% (TP {_fmt_ti_price(buy_tp, symbol)})" if buy_tp else f"+{rew_pct:.2f}%",
            "rr_ratio": est_rr,
            "required_confirmation": "None (immediate entry)" if trade_score >= 75 else "Bullish close > EMA20 with MACD+ & R:R >= 1:1.5",
            "reason": (
                "High score and R:R support immediate long entry."
                if (trade_score >= 75 and signal_action == "BUY" and rr_ratio >= 1.8)
                else "Immediate long entry carries elevated adverse-excursion risk before confirmation."
            ),
            "description": "Enter long immediately at current market price (estimated projection).",
            "is_estimated": True,
        },
        {
            "action": "ENTER SELL NOW",
            "risk": sell_risk_lbl,
            "reward": sell_rew_lbl,
            "estimated_entry": _fmt_ti_price(price, symbol) if price > 0 else "Market price",
            "potential_risk": f"-{risk_pct:.2f}% (SL {_fmt_ti_price(sell_sl, symbol)})" if sell_sl else f"-{risk_pct:.2f}%",
            "potential_reward": f"+{rew_pct:.2f}% (TP {_fmt_ti_price(sell_tp, symbol)})" if sell_tp else f"+{rew_pct:.2f}%",
            "rr_ratio": est_rr,
            "required_confirmation": "None (immediate short)" if (trade_score >= 75 and signal_action == "SELL") else "Breakdown < SMA20 with MACD- & volume surge",
            "reason": (
                "Bearish confluence supports immediate short consideration."
                if (trade_score >= 75 and signal_action == "SELL" and rr_ratio >= 1.8)
                else "Shorting without confirmed breakdown exposes trade to mean-reversion squeeze."
            ),
            "description": "Enter short immediately at current market price (estimated projection).",
            "is_estimated": True,
        },
        {
            "action": "WAIT FOR CONFIRMATION",
            "risk": "MEDIUM",
            "reward": "HIGH",
            "estimated_entry": (
                f"Break > {_fmt_ti_price(high_res, symbol)} or pullback to {_fmt_ti_price(low_sup, symbol)}"
                if (high_res and low_sup) else "Confirmed breakout / pullback level"
            ),
            "potential_risk": f"-{round(risk_pct * 0.75, 2):.2f}% (tighter invalidation)",
            "potential_reward": f"+{round(rew_pct * 1.15, 2):.2f}% (confirmed follow-through)",
            "rr_ratio": round(max(1.8, est_rr * 1.25), 2),
            "required_confirmation": "Candle close beyond structure + relative volume >= 1.2x + Trade Quality >= 75",
            "reason": "Filtering out premature entries improves estimated R:R and lowers false-breakout risk.",
            "description": "Hold off until price & indicators satisfy failed strategy conditions.",
            "is_estimated": True,
        },
        {
            "action": "DO NOTHING",
            "risk": "LOW",
            "reward": "NONE",
            "opportunity_cost": "LOW" if trade_score < 60 else "MEDIUM",
            "estimated_entry": "No position (100% cash preserved)",
            "potential_risk": "0.00% capital risk",
            "potential_reward": "0.00% return (preserves capital)",
            "rr_ratio": 0.0,
            "required_confirmation": "N/A — capital preservation mode",
            "reason": "Optimal when risk circuit breakers trip or setup quality sits below threshold.",
            "description": "Stay flat and protect capital until edge clearly improves.",
            "is_estimated": True,
        },
    ]

    if trade_score >= 75 and rr_ratio >= 1.8 and signal_action == "BUY":
        optimal = "ENTER BUY NOW"
        rationale = "High trade quality score and favorable R:R justify considering BUY now (subject to user risk settings)."
    elif trade_score >= 75 and rr_ratio >= 1.8 and signal_action == "SELL":
        optimal = "ENTER SELL NOW"
        rationale = "High trade quality score and favorable bearish R:R justify considering SELL now."
    elif trade_score >= 55:
        optimal = "WAIT FOR CONFIRMATION"
        rationale = "Setup is developing but unconfirmed conditions warrant waiting for cleaner confirmation."
    else:
        optimal = "DO NOTHING"
        rationale = "Low setup quality or elevated risk. Preserving capital is the optimal counterfactual path."

    return {
        "scenarios": scenarios,
        "optimal_decision": optimal,
        "rationale": rationale,
        "is_estimated": True,
        "disclaimer": "Counterfactual scenarios are estimated analytical projections from current ATR/structure, NOT actual trading results.",
    }


# ── 7. Honest Trading Memory Analytics ────────────────────────────────────────

def get_trading_memory_analytics() -> Dict[str, Any]:
    """Return honest empty placeholder when DB history has not been supplied (no fake win rates)."""
    return {
        "data_status": "UNLOADED",
        "regime_performance": [],
        "best_strategy": None,
        "recent_lessons": [],
        "note": "Real regime performance is computed dynamically from your recorded trades and rejection history via /api/ai-decisions/trading-memory.",
    }


# ── 8. Model Disagreement & Uncertainty Gauge ─────────────────────────────────

def evaluate_model_uncertainty(indicators: Dict[str, Any], signal_action: str) -> Dict[str, Any]:
    """Model disagreement across Trend, Momentum, and Volume/Volatility sub-models."""
    rsi = _num(indicators.get("rsi") if indicators.get("rsi") is not None else indicators.get("rsi_14"))
    rsi_val = rsi if rsi is not None else 50.0
    price = _num(indicators.get("price") or indicators.get("close")) or 0.0
    sma20 = _num(indicators.get("sma20") or indicators.get("sma_20")) or price
    sma50 = _num(indicators.get("sma50") or indicators.get("sma_50")) or sma20
    ema12 = _num(indicators.get("ema12") or indicators.get("ema_12")) or price
    ema26 = _num(indicators.get("ema26") or indicators.get("ema_26")) or price
    macd_hist = _num(indicators.get("macd_hist")) or 0.0
    vol_ratio = _num(indicators.get("volume_ratio")) or 1.0
    volatility = _num(indicators.get("volatility")) or 0.03

    trend_bulls = (1 if price > sma20 else 0) + (1 if price > sma50 else 0) + (1 if ema12 > ema26 else 0)
    trend_model = "BUY" if trend_bulls >= 2 else ("SELL" if trend_bulls == 0 else "HOLD")

    if macd_hist > 0 and 45 <= rsi_val <= 68:
        momentum_model = "BUY"
    elif macd_hist < 0 or rsi_val > 72:
        momentum_model = "SELL"
    else:
        momentum_model = "HOLD"

    if rsi_val > 70 or volatility > 0.08:
        sentiment_model = "SELL"
    elif vol_ratio >= 1.15 and price >= sma20:
        sentiment_model = "BUY"
    elif vol_ratio < 0.75 and price < sma20:
        sentiment_model = "SELL"
    else:
        sentiment_model = "HOLD"

    target = signal_action if signal_action in ("BUY", "SELL", "HOLD") else "HOLD"
    votes = [trend_model, momentum_model, sentiment_model]
    agree_count = votes.count(target)

    if agree_count == 3:
        uncertainty = "LOW"
        model_conf = 90
        reason = f"All 3 sub-models (Trend, Momentum, Sentiment) agree on {target}."
    elif agree_count == 2:
        uncertainty = "MEDIUM"
        model_conf = 72
        conflicts = [
            name for name, vote in (("Trend", trend_model), ("Momentum", momentum_model), ("Sentiment", sentiment_model))
            if vote != target
        ]
        reason = f"2 of 3 sub-models agree on {target}; {', '.join(conflicts)} model diverges."
    else:
        uncertainty = "HIGH"
        model_conf = 45
        reason = (
            f"Sub-models disagree (Trend: {trend_model}, Momentum: {momentum_model}, "
            f"Sentiment: {sentiment_model} vs {target})."
        )

    return {
        "trend_model": trend_model,
        "momentum_model": momentum_model,
        "sentiment_model": sentiment_model,
        "uncertainty": uncertainty,
        "model_confidence": model_conf,
        "reason": reason,
    }


# ── Master Orchestrator ───────────────────────────────────────────────────────

def build_full_trade_intelligence(
    signal_dict: Dict[str, Any],
    indicators: Dict[str, Any],
    coin_meta: Dict[str, Any],
    *,
    risk_context: Optional[Dict[str, Any]] = None,
    execution_status: str = "NOT SUBMITTED",
    data_source: str = "live_market_feed",
) -> Dict[str, Any]:
    """Construct the complete 5-Agent Trade Intelligence & Trade Rejection Explanation object."""
    ctx = risk_context or {}
    min_required_score = int(ctx.get("min_required_score", DEFAULT_MIN_QUALITY_SCORE) or DEFAULT_MIN_QUALITY_SCORE)
    action = str(signal_dict.get("action") or "HOLD").upper()
    ai_rec = action if action in ("BUY", "SELL") else "WAIT"
    risk_level = str(signal_dict.get("risk_level") or "medium").lower()
    symbol = str(coin_meta.get("symbol") or "").upper()
    current_price = _num(indicators.get("price") or indicators.get("close") or coin_meta.get("current_price")) or 0.0
    ai_conf_pct = _norm_conf_pct(signal_dict.get("confidence"))

    # 1. Five Agents
    agents = evaluate_five_agents(indicators, coin_meta, signal_dict)
    trend_score = agents["trend"]["score"]
    volume_score = agents["volume"]["score"]
    liquidity_score = agents["liquidity"]["score"]
    sentiment_score = agents["sentiment"]["score"]
    risk_score = agents["risk"]["score"]
    rr_ratio = float(agents["risk"]["rr_ratio"])

    composite_score = int(
        0.25 * trend_score
        + 0.20 * volume_score
        + 0.20 * liquidity_score
        + 0.15 * sentiment_score
        + 0.20 * risk_score
    )

    # 2. Regime, Strategy & Structure
    regime_info = detect_market_regime(indicators)
    strategy_info = select_strategy_for_regime(regime_info["regime"])
    structure = _compute_structure_levels(indicators, current_price)

    # 3. Risk Checks
    risk_check = evaluate_risk_execution_check(signal_dict, risk_context=ctx)
    risk_engine_info = evaluate_risk_engine(
        account_balance=float(ctx.get("account_balance", 1000.0) or 1000.0),
        max_risk_pct=float(ctx.get("max_risk_pct", 1.0) or 1.0),
        entry_price=signal_dict.get("entry_price") or current_price,
        stop_loss=signal_dict.get("stop_loss"),
        risk_context=ctx,
    )

    # 4. De-correlated Score Breakdown
    score_breakdown = build_rejection_score_breakdown(
        indicators, coin_meta, agents, regime_info, strategy_info,
        risk_engine_info, structure, action, min_required_score=min_required_score,
    )

    # 5. Circuit Breaker & Status Separation
    circuit_breaker_tripped = False
    circuit_breaker_reason = None
    if risk_score < 50 or rr_ratio < HARD_CIRCUIT_BREAKER_RR:
        circuit_breaker_tripped = True
        circuit_breaker_reason = (
            f"🚨 RISK CIRCUIT BREAKER: Risk score is {risk_score}/100 and R:R ratio (1:{rr_ratio:.1f}) is poor. "
            f"Even though Trend ({trend_score}/100) and Volume ({volume_score}/100) may be bullish, downside risk is excessive. "
            f"SYSTEM DECISION: NO TRADE."
        )

    failed_conditions, passed_conditions = evaluate_rejection_conditions(
        action=action,
        indicators=indicators,
        coin_meta=coin_meta,
        signal_dict=signal_dict,
        agents=agents,
        regime_info=regime_info,
        strategy_info=strategy_info,
        risk_engine_info=risk_engine_info,
        risk_check=risk_check,
        score_breakdown=score_breakdown,
        composite_score=composite_score,
        structure=structure,
        min_required_score=min_required_score,
    )

    risk_validation = "APPROVED" if (not circuit_breaker_tripped and risk_engine_info["status"] == "APPROVED" and risk_check["checks"].get("stop_loss_available", True)) else "REJECTED"
    strategy_failed_codes = {"STRATEGY_MISMATCH", "INCOMPLETE_CONFIRMATION", "INSUFFICIENT_SETUP_QUALITY"}
    strategy_validation = "FAILED" if any(c["code"] in strategy_failed_codes for c in failed_conditions) else "PASSED"

    # Legacy verdict (preserved strictly for test_5_agents.py & bots) + institutional final_decision
    if circuit_breaker_tripped or risk_validation == "REJECTED":
        verdict = "NO TRADE"
        final_decision = "REJECTED"
        badge = "🔴 NO TRADE — RISK CIRCUIT BREAKER" if circuit_breaker_tripped else "🔴 REJECTED — RISK GUARD"
        if circuit_breaker_reason:
            reason = circuit_breaker_reason
        elif risk_engine_info["status"] != "APPROVED":
            reason = f"🔴 REJECTED: Risk validation failed — {risk_engine_info['reason']}"
        else:
            failed_chk = [k.replace("_", " ") for k, ok in (risk_check.get("checks") or {}).items() if not ok]
            chk_desc = ", ".join(failed_chk) if failed_chk else risk_check.get("rationale", "pre-order check failed")
            reason = f"🔴 REJECTED: Pre-order risk checklist failed ({chk_desc})."
    elif composite_score >= min_required_score and action in ("BUY", "SELL"):
        verdict = "TRADE"
        final_decision = action
        badge = "🟢 TRADE APPROVED — STRONG SETUP"
        reason = f"🟢 TRADE APPROVED: High Quality Setup ({composite_score}/100) with solid 1:{rr_ratio:.1f} R:R ratio."
    elif composite_score >= 50:
        verdict = "WAIT"
        final_decision = "WAIT"
        badge = "🟡 WAIT — MODERATE SETUP"
        reason = f"🟡 WAIT: Trade Quality Score ({composite_score}/100) is below {min_required_score}/100. Waiting for stronger market edge."
    else:
        verdict = "NO TRADE"
        final_decision = "REJECTED"
        badge = "🔴 NO TRADE — WEAK SETUP"
        reason = f"🔴 NO TRADE: Overall setup quality ({composite_score}/100) is insufficient."

    # Mark agents that caused rejection
    rejecting_agent_names: List[str] = []
    failed_agent_set = {c["agent"] for c in failed_conditions if c["severity"] in ("CRITICAL", "HIGH", "MEDIUM")}
    for ag in agents.values():
        if ag["name"] in failed_agent_set or ag["analysis_result"] == "FAIL":
            ag["caused_rejection"] = final_decision in ("REJECTED", "WAIT")
            if ag["caused_rejection"] and ag["name"] not in rejecting_agent_names:
                rejecting_agent_names.append(ag["name"])
        else:
            ag["caused_rejection"] = False

    primary_rejection = failed_conditions[0] if (final_decision in ("REJECTED", "WAIT") and failed_conditions) else None
    secondary_rejections = failed_conditions[1:] if (final_decision in ("REJECTED", "WAIT") and len(failed_conditions) > 1) else []
    required_improvements = []
    seen_imp = set()
    for c in failed_conditions:
        imp = c.get("required_improvement")
        if imp and imp not in seen_imp:
            seen_imp.add(imp)
            required_improvements.append(imp)

    overall_severity = (
        "NONE" if final_decision in ("BUY", "SELL")
        else (primary_rejection["severity"] if primary_rejection else "LOW")
    )

    evaluated_at = _now_iso()
    rejection_analysis = {
        "symbol": symbol,
        "direction": action,
        "current_price": current_price,
        "ai_confidence": ai_conf_pct,
        "trade_quality_score": composite_score,
        "min_required_score": min_required_score,
        "market_regime": regime_info["regime"],
        "selected_strategy": strategy_info["strategy"],
        "risk_assessment": risk_validation,
        "primary_rejection": primary_rejection,
        "secondary_rejections": secondary_rejections,
        "successful_conditions": passed_conditions,
        "failed_conditions": failed_conditions,
        "required_improvements": required_improvements,
        "rejection_severity": overall_severity,
        "rejecting_agents": rejecting_agent_names,
        "final_decision": final_decision,
        "data_source": data_source,
        "evaluated_at": evaluated_at,
        "reevaluate_triggers": {
            "min_quality_score": min_required_score,
            "min_rr_ratio": DEFAULT_MIN_RR_RATIO,
            "max_volatility": 0.05,
            "rsi_band": [30.0, 70.0],
            "min_volume_ratio": 0.75,
        },
    }

    statuses = {
        "ai_recommendation": ai_rec,
        "strategy_validation": strategy_validation,
        "risk_validation": risk_validation,
        "execution_status": execution_status,
        "final_decision": final_decision,
    }

    # 6-Tier Enterprise Decision Output (STRONG BUY | BUY | HOLD | SELL | STRONG SELL | NO TRADE)
    from datetime import timedelta
    exp_dt = datetime.now(tz=timezone.utc) + timedelta(minutes=60)
    if final_decision == "REJECTED" or circuit_breaker_tripped or risk_validation == "REJECTED":
        six_tier = "NO TRADE"
    elif final_decision == "BUY" and composite_score >= 85 and rr_ratio >= 2.0:
        six_tier = "STRONG BUY"
    elif final_decision == "BUY":
        six_tier = "BUY"
    elif final_decision == "SELL" and composite_score >= 85 and rr_ratio >= 2.0:
        six_tier = "STRONG SELL"
    elif final_decision == "SELL":
        six_tier = "SELL"
    else:
        six_tier = "HOLD"

    entry_conditions = [
        f"Strategy: {strategy_info['strategy']} ({regime_info['regime']} regime)",
        f"Min Trade Quality >= {min_required_score}/100 (current: {composite_score}/100)",
        f"Min R:R >= 1:{DEFAULT_MIN_RR_RATIO:.1f} (current: 1:{rr_ratio:.2f})",
    ]
    if indicators.get("adx_14") is not None:
        entry_conditions.append(f"ADX(14): {indicators['adx_14']}")
    if indicators.get("ema_9") is not None and indicators.get("ema_21") is not None:
        entry_conditions.append(f"EMA 9/21: {indicators['ema_9']} / {indicators['ema_21']}")

    signal_envelope = {
        "symbol": symbol,
        "direction": six_tier,
        "strategy_name": strategy_info["strategy"],
        "confidence_score": ai_conf_pct,
        "confidence_note": "Analytical model score — NOT a guaranteed probability of profit.",
        "entry_conditions": entry_conditions,
        "stop_loss": signal_dict.get("stop_loss"),
        "take_profit": signal_dict.get("take_profit"),
        "risk_reward_ratio": rr_ratio,
        "signal_timestamp": evaluated_at,
        "signal_expiration": exp_dt.isoformat(),
    }

    rejection_reasons = generate_refusal_reasons(composite_score, rr_ratio, indicators, risk_level) if verdict != "TRADE" else []
    counterfactual_info = evaluate_counterfactual_engine(action, rr_ratio, composite_score, indicators=indicators, signal_dict=signal_dict, symbol=symbol)
    memory_info = get_trading_memory_analytics()
    uncertainty_info = evaluate_model_uncertainty(indicators, action)

    return {
        "five_agents": agents,
        "rejecting_agents": rejecting_agent_names,
        "signal_envelope": signal_envelope,
        "decision_engine": {
            "trade_score": composite_score,
            "verdict": verdict,
            "final_decision": final_decision,
            "six_tier_decision": six_tier,
            "badge": badge,
            "reason": reason,
            "circuit_breaker_tripped": circuit_breaker_tripped,
            "circuit_breaker_reason": circuit_breaker_reason,
            "signal_action": action,
            "rr_ratio": rr_ratio,
        },
        "statuses": statuses,
        "structure_levels": structure,
        "risk_execution_check": risk_check,
        "risk_engine": risk_engine_info,
        "regime_detector": regime_info,
        "strategy_selector": strategy_info,
        "trade_quality": {
            "score": composite_score,
            "min_required_score": min_required_score,
            "badge": badge,
            "disclaimer": f"{composite_score}/100 represents model analytical score according to criteria, NOT guaranteed profit probability.",
            "factors": {
                "trend": trend_score,
                "volume": volume_score,
                "liquidity": liquidity_score,
                "sentiment": sentiment_score,
                "risk": risk_score,
            },
        },
        "rejection_score_breakdown": score_breakdown,
        "rejection_analysis": rejection_analysis,
        "refusal_reasons": rejection_reasons,
        "counterfactual_engine": counterfactual_info,
        "trading_memory": memory_info,
        "uncertainty_gauge": uncertainty_info,
    }
