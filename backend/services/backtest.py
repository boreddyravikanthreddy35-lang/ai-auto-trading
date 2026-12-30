"""Institutional-Grade Chronological Strategy Backtesting Engine.

Features:
- 7 Supported Strategies: SMA Crossover, EMA Crossover, RSI Mean Reversion,
  MACD Crossover, Bollinger Bands, Breakout (Donchian), and AI Signal Ensemble.
- Strictly virtual capital simulation (never touches live wallet or exchange APIs).
- Zero look-ahead bias: all indicators & breakout levels evaluated strictly on
  data available up to bar `i` (`.shift(1)` on rolling channels, crossover `i-1 -> i`).
- Realistic execution assumptions: adverse slippage on entry/exit, configurable
  trading fees, intra-bar Stop-Loss / Take-Profit priority (pessimistic SL-first),
  risk-per-trade position sizing, and multi-slot `max_open_positions` support.
- Full cancellation hooks, equity & drawdown series, candlestick markers,
  Sharpe ratio with explicit assumptions, Profit Factor, and CSV/PDF export.
"""
import csv
import io
import math
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from services.indicators import ema, macd, rsi, sma
from services.user_settings_service import _pdf_escape


class BacktestCancelledError(Exception):
    """Raised cleanly when a user cancels an in-flight historical simulation."""


STRATEGY_METADATA: Dict[str, Dict[str, Any]] = {
    "sma_crossover": {
        "name": "SMA Crossover",
        "category": "Trend Following",
        "description": "Enters LONG when Fast SMA crosses above Slow SMA; exits on death cross or risk rules.",
        "params": [
            {"key": "fast", "label": "Fast SMA", "type": "int", "default": 20, "min": 2, "max": 200},
            {"key": "slow", "label": "Slow SMA", "type": "int", "default": 50, "min": 5, "max": 500},
        ],
    },
    "ema_crossover": {
        "name": "EMA Crossover",
        "category": "Trend / Momentum",
        "description": "Faster exponential moving average crossover capturing early trend transitions.",
        "params": [
            {"key": "fast", "label": "Fast EMA", "type": "int", "default": 9, "min": 2, "max": 150},
            {"key": "slow", "label": "Slow EMA", "type": "int", "default": 21, "min": 4, "max": 400},
        ],
    },
    "rsi": {
        "name": "RSI Mean Reversion",
        "category": "Oscillator",
        "description": "Buys when RSI crosses back above Oversold; exits when RSI crosses below Overbought.",
        "params": [
            {"key": "rsi_period", "label": "RSI Period", "type": "int", "default": 14, "min": 2, "max": 60},
            {"key": "oversold", "label": "Oversold", "type": "float", "default": 30.0, "min": 5, "max": 49},
            {"key": "overbought", "label": "Overbought", "type": "float", "default": 70.0, "min": 51, "max": 95},
        ],
    },
    "macd": {
        "name": "MACD Crossover",
        "category": "Momentum",
        "description": "Buys when MACD line crosses above Signal line; exits on bearish cross.",
        "params": [
            {"key": "macd_fast", "label": "MACD Fast", "type": "int", "default": 12, "min": 2, "max": 100},
            {"key": "macd_slow", "label": "MACD Slow", "type": "int", "default": 26, "min": 5, "max": 200},
            {"key": "macd_signal", "label": "Signal Period", "type": "int", "default": 9, "min": 2, "max": 60},
        ],
    },
    "bollinger_bands": {
        "name": "Bollinger Bands Strategy",
        "category": "Volatility / Mean Reversion",
        "description": "Mean reversion (bounce from lower band to upper/mid) or volatility breakout above upper band.",
        "params": [
            {"key": "bb_period", "label": "BB Period", "type": "int", "default": 20, "min": 5, "max": 120},
            {"key": "bb_std", "label": "Std Dev Multiplier", "type": "float", "default": 2.0, "min": 1.0, "max": 4.0},
            {"key": "bb_mode", "label": "Mode", "type": "select", "default": "mean_reversion", "options": ["mean_reversion", "breakout"]},
        ],
    },
    "breakout": {
        "name": "Breakout (Donchian Channel)",
        "category": "Breakout",
        "description": "Buys close breakouts above prior N-bar high; exits below prior M-bar low (strictly shifted to prevent look-ahead).",
        "params": [
            {"key": "breakout_lookback", "label": "Entry High Lookback", "type": "int", "default": 20, "min": 5, "max": 200},
            {"key": "exit_lookback", "label": "Exit Low Lookback", "type": "int", "default": 10, "min": 3, "max": 120},
        ],
    },
    "ai_signal": {
        "name": "AI Signal Ensemble",
        "category": "Quant + 5-Agent Causal Model",
        "description": "Walk-forward 5-factor SignalForge Quant & Trade Intelligence consensus scored strictly causally per bar.",
        "params": [
            {"key": "ai_min_score", "label": "Min Entry Score (45-90)", "type": "int", "default": 65, "min": 45, "max": 90},
            {"key": "ai_exit_score", "label": "Exit Bearish Score (20-55)", "type": "int", "default": 42, "min": 20, "max": 55},
        ],
    },
}


