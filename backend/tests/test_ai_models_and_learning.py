"""Tests for Multi-Model AI Signals, INR Unit-Mismatch Guard & Walk-Forward Calibration."""
import asyncio
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from server import app
from services import ai_signals as ai
from services import signal_learning as sl


def _make_df(n: int = 180, start: float = 100.0, drift: float = 0.0025) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    rets = drift + rng.normal(0, 0.01, size=n)
    close = start * np.cumprod(1.0 + rets)
    high = close * (1.0 + np.abs(rng.normal(0, 0.004, size=n)))
    low = close * (1.0 - np.abs(rng.normal(0, 0.004, size=n)))
    opn = np.roll(close, 1)
    opn[0] = start
    vol = rng.uniform(1000.0, 5000.0, size=n)
    return pd.DataFrame({"open": opn, "high": high, "low": low, "close": close, "volume": vol})


def test_inr_unit_mismatch_guard_and_detailed_reasons():
    """USD coin_meta price (68.53) must NEVER corrupt INR indicator comparisons (~₹6,030)."""
    inr_ind = {
        "price": 6030.0,
        "close": 6030.0,
        "sma20": 5964.48,
        "sma50": 5890.0,
        "ema12": 6010.0,
        "ema26": 5950.0,
        "macd_hist": 18.5,
        "bb_upper": 6200.0,
        "bb_lower": 5750.0,
        "vwap": 5980.0,
        "rsi": 60.5,
        "adx_14": 26.0,
        "plus_di": 28.0,
        "minus_di": 15.0,
        "volume_ratio": 1.35,
        "atr_pct": 1.9,
        "volatility": 0.03,
        "pct_change_24h": 2.4,
    }
    buggy_meta = {"symbol": "SOLINR", "current_price": 68.53, "total_volume": 200_000_000}
    res = ai._build_technical_fallback_signal("quant_ml", "SOLINR", buggy_meta, inr_ind, "1h")
    sig = res["signal"]
    assert res["model_mode"] == "CALIBRATED_QUANT_ML"
    # Entry MUST be ₹6,030 — NEVER $68.53!
    assert abs(sig["entry_price"] - 6030.0) < 1.0
    assert "68.53" not in sig["reasoning"]
    assert "₹6,030" in sig["reasoning"]
    assert len(sig["reasons_to_buy"]) >= 2
    assert len(sig["reasons_to_hold"]) >= 1
    assert len(sig["reasons_to_sell"]) >= 1
    assert len(sig["invalidation_triggers"]) >= 2
    assert sig["trade_plan"]["tp1"] and sig["trade_plan"]["tp2"]
    assert sig["detailed_explanation"]


def test_walk_forward_ml_calibration_and_consensus():
    df = _make_df(200)
    ml = sl.fit_walk_forward_model(df, horizon=5)
    assert ml["status"] == "CALIBRATED"
    assert ml["train_samples"] > 50 and ml["oos_samples"] >= 8
    assert 0.0 <= ml["oos_accuracy"] <= 100.0
    assert abs((ml["prob_up"] + ml["prob_down"]) - 1.0) < 0.01
    assert len(ml["top_drivers"]) >= 3

    cs = ai.build_consensus_summary([
        {"model_mode": "LIVE_LLM", "signal": {"action": "BUY", "confidence": 0.78}},
        {"model_mode": "LIVE_LLM", "signal": {"action": "SELL", "confidence": 0.65}},
        {"model_mode": "CALIBRATED_QUANT_ML", "signal": {"action": "BUY", "confidence": 0.70}},
    ])
    assert cs["winning_action"] == "BUY"
    assert cs["has_disagreement"] is True
    assert cs["votes"] == {"BUY": 2, "HOLD": 0, "SELL": 1}


def test_models_catalog_and_calibration_endpoints():
    client = TestClient(app)
    m = client.get("/api/ai/models")
    assert m.status_code == 200, m.text
    keys = {row["key"] for row in m.json()["models"]}
    for required in ("consensus", "both", "gemini", "gemini_flash", "gemini_next", "gemma_quant", "quant_ml", "claude", "openai", "deepseek"):
        assert required in keys
    # Never expose actual API keys!
    assert "aiza" not in m.text.lower()
    assert "sk-" not in m.text.lower()

    cal = client.get("/api/ai/calibration")
    assert cal.status_code == 200, cal.text
    assert "adaptive_weights" in cal.json()["calibration"]
