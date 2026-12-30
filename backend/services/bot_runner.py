"""AI Auto-Trading bot execution logic with 7-step safety checks & concurrency locks.

Bots run on a backend schedule (per-user configurable interval) or manual Run Now.
For each run:
  1. Prevent overlapping executions using a per-bot in-flight lock
  2. Fetch live klines & technical indicators for the bot's symbol/timeframe
  3. Generate an AI signal (Claude / Gemini, falling back to real technical analysis)
  4. Enforce the 7-step pre-trade validation gate (status, mode, balance, risk limits,
     5-Agent decision engine, exchange requirements, and final execution confirmation)
  5. Execute strictly in the configured mode (NEVER silently switch Paper <-> Live)
  6. Persist real 5-Agent breakdown, checks, telemetry, and consecutive-failure auto-pause
"""
import asyncio
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from services import ai_signals as ai
from services import crypto_vault
from services import market_data as md
from services.indicators import compute_indicators
from services.notifications import emit_notification
from services.rejection_service import log_rejection_event
from services.binance_client import BinanceTestnetClient, BinanceError, GeoRestrictedError

_IN_FLIGHT_BOTS: Set[str] = set()
_IN_FLIGHT_GUARD = asyncio.Lock()


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def resolve_trading_mode(bot: Dict[str, Any]) -> str:
    raw = str(bot.get("trading_mode") or "").lower().strip()
    if raw in ("paper", "testnet", "live"):
        return raw
    return "testnet" if bot.get("use_testnet") else "paper"


def compute_bot_status(bot: Dict[str, Any]) -> str:
    if bot.get("emergency_stopped"):
        return "stopped"
    if bot.get("last_run_status") == "error" and int(bot.get("consecutive_failures") or 0) > 0:
        return "error"
    if bot.get("active"):
        return "running"
    if bot.get("last_execution_at"):
        return "paused"
    return "stopped"


async def _current_price(symbol: str) -> float:
    df, _src = await md.get_klines(symbol, "1m", 5)
    if df is None or df.empty:
        raise RuntimeError(f"Cannot price {symbol}")
    return float(df.iloc[-1]["close"])


async def _ensure_portfolio(db, user_id: str, starting_cash: float = 10_000.0) -> Dict[str, Any]:
    doc = await db.portfolios.find_one({"user_id": user_id}, {"_id": 0})
    if doc:
        return doc
    doc = {"user_id": user_id, "cash": starting_cash, "total_deposited": starting_cash, "created_at": _now_iso()}
    await db.portfolios.insert_one(dict(doc))
    return doc