def _bar_periods_per_year(interval: str, market_type: str) -> float:
    iv = str(interval or "1h").lower()
    is_crypto = str(market_type or "crypto_global").startswith("crypto")
    if is_crypto:
        mapping = {
            "1m": 365.25 * 1440,
            "5m": 365.25 * 288,
            "15m": 365.25 * 96,
            "30m": 365.25 * 48,
            "1h": 365.25 * 24,
            "4h": 365.25 * 6,
            "1d": 365.25,
            "1w": 52.14,
        }
    else:
        mapping = {
            "1m": 252.0 * 390,
            "5m": 252.0 * 78,
            "15m": 252.0 * 26,
            "30m": 252.0 * 13,
            "1h": 252.0 * 6.5,
            "4h": 252.0 * 2.0,
            "1d": 252.0,
            "1w": 52.0,
        }
    return float(mapping.get(iv, 252.0))


def _ts_epoch(val: Any) -> int:
    if hasattr(val, "timestamp"):
        return int(val.timestamp())
    return int(pd.Timestamp(val).timestamp())


def _ts_iso(epoch_s: int) -> str:
    return datetime.fromtimestamp(int(epoch_s), tz=timezone.utc).isoformat()


def _compute_causal_ai_scores(df: pd.DataFrame) -> pd.Series:
    """Deterministic causal multi-factor quant ensemble score (0-100) using ONLY bars <= i."""
    close = df["close"].astype(float)
    vol = df["volume"].astype(float).fillna(0.0)

    sma20 = sma(close, 20)
    sma50 = sma(close, 50)
    ema12 = ema(close, 12)
    ema26 = ema(close, 26)
    rsi14 = rsi(close, 14)
    _, _, macd_hist = macd(close, 12, 26, 9)
    avg_vol20 = vol.rolling(20).mean().replace(0, np.nan)
    vol_ratio = (vol / avg_vol20).fillna(1.0)

    score = pd.Series(50.0, index=df.index)
    score += np.where(close > sma20, 14.0, -10.0)
    score += np.where(close > sma50, 12.0, -8.0)
    score += np.where(ema12 > ema26, 12.0, -10.0)
    score += np.where(macd_hist > 0, 10.0, -8.0)
    score += np.where((rsi14 >= 45) & (rsi14 <= 66), 8.0, np.where(rsi14 > 74, -14.0, np.where(rsi14 < 32, -4.0, 0.0)))
    score += np.where(vol_ratio >= 1.2, 6.0, np.where(vol_ratio < 0.6, -4.0, 0.0))
    return score.clip(0.0, 100.0)


