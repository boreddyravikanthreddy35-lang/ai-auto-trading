"""Regression tests proving AI Auto Trader strictly obeys user-saved rules:

1. ai_bearish_exit_enabled defaults to False — never sells open positions before user's SL/TP.
2. update_config immediately recalculates stop_loss and take_profit on existing OPEN positions.
3. use_trade_intelligence=False respects quant-only scoring without TI/website veto.
4. min_entry_score (40-95) actually controls BUY qualification instead of being capped at 64/60.
5. _build_user_risk_context prevents hardcoded $1,000 / 1% false rejections.
"""
import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services import ai_trading_engine, trade_intelligence  # noqa: E402
from tests.test_admin_settings_upgrades import _FakeDB  # noqa: E402


def _bullish_indicators(price: float = 100.0):
    return {
        "price": price,
        "close": price,
        "rsi": 52.0,
        "sma_20": 95.0,
        "sma_50": 90.0,
        "ema_12": 99.0,
        "ema_26": 94.0,
        "macd": 1.2,
        "macd_signal": 0.8,
        "macd_hist": 0.4,
        "bb_lower": 92.0,
        "bb_upper": 106.0,
        "volume_ratio": 1.35,
        "volatility": 0.02,
        "atr_pct": 1.8,
        "pct_change_24h": 3.2,
        "volume_24h": 250_000_000.0,
    }


def test_update_config_syncs_open_position_sl_tp():
    db = _FakeDB({
        "ai_trader_configs": [{
            "user_id": "u1",
            "execution_mode": "PAPER",
            "stop_loss_pct": 2.5,
            "take_profit_pct": 5.0,
        }],
        "ai_trader_positions": [{
            "user_id": "u1",
            "mode": "PAPER",
            "symbol": "ETHUSDT",
            "status": "OPEN",
            "quantity": 0.1,
            "average_entry_price": 2000.0,
            "stop_loss": 1950.0,
            "take_profit": 2100.0,
        }],
    })
    cfg = asyncio.run(ai_trading_engine.update_config(db, "u1", {
        "stop_loss_pct": 4.5,
        "take_profit_pct": 8.0,
        "ai_bearish_exit_enabled": False,
    }))
    assert cfg["stop_loss_pct"] == 4.5
    assert cfg["take_profit_pct"] == 8.0
    assert cfg["ai_bearish_exit_enabled"] is False
    pos = db._tables["ai_trader_positions"][0]
    assert pos["stop_loss"] == 1910.0  # 2000 * (1 - 0.045)
    assert pos["take_profit"] == 2160.0  # 2000 * (1 + 0.08)


def test_no_premature_loss_sell_before_user_stop_loss():
    """With default ai_bearish_exit_enabled=False, a -1.5% dip on a 4.5% SL must NOT sell."""
    db = _FakeDB({
        "ai_trader_configs": [{
            "user_id": "u1",
            "status": "ACTIVE",
            "execution_mode": "PAPER",
            "selection_mode": "MANUAL",
            "manual_coins": ["POLUSDT"],
            "stop_loss_pct": 4.5,
            "take_profit_pct": 5.0,
            "trailing_stop_pct": 1.5,
            "min_entry_score": 65,
            "max_open_positions": 1,
            "ai_bearish_exit_enabled": False,
        }],
        "ai_trader_vaults": [{
            "user_id": "u1",
            "mode": "PAPER",
            "allocated_capital_usdt": 100.0,
            "invested_capital_usdt": 50.0,
            "available_balance_usdt": 50.0,
        }],
        "ai_trader_positions": [{
            "id": "p1",
            "user_id": "u1",
            "mode": "PAPER",
            "symbol": "POLUSDT",
            "status": "OPEN",
            "quantity": 100.0,
            "average_entry_price": 1.00,
            "highest_price": 1.00,
            "total_invested_usdt": 50.0,
            "buy_fee_usdt": 0.05,
        }],
    })
    bearish_eval = [{
        "symbol": "POLUSDT",
        "price": 0.985,  # Only -1.5%, far above -4.5% Stop-Loss
        "signal": "SELL",
        "opportunity_score": 32,
        "regime": "RANGING",
        "circuit_breaker_tripped": False,
        "reason": "Website Trade AI Intelligence signal is SELL (79% confidence)",
    }]
    with patch.object(ai_trading_engine, "analyze_and_rank_universe", new=AsyncMock(return_value=bearish_eval)):
        res = asyncio.run(ai_trading_engine.run_trading_cycle(db, "u1", manual_trigger=True))
    assert res["summary"]["sells"] == 0
    assert db._tables["ai_trader_positions"][0]["status"] == "OPEN"

    # Now opt-in ai_bearish_exit_enabled=True -> explicitly allowed to sell early
    db._tables["ai_trader_configs"][0]["ai_bearish_exit_enabled"] = True
    with patch.object(ai_trading_engine, "analyze_and_rank_universe", new=AsyncMock(return_value=bearish_eval)):
        res2 = asyncio.run(ai_trading_engine.run_trading_cycle(db, "u1", manual_trigger=True))
    assert res2["summary"]["sells"] == 1
    assert db._tables["ai_trader_positions"][0]["status"] == "CLOSED"