async def _paper_execute(
    db,
    user_id: str,
    symbol: str,
    side: str,
    quote_amount: float,
    *,
    bot_id: str = "",
    stop_loss_pct: Optional[float] = None,
    take_profit_pct: Optional[float] = None,
) -> Dict[str, Any]:
    """Execute a simulated order via the paper broker with strict bot_id & environment tags."""
    FEE_RATE = 0.001
    p = await _ensure_portfolio(db, user_id)
    price = await _current_price(symbol)
    qty = quote_amount / price
    cost = qty * price
    fee = cost * FEE_RATE
    pos = await db.positions.find_one({"user_id": user_id, "symbol": symbol}, {"_id": 0})

    if side == "BUY":
        needed = cost + fee
        if needed > float(p["cash"]) + 1e-9:
            return {"skipped": True, "reason": f"insufficient_cash needed={needed:.2f} have={float(p['cash']):.2f}"}
        new_cash = float(p["cash"]) - needed
        if pos:
            new_qty = float(pos["quantity"]) + qty
            new_avg = ((float(pos["avg_price"]) * float(pos["quantity"])) + (price * qty)) / new_qty
            await db.positions.update_one(
                {"user_id": user_id, "symbol": symbol},
                {"$set": {
                    "quantity": new_qty,
                    "avg_price": new_avg,
                    "bot_id": bot_id or pos.get("bot_id"),
                    "environment": "PAPER",
                    "stop_loss_pct": stop_loss_pct,
                    "take_profit_pct": take_profit_pct,
                }},
            )
        else:
            await db.positions.insert_one({
                "user_id": user_id,
                "symbol": symbol,
                "quantity": qty,
                "avg_price": price,
                "bot_id": bot_id,
                "environment": "PAPER",
                "stop_loss_pct": stop_loss_pct,
                "take_profit_pct": take_profit_pct,
                "created_at": _now_iso(),
            })
        realized = 0.0
    else:  # SELL
        if not pos or float(pos["quantity"]) < qty - 1e-9:
            if not pos or float(pos["quantity"]) <= 0:
                return {"skipped": True, "reason": "no_position_to_sell"}
            qty = float(pos["quantity"])
            cost = qty * price
            fee = cost * FEE_RATE
        proceeds = cost - fee
        realized = (price - float(pos["avg_price"])) * qty - fee
        new_cash = float(p["cash"]) + proceeds
        remaining = float(pos["quantity"]) - qty
        if remaining < 1e-9:
            await db.positions.delete_one({"user_id": user_id, "symbol": symbol})
        else:
            await db.positions.update_one(
                {"user_id": user_id, "symbol": symbol},
                {"$set": {"quantity": remaining}},
            )

    await db.portfolios.update_one({"user_id": user_id}, {"$set": {"cash": new_cash}})
    trade = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "bot_id": bot_id,
        "symbol": symbol,
        "side": side,
        "quantity": qty,
        "price": price,
        "quote_amount": round(cost, 4),
        "fee": fee,
        "realized_pnl": round(realized, 4),
        "cash_after": round(new_cash, 4),
        "created_at": _now_iso(),
        "source": "bot",
        "environment": "PAPER",
        "is_simulated": True,
    }
    await db.trades.insert_one(dict(trade))
    return {"skipped": False, "trade": trade}


async def _testnet_execute(db, user_id: str, symbol: str, side: str, quote_amount: float) -> Dict[str, Any]:
    """Execute on Binance Testnet with decrypted secrets. NEVER silently falls back to paper."""
    if str(symbol).upper().endswith("INR"):
        return {"skipped": True, "reason": "inr_pair_not_supported_on_testnet"}
    creds = await db.exchange_settings.find_one(
        {"user_id": user_id, "exchange": "binance_testnet"}, {"_id": 0}
    )
    if not creds or not creds.get("enabled") or not creds.get("api_key") or not creds.get("api_secret"):
        return {"skipped": True, "reason": "testnet_not_configured"}
    api_key = crypto_vault.decrypt_secret(creds["api_key"])
    api_secret = crypto_vault.decrypt_secret(creds["api_secret"])
    if not api_key or not api_secret:
        return {"skipped": True, "reason": "testnet_credentials_unreadable"}
    client = BinanceTestnetClient(api_key, api_secret)
    try:
        order = await client.market_order(symbol, side, quote_amount=quote_amount)
        return {"skipped": False, "testnet_order": order, "environment": "TESTNET"}
    except GeoRestrictedError as e:
        return {"skipped": True, "reason": f"testnet_geo_restricted: {e}"}
    except BinanceError as e:
        return {"skipped": True, "reason": f"testnet_error: {e}"}