def _compute_strategy_signals(
    df: pd.DataFrame,
    strategy: str,
    params: Dict[str, Any],
) -> Tuple[pd.DataFrame, pd.Series, pd.Series, str, Dict[str, Any], Dict[str, List[Dict[str, Any]]]]:
    """Prepare strategy indicators and entry/exit signals with strictly causal lookups."""
    work = df.copy().reset_index(drop=True)
    overlays_cols: Dict[str, str] = {}

    if strategy == "sma_crossover":
        fast = max(2, int(params.get("fast") or 20))
        slow = max(fast + 1, int(params.get("slow") or 50))
        work["ind_fast"] = sma(work["close"], fast)
        work["ind_slow"] = sma(work["close"], slow)
        work = work.dropna(subset=["ind_fast", "ind_slow"]).reset_index(drop=True)
        entry = (work["ind_fast"].shift(1) <= work["ind_slow"].shift(1)) & (work["ind_fast"] > work["ind_slow"])
        exit_ = (work["ind_fast"].shift(1) >= work["ind_slow"].shift(1)) & (work["ind_fast"] < work["ind_slow"])
        overlays_cols = {"sma_20": "ind_fast", "sma_50": "ind_slow"}
        label = "SMA Crossover"
        resolved = {"fast": fast, "slow": slow}

    elif strategy == "ema_crossover":
        fast = max(2, int(params.get("fast") or 9))
        slow = max(fast + 1, int(params.get("slow") or 21))
        work["ind_fast"] = ema(work["close"], fast)
        work["ind_slow"] = ema(work["close"], slow)
        if len(work) > slow:
            work = work.iloc[slow - 1:].reset_index(drop=True)
        entry = (work["ind_fast"].shift(1) <= work["ind_slow"].shift(1)) & (work["ind_fast"] > work["ind_slow"])
        exit_ = (work["ind_fast"].shift(1) >= work["ind_slow"].shift(1)) & (work["ind_fast"] < work["ind_slow"])
        overlays_cols = {"ema_12": "ind_fast", "ema_26": "ind_slow"}
        label = "EMA Crossover"
        resolved = {"fast": fast, "slow": slow}

    elif strategy == "rsi":
        period = max(2, int(params.get("rsi_period") or params.get("period") or 14))
        oversold = float(params.get("oversold") or 30.0)
        overbought = float(params.get("overbought") or 70.0)
        work["rsi_val"] = rsi(work["close"], period)
        work = work.dropna(subset=["rsi_val"]).reset_index(drop=True)
        entry = (work["rsi_val"].shift(1) < oversold) & (work["rsi_val"] >= oversold)
        exit_ = (work["rsi_val"].shift(1) > overbought) & (work["rsi_val"] <= overbought)
        label = "RSI Mean Reversion"
        resolved = {"rsi_period": period, "oversold": oversold, "overbought": overbought}

    elif strategy == "macd":
        fast = max(2, int(params.get("macd_fast") or 12))
        slow = max(fast + 1, int(params.get("macd_slow") or 26))
        sig_p = max(2, int(params.get("macd_signal") or 9))
        m_line, s_line, _ = macd(work["close"], fast=fast, slow=slow, signal=sig_p)
        work["macd"] = m_line
        work["macd_sig"] = s_line
        work = work.iloc[min(len(work) - 1, slow):].reset_index(drop=True)
        entry = (work["macd"].shift(1) <= work["macd_sig"].shift(1)) & (work["macd"] > work["macd_sig"])
        exit_ = (work["macd"].shift(1) >= work["macd_sig"].shift(1)) & (work["macd"] < work["macd_sig"])
        label = "MACD Crossover"
        resolved = {"macd_fast": fast, "macd_slow": slow, "macd_signal": sig_p}

    elif strategy == "bollinger_bands":
        bb_period = max(5, int(params.get("bb_period") or 20))
        bb_std = max(0.5, float(params.get("bb_std") or 2.0))
        bb_mode = str(params.get("bb_mode") or "mean_reversion").lower()
        mid = sma(work["close"], bb_period)
        std = work["close"].rolling(bb_period).std()
        work["bb_mid"] = mid
        work["bb_upper"] = mid + bb_std * std
        work["bb_lower"] = mid - bb_std * std
        work = work.dropna(subset=["bb_mid", "bb_upper", "bb_lower"]).reset_index(drop=True)
        if bb_mode == "breakout":
            entry = (work["close"].shift(1) <= work["bb_upper"].shift(1)) & (work["close"] > work["bb_upper"])
            exit_ = (work["close"].shift(1) >= work["bb_mid"].shift(1)) & (work["close"] < work["bb_mid"])
        else:
            entry = (work["close"].shift(1) < work["bb_lower"].shift(1)) & (work["close"] >= work["bb_lower"])
            exit_ = (work["close"].shift(1) <= work["bb_upper"].shift(1)) & (work["close"] > work["bb_upper"])
        overlays_cols = {"bb_upper": "bb_upper", "bb_mid": "bb_mid", "bb_lower": "bb_lower"}
        label = f"Bollinger Bands ({'Breakout' if bb_mode == 'breakout' else 'Mean Reversion'})"
        resolved = {"bb_period": bb_period, "bb_std": bb_std, "bb_mode": bb_mode}

    elif strategy == "breakout":
        lookback = max(5, int(params.get("breakout_lookback") or 20))
        exit_lb = max(3, int(params.get("exit_lookback") or 10))
        # Shift by 1 bar so breakouts strictly compare current bar against prior history (no look-ahead)
        work["prior_high"] = work["high"].rolling(lookback).max().shift(1)
        work["prior_low"] = work["low"].rolling(exit_lb).min().shift(1)
        work = work.dropna(subset=["prior_high", "prior_low"]).reset_index(drop=True)
        entry = (work["close"] > work["prior_high"]) & (work["close"].shift(1) <= work["prior_high"].shift(1))
        exit_ = (work["close"] < work["prior_low"])
        overlays_cols = {"bb_upper": "prior_high", "bb_lower": "prior_low"}
        label = "Breakout (Donchian Channel)"
        resolved = {"breakout_lookback": lookback, "exit_lookback": exit_lb}

    elif strategy == "ai_signal":
        min_sc = max(45, min(90, int(params.get("ai_min_score") or 65)))
        exit_sc = max(20, min(55, int(params.get("ai_exit_score") or 42)))
        work["ai_score"] = _compute_causal_ai_scores(work)
        work["sma_20"] = sma(work["close"], 20)
        work["sma_50"] = sma(work["close"], 50)
        work = work.dropna(subset=["sma_50"]).reset_index(drop=True)
        entry = (work["ai_score"] >= min_sc) & (work["ai_score"].shift(1) < min_sc)
        exit_ = (work["ai_score"] <= exit_sc)
        overlays_cols = {"sma_20": "sma_20", "sma_50": "sma_50"}
        label = "AI Signal Ensemble"
        resolved = {"ai_min_score": min_sc, "ai_exit_score": exit_sc, "model": "Causal 5-Agent Quant Ensemble"}

    else:
        raise ValueError(f"Unsupported strategy '{strategy}'")

    entry = entry.fillna(False).astype(bool)
    exit_ = exit_.fillna(False).astype(bool)

    overlays: Dict[str, List[Dict[str, Any]]] = {}
    if len(work) > 0:
        times = [_ts_epoch(t) for t in work["open_time"]]
        for out_key, col_name in overlays_cols.items():
            vals = work[col_name].tolist()
            overlays[out_key] = [
                {"time": t, "value": round(float(v), 6)}
                for t, v in zip(times, vals)
                if pd.notna(v)
            ]

    return work, entry, exit_, label, resolved, overlays