def test_quant_only_mode_and_min_entry_score_honored():
    import pandas as pd
    ind = _bullish_indicators(100.0)
    # Create minimal dataframe >= 25 rows so compute_indicators returns ind cleanly via mock
    df = pd.DataFrame([{"open": 98, "high": 101, "low": 97, "close": 100, "volume": 1000}] * 30)
    db = _FakeDB({
        "ai_trader_vaults": [{
            "user_id": "u1",
            "mode": "PAPER",
            "allocated_capital_usdt": 852.27,
            "available_balance_usdt": 484.64,
        }],
    })
    cfg_quant_only = {
        "execution_mode": "PAPER",
        "use_trade_intelligence": False,
        "use_llm_signals": False,
        "stop_loss_pct": 25.0,
        "take_profit_pct": 5.0,
        "min_entry_score": 55,
        "max_position_pct": 5.0,
        "max_open_positions": 15,
    }
    # Even if Trade Intelligence returns NO TRADE, use_trade_intelligence=False honors quant-only rule!
    fake_ti = {
        "decision_engine": {"trade_score": 30, "verdict": "NO TRADE", "circuit_breaker_tripped": True},
        "regime_detector": {"regime": "TRENDING"},
        "strategy_selector": {"strategy": "Momentum"},
        "uncertainty_gauge": {"uncertainty": "LOW"},
        "risk_engine": {"status": "APPROVED"},
        "five_agents": {},
    }
    with patch.object(ai_trading_engine.md, "get_klines", new=AsyncMock(return_value=(df, "bybit"))), \
         patch.object(ai_trading_engine, "compute_indicators", return_value=ind), \
         patch.object(ai_trading_engine, "build_full_trade_intelligence", return_value=fake_ti):
        ev = asyncio.run(ai_trading_engine.evaluate_coin_opportunity(
            db, "u1", "PEPEUSDT", cfg_quant_only, meta_map={}, signal_cache={},
        ))
    assert ev["signal"] == "BUY"
    assert ev["opportunity_score"] >= 55

    # Verify custom min_entry_score=50 allows mid-range quant_score (e.g. 60) to emit BUY
    mid_ind = {
        **ind,
        "price": 94.0,
        "close": 94.0,
        "sma_20": 95.0,
        "sma_50": 90.0,
        "ema_12": 90.0,
        "ema_26": 94.0,
        "macd_hist": -0.2,
        "macd": -0.5,
        "macd_signal": -0.3,
        "bb_lower": 90.0,
        "bb_upper": 106.0,
    }
    q = ai_trading_engine._compute_quant_signal("TRXUSDT", mid_ind, {}, 4.5, 5.0, min_entry_score=50)
    assert 50 <= q["quant_score"] < 64
    assert q["proposed_action"] == "BUY"


def test_real_vault_risk_context_prevents_fake_1000_rejection():
    db = _FakeDB({
        "ai_trader_vaults": [{
            "user_id": "u1",
            "mode": "PAPER",
            "allocated_capital_usdt": 852.27,
            "available_balance_usdt": 484.64,
        }],
        "user_settings": [{
            "user_id": "u1",
            "risk_management": {"risk_per_trade_pct": 2.0, "daily_max_loss_pct": 5.0},
        }],
    })
    cfg = {"execution_mode": "PAPER", "max_position_pct": 5.0, "max_open_positions": 15, "min_entry_score": 65}
    ctx = asyncio.run(ai_trading_engine._build_user_risk_context(db, "u1", cfg))
    res = trade_intelligence.evaluate_risk_engine(entry_price=100.0, stop_loss=75.0, risk_context=ctx)
    assert res["status"] == "APPROVED"
    assert res["proposed_loss_usd"] <= res["max_loss_usd"]