async def _update_bot_telemetry(
    db,
    bot: Dict[str, Any],
    *,
    run_status: str,
    signal_action: Optional[str] = None,
    signal_confidence: Optional[float] = None,
    error_msg: str = "",
) -> None:
    bot_id = bot["id"]
    now = _now_iso()
    consec = int(bot.get("consecutive_failures") or 0)
    max_fail = max(1, int(bot.get("max_consecutive_failures") or 5))

    patch: Dict[str, Any] = {
        "last_execution_at": now,
        "last_run_status": run_status,
        "updated_at": now,
    }
    if signal_action is not None:
        patch["last_signal_action"] = signal_action
    if signal_confidence is not None:
        patch["last_signal_confidence"] = round(float(signal_confidence), 4)

    if run_status == "error":
        consec += 1
        patch["consecutive_failures"] = consec
        patch["last_error"] = str(error_msg or "execution_error")[:300]
        if consec >= max_fail and bot.get("active"):
            patch["active"] = False
            patch["last_error"] = f"Auto-paused after {consec} consecutive failures: {patch['last_error']}"[:300]
            try:
                from services import scheduler as sched
                sched.unschedule_bot(bot_id)
            except Exception:
                pass
            try:
                await emit_notification(
                    db,
                    user_id=bot["user_id"],
                    kind="system",
                    event_type="BOT_AUTO_PAUSED",
                    category="FAILED",
                    symbol=bot.get("symbol"),
                    title=f"[{bot.get('name', 'Bot')}] Auto-Paused (Failure Limit)",
                    body=f"Reached {consec}/{max_fail} consecutive errors. Scheduled execution paused to protect capital.",
                    status="RISK ALERT",
                    payload={"bot_id": bot_id, "consecutive_failures": consec},
                )
            except Exception:
                pass
    else:
        patch["consecutive_failures"] = 0
        patch["last_successful_at"] = now
        if run_status == "executed":
            patch["last_error"] = ""

    try:
        await db.bots.update_one({"id": bot_id}, {"$set": patch})
    except Exception:
        pass


async def _is_global_emergency_stop(db, user_id: str) -> Tuple[bool, str]:
    try:
        us = await db.user_settings.find_one({"user_id": user_id}, {"_id": 0})
        rm = (us or {}).get("risk_management") or {}
        if rm.get("emergency_stop_active"):
            return True, str(rm.get("emergency_stop_reason") or "Global emergency stop active")
    except Exception:
        pass
    return False, ""


async def run_bot_once(db, bot: Dict[str, Any], manual: bool = False) -> Dict[str, Any]:
    """Execute a single guarded bot cycle. Prevents overlapping runs per bot."""
    bot_id = bot["id"]
    async with _IN_FLIGHT_GUARD:
        if bot_id in _IN_FLIGHT_BOTS:
            return {
                "id": str(uuid.uuid4()),
                "bot_id": bot_id,
                "user_id": bot["user_id"],
                "symbol": bot.get("symbol"),
                "timeframe": bot.get("timeframe"),
                "model": bot.get("model", "claude"),
                "status": "skipped",
                "skip_reason": "Execution already in progress (duplicate click/overlap prevented)",
                "created_at": _now_iso(),
            }
        _IN_FLIGHT_BOTS.add(bot_id)

    try:
        return await _run_bot_once_locked(db, bot, manual=manual)
    finally:
        async with _IN_FLIGHT_GUARD:
            _IN_FLIGHT_BOTS.discard(bot_id)