def run_backtest_simulation(
    df: pd.DataFrame,
    strategy: str = "sma_crossover",
    *,
    symbol: str = "BTCUSDT",
    interval: str = "1h",
    market_type: str = "crypto_global",
    currency: str = "USD",
    initial_cash: float = 10000.0,
    fee_rate: float = 0.001,
    slippage_pct: float = 0.05,
    position_size_pct: float = 100.0,
    stop_loss_pct: float = 0.0,
    take_profit_pct: float = 0.0,
    risk_per_trade_pct: float = 0.0,
    max_open_positions: int = 1,
    params: Optional[Dict[str, Any]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> Dict[str, Any]:
    """Chronological zero-lookahead historical portfolio simulation."""
    if df is None or len(df) < 10:
        raise ValueError("Insufficient historical candles for strategy evaluation")

    work, entry_sig, exit_sig, strat_label, resolved_params, overlays = _compute_strategy_signals(
        df, strategy, params or {}
    )
    if len(work) < 2:
        raise ValueError("Not enough candles remaining after indicator warmup period. Increase date range or candle count.")

    slip_rate = max(0.0, float(slippage_pct or 0.0)) / 100.0
    fee_r = max(0.0, float(fee_rate or 0.0))
    pos_pct = max(1.0, min(100.0, float(position_size_pct or 100.0)))
    sl_pct = max(0.0, float(stop_loss_pct or 0.0))
    tp_pct = max(0.0, float(take_profit_pct or 0.0))
    risk_pct = max(0.0, float(risk_per_trade_pct or 0.0))
    max_pos = max(1, min(15, int(max_open_positions or 1)))

    cash = float(initial_cash)
    open_lots: List[Dict[str, Any]] = []
    trades_legs: List[Dict[str, Any]] = []
    round_trips: List[Dict[str, Any]] = []
    markers: List[Dict[str, Any]] = []
    equity_curve: List[Dict[str, Any]] = []
    candles_out: List[Dict[str, Any]] = []

    peak_equity = cash
    max_drawdown_pct = 0.0
    total_fees = 0.0
    total_slippage_cost = 0.0
    trade_seq = 0

    for i in range(len(work)):
        if cancel_check and (i % 200 == 0) and cancel_check():
            raise BacktestCancelledError("Backtest cancelled during execution")

        cur = work.iloc[i]
        t_ep = _ts_epoch(cur["open_time"])
        o = float(cur["open"])
        h = float(cur["high"])
        lo = float(cur["low"])
        c = float(cur["close"])
        v = float(cur["volume"])
        candles_out.append({"time": t_ep, "open": o, "high": h, "low": lo, "close": c, "volume": v})

        exited_this_bar = False
        # 1. Process exits chronologically (SL/TP checked against bar range conservatively: SL checked first)
        if i > 0 and open_lots:
            sig_exit_now = bool(exit_sig.iloc[i])
            remaining_lots: List[Dict[str, Any]] = []
            for lot in open_lots:
                raw_exit = None
                exit_reason = None
                if lot["sl_price"] > 0 and lo <= lot["sl_price"]:
                    raw_exit = lot["sl_price"]
                    exit_reason = f"STOP_LOSS (-{sl_pct:.1f}%)"
                elif lot["tp_price"] > 0 and h >= lot["tp_price"]:
                    raw_exit = lot["tp_price"]
                    exit_reason = f"TAKE_PROFIT (+{tp_pct:.1f}%)"
                elif sig_exit_now:
                    raw_exit = c
                    exit_reason = "STRATEGY_SIGNAL"

                if raw_exit is not None:
                    exited_this_bar = True
                    exit_fill = raw_exit * (1.0 - slip_rate)
                    slip_cost_exit = (raw_exit - exit_fill) * lot["qty"]
                    gross_proceeds = lot["qty"] * exit_fill
                    exit_fee = gross_proceeds * fee_r
                    net_proceeds = gross_proceeds - exit_fee
                    cash += net_proceeds

                    cost_basis_incl_entry_fee = lot["notional_spent"]
                    pnl = net_proceeds - cost_basis_incl_entry_fee
                    ret_pct_trade = (pnl / cost_basis_incl_entry_fee * 100.0) if cost_basis_incl_entry_fee > 0 else 0.0
                    total_fees += exit_fee
                    total_slippage_cost += slip_cost_exit

                    trades_legs.append({
                        "trade_id": lot["trade_id"],
                        "symbol": symbol,
                        "side": "SELL",
                        "time": t_ep,
                        "price": round(exit_fill, 6),
                        "qty": round(lot["qty"], 8),
                        "fee": round(exit_fee, 4),
                        "pnl": round(pnl, 4),
                        "reason": exit_reason,
                    })
                    round_trips.append({
                        "trade_id": lot["trade_id"],
                        "symbol": symbol,
                        "direction": "LONG",
                        "entry_time": lot["entry_time"],
                        "exit_time": t_ep,
                        "entry_timestamp": _ts_iso(lot["entry_time"]),
                        "exit_timestamp": _ts_iso(t_ep),
                        "entry_price": round(lot["entry_price"], 6),
                        "exit_price": round(exit_fill, 6),
                        "qty": round(lot["qty"], 8),
                        "fees": round(lot["entry_fee"] + exit_fee, 4),
                        "slippage_cost": round(lot["entry_slip"] + slip_cost_exit, 4),
                        "pnl": round(pnl, 4),
                        "return_pct": round(ret_pct_trade, 2),
                        "exit_reason": exit_reason,
                        "status": "CLOSED",
                    })
                    markers.append({
                        "time": t_ep,
                        "position": "aboveBar",
                        "color": "#ef4444" if pnl < 0 else "#22d3ee",
                        "shape": "arrowDown",
                        "text": f"SELL ({pnl:+.2f})",
                    })
                else:
                    remaining_lots.append(lot)
            open_lots = remaining_lots

        # 2. Process entries cleanly (only after bar 0 and when not exited same bar)
        if i > 0 and not exited_this_bar and bool(entry_sig.iloc[i]) and len(open_lots) < max_pos and cash > 1.0:
            cur_equity = cash + sum(l["qty"] * c for l in open_lots)
            effective_slot_pct = (pos_pct / max_pos) if (max_pos > 1 and pos_pct >= 99.9) else pos_pct
            target_cash = min(cash, cur_equity * (effective_slot_pct / 100.0))

            # Institutional risk-per-trade sizing when both risk_per_trade_pct & stop_loss_pct are set
            if risk_pct > 0 and sl_pct > 0:
                risk_dollars = cur_equity * (risk_pct / 100.0)
                max_risk_notional = risk_dollars / (sl_pct / 100.0)
                target_cash = min(target_cash, max_risk_notional)

            if target_cash >= 1.0:
                trade_seq += 1
                tid = f"BT-{trade_seq:04d}"
                entry_fill = c * (1.0 + slip_rate)
                entry_fee = target_cash * fee_r
                qty = (target_cash - entry_fee) / entry_fill
                entry_slip = (entry_fill - c) * qty
                cash -= target_cash
                total_fees += entry_fee
                total_slippage_cost += entry_slip

                sl_px = round(entry_fill * (1.0 - sl_pct / 100.0), 8) if sl_pct > 0 else 0.0
                tp_px = round(entry_fill * (1.0 + tp_pct / 100.0), 8) if tp_pct > 0 else 0.0
                open_lots.append({
                    "trade_id": tid,
                    "entry_time": t_ep,
                    "entry_price": entry_fill,
                    "qty": qty,
                    "notional_spent": target_cash,
                    "entry_fee": entry_fee,
                    "entry_slip": entry_slip,
                    "sl_price": sl_px,
                    "tp_price": tp_px,
                })
                trades_legs.append({
                    "trade_id": tid,
                    "symbol": symbol,
                    "side": "BUY",
                    "time": t_ep,
                    "price": round(entry_fill, 6),
                    "qty": round(qty, 8),
                    "fee": round(entry_fee, 4),
                    "pnl": None,
                    "reason": strat_label,
                })
                markers.append({
                    "time": t_ep,
                    "position": "belowBar",
                    "color": "#22c55e",
                    "shape": "arrowUp",
                    "text": "BUY",
                })

        # 3. Mark portfolio to market and record equity + drawdown point
        equity = cash + sum(l["qty"] * c for l in open_lots)
        if equity > peak_equity:
            peak_equity = equity
        dd_pct = ((peak_equity - equity) / peak_equity * 100.0) if peak_equity > 0 else 0.0
        if dd_pct > max_drawdown_pct:
            max_drawdown_pct = dd_pct
        equity_curve.append({
            "time": t_ep,
            "equity": round(equity, 2),
            "drawdown_pct": round(-dd_pct, 3),
            "price": round(c, 6),
        })

    # Include any still-open positions cleanly in trade_history summary without closing cash artificially
    last_price = float(work.iloc[-1]["close"])
    last_time = _ts_epoch(work.iloc[-1]["open_time"])
    for lot in open_lots:
        mtm_val = lot["qty"] * last_price
        unreal = mtm_val - lot["notional_spent"]
        round_trips.append({
            "trade_id": lot["trade_id"],
            "symbol": symbol,
            "direction": "LONG",
            "entry_time": lot["entry_time"],
            "exit_time": last_time,
            "entry_timestamp": _ts_iso(lot["entry_time"]),
            "exit_timestamp": _ts_iso(last_time),
            "entry_price": round(lot["entry_price"], 6),
            "exit_price": round(last_price, 6),
            "qty": round(lot["qty"], 8),
            "fees": round(lot["entry_fee"], 4),
            "slippage_cost": round(lot["entry_slip"], 4),
            "pnl": round(unreal, 4),
            "return_pct": round((unreal / lot["notional_spent"] * 100.0) if lot["notional_spent"] > 0 else 0.0, 2),
            "exit_reason": "OPEN_AT_END",
            "status": "OPEN",
        })

    ending_equity = cash + sum(l["qty"] * last_price for l in open_lots)
    net_pnl = ending_equity - float(initial_cash)
    total_return_pct = (net_pnl / initial_cash * 100.0) if initial_cash > 0 else 0.0

    closed_trades = [t for t in round_trips if t["status"] == "CLOSED"]
    wins = [t for t in closed_trades if float(t["pnl"]) > 0]
    losses = [t for t in closed_trades if float(t["pnl"]) <= 0]
    win_rate = (len(wins) / len(closed_trades) * 100.0) if closed_trades else 0.0
    gross_profit = sum(float(t["pnl"]) for t in wins)
    gross_loss = abs(sum(float(t["pnl"]) for t in losses))
    profit_factor = round(gross_profit / gross_loss, 3) if gross_loss > 1e-9 else None
    profit_factor_display = (
        f"{profit_factor:.2f}" if profit_factor is not None
        else ("Infinite (0 losses)" if gross_profit > 0 else "0.00")
    )
    avg_win = (gross_profit / len(wins)) if wins else 0.0
    avg_loss = -(gross_loss / len(losses)) if losses else 0.0
    avg_trade_pnl = (sum(float(t["pnl"]) for t in closed_trades) / len(closed_trades)) if closed_trades else 0.0

    # Sharpe ratio calculation with explicit documented assumptions
    eq_vals = np.array([row["equity"] for row in equity_curve], dtype=float)
    periods_per_yr = _bar_periods_per_year(interval, market_type)
    sharpe_ratio = 0.0
    if len(eq_vals) >= 3:
        prev = eq_vals[:-1]
        valid = prev > 0
        bar_rets = np.where(valid, (eq_vals[1:] - prev) / np.where(valid, prev, 1.0), 0.0)
        std_r = float(np.std(bar_rets, ddof=1))
        if std_r > 1e-12:
            sharpe_ratio = round(float(np.mean(bar_rets) / std_r * math.sqrt(periods_per_yr)), 3)

    metrics = {
        "currency": currency,
        "initial_cash": round(initial_cash, 2),
        "ending_equity": round(ending_equity, 2),
        "return_pct": round(total_return_pct, 3),
        "total_return_pct": round(total_return_pct, 3),
        "total_pnl": round(net_pnl, 2),
        "net_profit_loss": round(net_pnl, 2),
        "realized_pnl": round(sum(float(t["pnl"]) for t in closed_trades), 2),
        "num_trades": len(closed_trades),
        "total_trades": len(closed_trades),
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "open_positions_at_end": len(open_lots),
        "win_rate_pct": round(win_rate, 2),
        "avg_win": round(avg_win, 4),
        "avg_loss": round(avg_loss, 4),
        "avg_trade_pnl": round(avg_trade_pnl, 4),
        "profit_factor": profit_factor,
        "profit_factor_display": profit_factor_display,
        "sharpe_ratio": sharpe_ratio,
        "sharpe_assumptions": f"Risk-free rate = 0%, bar equity returns annualized by {periods_per_yr:,.0f} periods/yr ({interval}, {market_type}).",
        "max_drawdown_pct": round(max_drawdown_pct, 3),
        "total_fees": round(total_fees, 4),
        "total_slippage_cost": round(total_slippage_cost, 4),
        "execution_assumptions": (
            f"Virtual simulation only. Fills on bar close with {slippage_pct:.2f}% adverse slippage and "
            f"{fee_r * 100:.2f}% fee per leg; intra-bar Stop-Loss checked conservatively before Take-Profit; zero look-ahead."
        ),
    }

    return {
        "strategy": strat_label,
        "strategy_key": strategy,
        "params": resolved_params,
        "metrics": metrics,
        "equity_curve": equity_curve,
        "candles": candles_out,
        "markers": markers,
        "overlays": overlays,
        "trades": trades_legs,
        "trade_history": round_trips,
        "is_virtual_simulation": True,
    }


# ── Backwards-Compatible Named Strategy Entry Points ──────────────────────────

def run_sma_crossover(df: pd.DataFrame, fast: int = 20, slow: int = 50, initial_cash: float = 10000.0, fee_rate: float = 0.001, **kw) -> Dict[str, Any]:
    return run_backtest_simulation(df, "sma_crossover", initial_cash=initial_cash, fee_rate=fee_rate, params={"fast": fast, "slow": slow}, **kw)


def run_ema_crossover(df: pd.DataFrame, fast: int = 9, slow: int = 21, initial_cash: float = 10000.0, fee_rate: float = 0.001, **kw) -> Dict[str, Any]:
    return run_backtest_simulation(df, "ema_crossover", initial_cash=initial_cash, fee_rate=fee_rate, params={"fast": fast, "slow": slow}, **kw)


def run_rsi_strategy(df: pd.DataFrame, period: int = 14, oversold: float = 30.0, overbought: float = 70.0, initial_cash: float = 10000.0, fee_rate: float = 0.001, **kw) -> Dict[str, Any]:
    return run_backtest_simulation(df, "rsi", initial_cash=initial_cash, fee_rate=fee_rate, params={"rsi_period": period, "oversold": oversold, "overbought": overbought}, **kw)


def run_macd_strategy(df: pd.DataFrame, fast: int = 12, slow: int = 26, signal: int = 9, initial_cash: float = 10000.0, fee_rate: float = 0.001, **kw) -> Dict[str, Any]:
    return run_backtest_simulation(df, "macd", initial_cash=initial_cash, fee_rate=fee_rate, params={"macd_fast": fast, "macd_slow": slow, "macd_signal": signal}, **kw)


def run_bollinger_strategy(df: pd.DataFrame, bb_period: int = 20, bb_std: float = 2.0, bb_mode: str = "mean_reversion", initial_cash: float = 10000.0, fee_rate: float = 0.001, **kw) -> Dict[str, Any]:
    return run_backtest_simulation(df, "bollinger_bands", initial_cash=initial_cash, fee_rate=fee_rate, params={"bb_period": bb_period, "bb_std": bb_std, "bb_mode": bb_mode}, **kw)


def run_breakout_strategy(df: pd.DataFrame, breakout_lookback: int = 20, exit_lookback: int = 10, initial_cash: float = 10000.0, fee_rate: float = 0.001, **kw) -> Dict[str, Any]:
    return run_backtest_simulation(df, "breakout", initial_cash=initial_cash, fee_rate=fee_rate, params={"breakout_lookback": breakout_lookback, "exit_lookback": exit_lookback}, **kw)


def run_ai_signal_strategy(df: pd.DataFrame, ai_min_score: int = 65, ai_exit_score: int = 42, initial_cash: float = 10000.0, fee_rate: float = 0.001, **kw) -> Dict[str, Any]:
    return run_backtest_simulation(df, "ai_signal", initial_cash=initial_cash, fee_rate=fee_rate, params={"ai_min_score": ai_min_score, "ai_exit_score": ai_exit_score}, **kw)


STRATEGIES = {
    "sma_crossover": run_sma_crossover,
    "ema_crossover": run_ema_crossover,
    "rsi": run_rsi_strategy,
    "macd": run_macd_strategy,
    "bollinger_bands": run_bollinger_strategy,
    "breakout": run_breakout_strategy,
    "ai_signal": run_ai_signal_strategy,
}


# ── CSV & PDF Export Renderers ────────────────────────────────────────────────

def render_backtest_csv(run_doc: Dict[str, Any]) -> str:
    """Export backtest performance summary and chronological trade history as CSV."""
    res = run_doc.get("result") or {}
    m = res.get("metrics") or {}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["SignalForge Strategy Backtest Report (Virtual Simulation Only)"])
    w.writerow(["Run ID", run_doc.get("id", ""), "Symbol", run_doc.get("symbol", ""), "Timeframe", run_doc.get("interval", "")])
    w.writerow(["Strategy", res.get("strategy", run_doc.get("strategy", "")), "Market Type", run_doc.get("market_type", ""), "Data Source", run_doc.get("kline_source", "")])
    w.writerow(["Initial Capital", m.get("initial_cash", 0), "Final Balance", m.get("ending_equity", 0), "Currency", m.get("currency", "USD")])
    w.writerow(["Return %", m.get("total_return_pct", 0), "Net PnL", m.get("net_profit_loss", 0), "Win Rate %", m.get("win_rate_pct", 0)])
    w.writerow(["Max Drawdown %", m.get("max_drawdown_pct", 0), "Profit Factor", m.get("profit_factor_display", "0"), "Sharpe Ratio", m.get("sharpe_ratio", 0)])
    w.writerow(["Disclaimer", "Historical performance does not guarantee future results."])
    w.writerow([])
    w.writerow(["Trade ID", "Symbol", "Direction", "Entry Time", "Exit Time", "Entry Price", "Exit Price", "Qty", "Fees", "Slippage", "PnL", "Return %", "Exit Reason", "Status"])
    for t in res.get("trade_history") or []:
        w.writerow([
            t.get("trade_id", ""),
            t.get("symbol", run_doc.get("symbol", "")),
            t.get("direction", "LONG"),
            t.get("entry_timestamp", ""),
            t.get("exit_timestamp", ""),
            t.get("entry_price", 0),
            t.get("exit_price", 0),
            t.get("qty", 0),
            t.get("fees", 0),
            t.get("slippage_cost", 0),
            t.get("pnl", 0),
            t.get("return_pct", 0),
            t.get("exit_reason", ""),
            t.get("status", ""),
        ])
    return buf.getvalue()


def render_backtest_pdf(run_doc: Dict[str, Any]) -> bytes:
    """Export clean PDF 1.4 summary + trade log without external binary dependencies."""
    res = run_doc.get("result") or {}
    m = res.get("metrics") or {}
    curr = "INR" if str(m.get("currency") or "USD").upper() == "INR" else "USD"
    sym_ch = "Rs." if curr == "INR" else "$"
    lines = [
        "SignalForge - Strategy Backtesting Performance Report",
        f"Symbol: {run_doc.get('symbol', '')}  |  TF: {run_doc.get('interval', '')}  |  Strategy: {res.get('strategy', '')}",
        f"Source: {run_doc.get('kline_source', '')}  |  Run: {str(run_doc.get('created_at', ''))[:19].replace('T', ' ')} UTC",
        "-" * 74,
        f"Initial Capital: {sym_ch}{float(m.get('initial_cash') or 0):,.2f}    Final Balance: {sym_ch}{float(m.get('ending_equity') or 0):,.2f}",
        f"Total Return: {float(m.get('total_return_pct') or 0):+.2f}%    Net PnL: {sym_ch}{float(m.get('net_profit_loss') or 0):+,.2f}",
        f"Win Rate: {m.get('win_rate_pct', 0)}% ({m.get('winning_trades', 0)}W / {m.get('losing_trades', 0)}L / {m.get('total_trades', 0)} total)",
        f"Max Drawdown: -{m.get('max_drawdown_pct', 0)}%    Profit Factor: {m.get('profit_factor_display', '0')}    Sharpe: {m.get('sharpe_ratio', 0)}",
        f"Fees: {sym_ch}{float(m.get('total_fees') or 0):,.4f}    Slippage: {sym_ch}{float(m.get('total_slippage_cost') or 0):,.4f}",
        "Disclaimer: Virtual simulation only; historical results do not guarantee future returns.",
        "-" * 74,
        "ID       Entry Date   Exit Date    EntryPx      ExitPx       PnL         Reason",
    ]
    for t in (res.get("trade_history") or [])[:30]:
        lines.append(
            f"{str(t.get('trade_id', ''))[:8].ljust(8)} "
            f"{str(t.get('entry_timestamp', ''))[:10]}   "
            f"{str(t.get('exit_timestamp', ''))[:10]}   "
            f"{float(t.get('entry_price') or 0):>10,.2f}   "
            f"{float(t.get('exit_price') or 0):>10,.2f}   "
            f"{float(t.get('pnl') or 0):>+9,.2f}   "
            f"{str(t.get('exit_reason', ''))[:14]}"
        )
    content_ops = ["BT", "/F1 9 Tf", "36 762 Td", "14 TL"]
    for idx, line in enumerate(lines):
        esc = _pdf_escape(line)
        if idx == 0:
            content_ops.append(f"/F1 12 Tf ({esc}) Tj /F1 9 Tf")
        else:
            content_ops.append(f"T* ({esc}) Tj")
    content_ops.append("ET")
    stream = "\n".join(content_ops).encode("latin-1", "replace")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Courier >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(pdf)