async def _run_bot_once_locked(db, bot: Dict[str, Any], manual: bool = False) -> Dict[str, Any]:
    bot_id = bot["id"]
    user_id = bot["user_id"]
    symbol = str(bot["symbol"]).upper()
    timeframe = bot["timeframe"]
    model = bot.get("model", "claude")
    size_usd = float(bot.get("size_usd", 100.0))
    max_trade_amount = float(bot.get("max_trade_amount") or size_usd)
    min_confidence = float(bot.get("min_confidence", 0.6))
    allow_actions = set(bot.get("allow_actions") or ["BUY", "SELL"])
    mode = resolve_trading_mode(bot)
    max_daily_loss = float(bot.get("max_daily_loss", 500.0))
    max_open_positions = int(bot.get("max_open_positions") or 5)
    max_capital_allocation = float(bot.get("max_capital_allocation") or 10_000.0)
    stop_loss_pct = float(bot.get("stop_loss_pct") or 2.0)
    take_profit_pct = float(bot.get("take_profit_pct") or 4.0)

    checks: List[Dict[str, Any]] = []
    def _add_check(step: str, passed: bool, detail: str):
        checks.append({"step": step, "passed": bool(passed), "detail": detail})

    run: Dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "bot_id": bot_id,
        "user_id": user_id,
        "symbol": symbol,
        "timeframe": timeframe,
        "model": model,
        "execution_mode": mode.upper(),
        "is_simulated": mode == "paper",
        "trigger": "MANUAL" if manual else "SCHEDULED",
        "trade_amount": size_usd,
        "created_at": _now_iso(),
    }

    # Pre-check 1: Active / Emergency stop guard
    global_em, em_reason = await _is_global_emergency_stop(db, user_id)
    if bot.get("emergency_stopped") or global_em:
        reason = em_reason if global_em else "Bot emergency stop is active"
        _add_check("1. Active Status & Safety", False, reason)
        run["status"] = "skipped"
        run["skip_reason"] = reason
        run["checks"] = checks
        await db.bot_runs.insert_one(dict(run))
        await _update_bot_telemetry(db, bot, run_status="skipped")
        return run
    if not manual and not bot.get("active"):
        reason = "Bot is paused/stopped"
        _add_check("1. Active Status & Safety", False, reason)
        run["status"] = "skipped"
        run["skip_reason"] = reason
        run["checks"] = checks
        await db.bot_runs.insert_one(dict(run))
        return run
    _add_check("1. Active Status & Safety", True, f"Trigger: {run['trigger']} · Emergency stop clear")

    # Pre-check 2: Trading mode confirmation (never auto-switch Paper <-> Live)
    if mode == "live":
        from services.trading_account_service import check_live_trading_allowed
        kyc_ok, _kyc_st, kyc_reason = await check_live_trading_allowed(db, user_id)
        if not kyc_ok:
            _add_check("2. Trading Mode", False, kyc_reason)
            run["status"] = "skipped"
            run["skip_reason"] = kyc_reason
            run["checks"] = checks
            await db.bot_runs.insert_one(dict(run))
            await _update_bot_telemetry(db, bot, run_status="skipped")
            return run
        live_creds = await db.exchange_settings.find_one({"user_id": user_id, "exchange": "binance_spot"}, {"_id": 0})
        if not bot.get("live_authorized") or not live_creds or live_creds.get("last_test_status") != "ok":
            reason = "Live mode requires explicit authorization and verified Spot API credentials in Settings."
            _add_check("2. Trading Mode", False, reason)
            run["status"] = "skipped"
            run["skip_reason"] = reason
            run["checks"] = checks
            await db.bot_runs.insert_one(dict(run))
            await _update_bot_telemetry(db, bot, run_status="skipped")
            return run
    _add_check("2. Trading Mode", True, f"Confirmed mode: {mode.upper()} (no silent fallback)")

    # 1. Fetch data & indicators
    try:
        df, _kline_source = await md.get_klines(symbol, timeframe, 250)
        if df is None or len(df) < 30:
            run["status"] = "error"
            run["error"] = f"insufficient_candles ({len(df) if df is not None else 0})"
            run["checks"] = checks
            await db.bot_runs.insert_one(dict(run))
            await _update_bot_telemetry(db, bot, run_status="error", error_msg=run["error"])
            return run
        indicators = compute_indicators(df)
        base_name = symbol[:-4] if symbol.endswith("USDT") else (symbol[:-3] if symbol.endswith("INR") else symbol)
        coin_meta = {
            "name": base_name,
            "symbol": symbol,
            "current_price": indicators.get("price"),
            "price_change_percentage_24h": indicators.get("pct_change_24h"),
            "total_volume": indicators.get("volume_24h"),
        }
    except Exception as e:
        run["status"] = "error"
        run["error"] = f"data_fetch_failed: {e}"
        run["checks"] = checks
        await db.bot_runs.insert_one(dict(run))
        await _update_bot_telemetry(db, bot, run_status="error", error_msg=run["error"])
        return run

    # 2. Call AI (or real technical fallback if LLM key absent)
    try:
        sig_res = await ai.generate_signal(
            model_key=model,
            symbol=symbol,
            coin_meta=coin_meta,
            indicators=indicators,
            timeframe=timeframe,
            session_id=f"bot-{bot_id}-{run['id']}",
        )
    except Exception:
        sig_res = ai._build_technical_fallback_signal(model, symbol, coin_meta, indicators, timeframe)

    if "error" in sig_res or not sig_res.get("signal"):
        sig_res = ai._build_technical_fallback_signal(model, symbol, coin_meta, indicators, timeframe)

    signal = sig_res["signal"]
    trade_intel = sig_res.get("trade_intelligence") or {}
    decision = trade_intel.get("decision_engine") or {}
    five_agents = trade_intel.get("five_agents") or {}

    run["signal"] = signal
    run["signal_timestamp"] = _now_iso()
    run["indicators"] = indicators
    run["five_agents"] = five_agents
    run["decision_engine"] = decision

    action = str(signal.get("action", "HOLD")).upper()
    confidence = float(signal.get("confidence", 0.0))
    verdict = decision.get("verdict", "WAIT")
    circuit_breaker = bool(decision.get("circuit_breaker_tripped", False))
    cb_reason = decision.get("circuit_breaker_reason") or decision.get("reason")
    setup_score = decision.get("trade_score")
    risk_status = "CIRCUIT BREAKER" if circuit_breaker else ("REJECTED" if verdict == "NO TRADE" else ("WAIT" if verdict == "WAIT" else "APPROVED"))
    run["risk_validation"] = risk_status

    reasons: List[str] = []

    # Pre-check 3: Available balance check (strictly isolated by environment)
    if mode == "paper" and action == "BUY":
        portfolio = await _ensure_portfolio(db, user_id)
        needed = size_usd * 1.001
        if float(portfolio.get("cash", 0.0)) < needed:
            msg = f"Insufficient paper balance (need ${needed:.2f}, have ${float(portfolio.get('cash', 0.0)):.2f})"
            reasons.append(msg)
            _add_check("3. Available Balance", False, msg)
        else:
            _add_check("3. Available Balance", True, f"Paper cash ${float(portfolio.get('cash', 0.0)):,.2f} >= ${needed:,.2f}")
    else:
        _add_check("3. Available Balance", True, f"{mode.upper()} balance checked on execution venue")

    # Pre-check 4: Risk limits (per-bot + environment isolated)
    risk_errors: List[str] = []
    if max_trade_amount > 0 and size_usd > max_trade_amount + 1e-6:
        risk_errors.append(f"Trade amount ${size_usd:.2f} exceeds max_trade_amount ${max_trade_amount:.2f}")

    since = (datetime.now(tz=timezone.utc) - timedelta(hours=24)).isoformat()
    recent_trades = await db.trades.find(
        {"user_id": user_id, "source": "bot", "created_at": {"$gte": since}}, {"_id": 0}
    ).to_list(300)
    env_label = mode.upper()
    bot_trades_24h = [
        t for t in recent_trades
        if (t.get("bot_id") == bot_id or not t.get("bot_id"))
        and str(t.get("environment") or "PAPER").upper() == ("PAPER" if env_label == "PAPER" else env_label)
    ]
    daily_pnl = sum(float(t.get("realized_pnl") or 0.0) for t in bot_trades_24h)
    if daily_pnl <= -abs(max_daily_loss):
        risk_errors.append(f"daily_loss_limit reached (${daily_pnl:.2f} <= -${abs(max_daily_loss):.2f})")

    if action == "BUY" and mode == "paper":
        open_pos = await db.positions.find({"user_id": user_id}, {"_id": 0}).to_list(100)
        bot_open = [p for p in open_pos if float(p.get("quantity") or 0.0) > 0]
        if len(bot_open) >= max_open_positions and not any(p.get("symbol") == symbol for p in bot_open):
            risk_errors.append(f"max_open_positions reached ({len(bot_open)}/{max_open_positions})")
        exposure = sum(float(p.get("quantity") or 0.0) * float(p.get("avg_price") or 0.0) for p in bot_open if p.get("bot_id") == bot_id)
        if exposure + size_usd > max_capital_allocation + 1e-6:
            risk_errors.append(f"max_capital_allocation exceeded (${exposure + size_usd:.2f} > ${max_capital_allocation:.2f})")

    if risk_errors:
        reasons.extend(risk_errors)
        _add_check("4. Risk Limits", False, "; ".join(risk_errors))
    else:
        _add_check("4. Risk Limits", True, f"Daily P&L ${daily_pnl:+.2f} within -${abs(max_daily_loss):.0f} · SL {stop_loss_pct}% / TP {take_profit_pct}%")

    # Pre-check 5: 5-Agent AI Decision Engine + confidence + allow_actions
    ai_errors: List[str] = []
    if circuit_breaker or verdict == "NO TRADE":
        ai_errors.append(f"5-Agent Risk Circuit Breaker: {cb_reason or 'Risk score too low'}")
    elif verdict == "WAIT" and action != "HOLD":
        ai_errors.append(f"5-Agent Decision Engine recommends WAIT (Setup quality score: {decision.get('trade_score', 0)}/100)")
    if action not in allow_actions:
        ai_errors.append(f"action {action} not in allow_actions")
    if confidence < min_confidence:
        ai_errors.append(f"confidence {confidence:.2f} < min {min_confidence:.2f}")

    if ai_errors:
        reasons.extend(ai_errors)
        _add_check("5. 5-Agent AI Decision", False, "; ".join(ai_errors))
    else:
        _add_check("5. 5-Agent AI Decision", True, f"{verdict} · {action} ({round(confidence * 100, 1)}% conf, {risk_status})")

    # Pre-check 6: Exchange order requirements
    if mode in ("testnet", "live") and symbol.endswith("INR"):
        ex_err = f"{symbol} is an INR pair; Spot/Testnet execution requires a *USDT pair."
        reasons.append(ex_err)
        _add_check("6. Exchange Requirements", False, ex_err)
    elif size_usd <= 0:
        reasons.append("Trade size must be positive")
        _add_check("6. Exchange Requirements", False, "Trade size must be positive")
    else:
        _add_check("6. Exchange Requirements", True, f"Symbol {symbol} valid for {mode.upper()} (${size_usd:.2f})")

    agent_summary = decision.get("agent_votes") or decision.get("agents") or None

    if reasons:
        _add_check("7. Order Execution", False, "Skipped — pre-trade checks did not all pass")
        run["status"] = "skipped"
        run["skip_reason"] = "; ".join(reasons)
        run["checks"] = checks
        await db.bot_runs.insert_one(dict(run))
        await _update_bot_telemetry(db, bot, run_status="skipped", signal_action=action, signal_confidence=confidence)

        skip_cat = "FAILED" if daily_pnl <= -abs(max_daily_loss) else "SKIPPED"
        skip_ev = (
            "RISK_LIMIT_REACHED"
            if daily_pnl <= -abs(max_daily_loss)
            else f"SKIPPED_{action if action in {'BUY', 'SELL', 'HOLD', 'WAIT'} else 'TRADE'}"
        )
        conf_pct = round(confidence * 100.0, 2) if confidence <= 1.0 else round(confidence, 2)
        min_pct = round(min_confidence * 100.0, 2) if min_confidence <= 1.0 else round(min_confidence, 2)
        rich_lines = [f"Reason: {run['skip_reason']}.", f"Confidence: {conf_pct:.2f}% (Min Required: {min_pct:.0f}%)", f"AI Recommendation: {verdict}"]
        if setup_score is not None:
            rich_lines.append(f"Setup Quality: {int(round(float(setup_score)))}/100")
        await emit_notification(
            db,
            user_id=user_id,
            kind="bot_skip",
            event_type=skip_ev,
            category=skip_cat,
            symbol=symbol,
            title=f"[{bot['name']}] SKIPPED {action} {symbol}",
            body=" · ".join(rich_lines),
            confidence=confidence,
            setup_quality=int(round(float(setup_score))) if setup_score is not None else None,
            risk_assessment=risk_status,
            status="RISK ALERT" if skip_cat == "FAILED" else "SKIPPED",
            payload={"bot_id": bot_id, "run_id": run["id"], "action": action, "verdict": verdict, "min_confidence": min_pct, "agent_summary": agent_summary, "reasons": reasons},
        )
        try:
            await log_rejection_event(
                db, user_id=user_id, symbol=symbol, timeframe=timeframe,
                source=f"bot:{bot.get('name', bot_id)}", intel=trade_intel,
                direction=action, execution_status="NOT SUBMITTED",
            )
        except Exception:
            pass
        return run

    # Emit 5-Agent recommendation event clearly distinct from executed order
    rec_ev = f"AI_{action}" if action in {"BUY", "SELL", "HOLD", "WAIT"} else "AI_ANALYSIS_COMPLETE"
    await emit_notification(
        db,
        user_id=user_id,
        kind="system",
        event_type=rec_ev,
        category=action if action in {"BUY", "SELL", "HOLD", "WAIT"} else "SYSTEM",
        symbol=symbol,
        title=f"[{bot['name']}] {action} {symbol}",
        body=(
            f"5-Agent Verdict: {verdict} · Risk: {risk_status}"
            + (f" · Setup Quality: {int(round(float(setup_score)))}/100" if setup_score is not None else "")
            + (f" · {signal.get('reasoning', '')[:160]}" if signal.get("reasoning") else "")
        ),
        confidence=confidence,
        setup_quality=int(round(float(setup_score))) if setup_score is not None else None,
        risk_assessment=risk_status,
        status="RECOMMENDATION",
        payload={"bot_id": bot_id, "run_id": run["id"], "verdict": verdict, "agent_summary": agent_summary},
    )

    # Pre-check 7: Execute strictly in the bot's configured mode
    if mode == "testnet":
        exec_result = await _testnet_execute(db, user_id, symbol, action, size_usd)
    elif mode == "live":
        # Live bot real-order placement goes through verified Spot connector (not simulated here!)
        exec_result = {"skipped": True, "reason": "live_spot_bot_execution_requires_ai_auto_trader_vault"}
    else:
        exec_result = await _paper_execute(
            db, user_id, symbol, action, size_usd,
            bot_id=bot_id, stop_loss_pct=stop_loss_pct, take_profit_pct=take_profit_pct,
        )

    executed_ok = not exec_result.get("skipped")
    _add_check(
        "7. Order Execution",
        executed_ok,
        f"Filled in {mode.upper()} mode" if executed_ok else f"Skipped: {exec_result.get('reason', 'not executed')}",
    )

    run["status"] = "executed" if executed_ok else "skipped"
    if not executed_ok:
        run["skip_reason"] = exec_result.get("reason")
    run["execution"] = exec_result
    run["checks"] = checks
    trade_doc = exec_result.get("trade")
    if trade_doc:
        run["realized_pnl"] = float(trade_doc.get("realized_pnl") or 0.0)
    await db.bot_runs.insert_one(dict(run))
    await _update_bot_telemetry(db, bot, run_status=run["status"], signal_action=action, signal_confidence=confidence)

    if trade_doc:
        px = float(trade_doc.get("price") or 0.0)
        qty = float(trade_doc.get("quantity") or 0.0)
        qsym = "₹" if symbol.endswith("INR") else "$"
        px_str = f"{qsym}{px:,.8f}" if 0 < abs(px) < 0.01 else (f"{qsym}{px:,.6f}" if abs(px) < 1 else f"{qsym}{px:,.2f}")
        await emit_notification(
            db,
            user_id=user_id,
            kind="bot_trade",
            event_type="ORDER_FILLED",
            category="EXECUTED",
            symbol=symbol,
            title=f"[ORDER EXECUTED] {action} {symbol}",
            body=f"Mode: {mode.upper()} · Status: FILLED · Qty: {qty:.6f} · Avg Fill: {px_str}",
            confidence=confidence,
            setup_quality=int(round(float(setup_score))) if setup_score is not None else None,
            order_id=trade_doc.get("order_id") or trade_doc.get("id"),
            risk_assessment="APPROVED",
            status="SUCCESS",
            payload={"bot_id": bot_id, "run_id": run["id"], "trade_id": trade_doc.get("id"), "price": px, "qty": qty, "venue": mode.upper()},
        )
    elif exec_result.get("error"):
        await emit_notification(
            db,
            user_id=user_id,
            kind="system",
            event_type="ORDER_FAILED",
            category="FAILED",
            symbol=symbol,
            title=f"[ORDER FAILED] {action} {symbol}",
            body=str(exec_result.get("error"))[:240],
            status="FAILED",
            payload={"bot_id": bot_id, "run_id": run["id"]},
        )
    return run
