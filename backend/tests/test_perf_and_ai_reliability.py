"""Regression tests for full-stack performance, sub-cent precision, and AI reliability fixes."""
import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import numpy as np
import pandas as pd
import pytest

from services import ai_signals, market_data as md, supabase_db, trade_intelligence as ti
from services.indicators import compute_indicator_series, compute_indicators


def _make_ohlcv(prices, volumes=None, start_ts="2026-12-01 00:00:00"):
    n = len(prices)
    times = pd.date_range(start=start_ts, periods=n, freq="1h", tz="UTC")
    closes = np.array(prices, dtype=float)
    opens = np.concatenate([[closes[0]], closes[:-1]])
    highs = np.maximum(opens, closes) * 1.005
    lows = np.minimum(opens, closes) * 0.995
    vols = np.array(volumes if volumes is not None else [1000.0] * n, dtype=float)
    return pd.DataFrame({
        "open_time": times,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": vols,
        "close_time": times,
    })


def test_sub_cent_indicators_and_vectorized_series():
    base = 0.00000812
    prices = [base * (1 + 0.004 * i + 0.002 * np.sin(i)) for i in range(60)]
    df = _make_ohlcv(prices)

    ind = compute_indicators(df)
    assert ind["price"] > 0
    assert ind["sma_20"] > 0
    assert ind["sma_50"] > 0
    assert ind["ema_12"] > 0
    assert ind["ema_26"] > 0
    assert ind["atr_14"] > 0
    assert ind["bb_upper"] > ind["bb_lower"] > 0

    series = compute_indicator_series(df)
    assert len(series["sma_20"]) == 41
    assert len(series["sma_50"]) == 11
    assert all(isinstance(pt["time"], int) and pt["value"] > 0 for pt in series["sma_20"])
    assert series["sma_20"][0]["time"] > 1_700_000_000
    assert series["sma_20"][1]["time"] - series["sma_20"][0]["time"] == 3600

    records = md.klines_to_records(df)
    assert len(records) == 60
    assert set(records[0].keys()) == {"time", "open", "high", "low", "close", "volume"}
    assert isinstance(records[0]["time"], int)
    assert records[0]["time"] > 1_700_000_000
    assert records[1]["time"] - records[0]["time"] == 3600

    # Also verify non-nanosecond pandas datetime resolution (e.g., datetime64[ms]) produces true epoch seconds
    df_ms = df.copy()
    df_ms["open_time"] = pd.to_datetime(df_ms["open_time"], utc=True).dt.as_unit("ms")
    rec_ms = md.klines_to_records(df_ms)
    ser_ms = compute_indicator_series(df_ms)
    assert rec_ms[0]["time"] == records[0]["time"]
    assert rec_ms[1]["time"] - rec_ms[0]["time"] == 3600
    assert ser_ms["sma_20"][0]["time"] == series["sma_20"][0]["time"]


def test_fallback_ai_blocks_overbought_buy_and_formats_inr():
    overbought_ind = {
        "price": 105.0,
        "close": 105.0,
        "sma20": 95.0,
        "sma50": 90.0,
        "ema12": 100.0,
        "ema26": 96.0,
        "macd_hist": -0.2,
        "bb_upper": 104.0,
        "bb_lower": 88.0,
        "rsi": 79.0,
        "volume_ratio": 1.4,
        "atr_pct": 2.0,
        "volatility": 0.04,
    }
    res_ob = ai_signals._build_technical_fallback_signal(
        "gemini", "SOLUSDT", {"symbol": "SOLUSDT", "current_price": 105.0}, overbought_ind, "1h"
    )
    assert res_ob["signal"]["action"] != "BUY"
    assert "$" in res_ob["signal"]["reasoning"]

    # Bullish confluence INR pair
    bull_ind = {
        "price": 8_000_000.0,
        "close": 8_000_000.0,
        "sma20": 7_800_000.0,
        "sma50": 7_500_000.0,
        "ema12": 7_950_000.0,
        "ema26": 7_700_000.0,
        "macd_hist": 15000.0,
        "bb_upper": 8_300_000.0,
        "bb_lower": 7_400_000.0,
        "rsi": 55.0,
        "volume_ratio": 1.6,
        "atr_pct": 2.0,
        "volatility": 0.03,
        "pct_change_24h": 3.2,
    }
    res_inr = ai_signals._build_technical_fallback_signal(
        "claude", "BTCINR", {"symbol": "BTCINR", "current_price": 8_000_000.0, "total_volume": 600_000_000}, bull_ind, "1h"
    )
    sig = res_inr["signal"]
    assert sig["action"] == "BUY"
    assert "₹" in sig["reasoning"]
    rr = (sig["take_profit"] - sig["entry_price"]) / max(sig["entry_price"] - sig["stop_loss"], 1e-9)
    assert rr >= 1.85
    # Verify confidence breakdown is computed dynamically (not old hardcoded constants)
    assert sig["confidence_breakdown"]["technical_analysis"] != 0.85 or sig["confidence_breakdown"]["news_sentiment"] != 0.70


def test_trade_intelligence_uses_real_rr_and_submodels():
    ind = {
        "price": 100.0,
        "sma20": 98.0,
        "sma50": 95.0,
        "ema12": 99.5,
        "ema26": 97.5,
        "macd_hist": 0.8,
        "rsi": 54.0,
        "volume_ratio": 1.4,
        "volatility": 0.03,
    }
    meta = {"symbol": "BTCUSDT", "total_volume": 400_000_000, "price_change_percentage_24h": 2.5}

    poor_sig = {"action": "BUY", "entry_price": 100.0, "stop_loss": 90.0, "take_profit": 105.0, "risk_level": "medium"}
    poor_q = ti.evaluate_trade_quality_factors(ind, meta, poor_sig)
    poor_full = ti.build_full_trade_intelligence(poor_sig, ind, meta)

    good_sig = {"action": "BUY", "entry_price": 100.0, "stop_loss": 98.0, "take_profit": 106.0, "risk_level": "low"}
    good_q = ti.evaluate_trade_quality_factors(ind, meta, good_sig)
    good_full = ti.build_full_trade_intelligence(good_sig, ind, meta)

    assert good_q["factors"]["risk_reward"] > poor_q["factors"]["risk_reward"]
    assert poor_full["decision_engine"]["circuit_breaker_tripped"] is True
    assert good_full["decision_engine"]["circuit_breaker_tripped"] is False
    assert good_full["decision_engine"]["verdict"] == "TRADE"
    assert good_full["refusal_reasons"] == []
    assert good_full["uncertainty_gauge"]["uncertainty"] == "LOW"


def test_market_data_coalescing_and_fail_fast_4xx():
    async def _run():
        calls = 0

        async def _slow_factory():
            nonlocal calls
            calls += 1
            await asyncio.sleep(0.05)
            return {"ok": True}

        results = await asyncio.gather(*[md._coalesced("test-key", _slow_factory) for _ in range(5)])
        assert calls == 1
        assert all(r == {"ok": True} for r in results)

        # Verify _get_json fails fast on 422 with zero retry
        req = httpx.Request("GET", "https://example.com/bad")
        resp = httpx.Response(422, request=req)
        mock_client = MagicMock()
        mock_client.is_closed = False
        mock_client.get = AsyncMock(return_value=resp)

        with patch.object(md, "_get_http_client", return_value=mock_client):
            with pytest.raises(httpx.HTTPStatusError):
                await md._get_json("https://example.com/bad", attempts=3)
        assert mock_client.get.await_count == 1

    asyncio.run(_run())


def test_source_cooldown_ttl_recovers():
    md._SOURCE_COOLDOWNS.pop("test_src", None)
    md._mark_source_failed("test_src", httpx.ConnectTimeout("timed out"))
    assert md._is_source_cooling("test_src") is True
    md._SOURCE_COOLDOWNS["test_src"] = time.time() - 1.0
    assert md._is_source_cooling("test_src") is False


def test_supabase_db_prunes_high_churn_tables():
    original = supabase_db._MEMORY_STORE.get("ai_decisions")
    try:
        supabase_db._MEMORY_STORE["ai_decisions"] = [{"id": str(i)} for i in range(650)]
        changed = supabase_db._prune_table_rows("ai_decisions")
        assert changed is True
        assert len(supabase_db._MEMORY_STORE["ai_decisions"]) == 400
        assert supabase_db._MEMORY_STORE["ai_decisions"][0]["id"] == "250"
        assert supabase_db._MEMORY_STORE["ai_decisions"][-1]["id"] == "649"
    finally:
        if original is None:
            supabase_db._MEMORY_STORE.pop("ai_decisions", None)
        else:
            supabase_db._MEMORY_STORE["ai_decisions"] = original


def test_global_stats_endpoint_and_no_dummy_fallback():
    from fastapi.testclient import TestClient
    import server

    mock_global = {
        "total_market_cap_usd": 3_120_000_000_000.0,
        "total_volume_24h_usd": 112_000_000_000.0,
        "market_cap_change_pct_24h": 1.45,
        "btc_dominance": 56.2,
        "eth_dominance": 13.8,
        "active_cryptocurrencies": 15420,
    }
    mock_fng = {
        "value": 62,
        "classification": "Greed",
        "delta_24h": 4,
        "history_7d": [54, 56, 58, 55, 57, 58, 62],
    }
    mock_trending = [
        {"id": "bitcoin", "symbol": "BTC", "name": "Bitcoin", "market_cap_rank": 1, "price_change_percentage_24h": 2.1}
    ]
    client = TestClient(server.app)
    with patch.object(md, "coingecko_global", AsyncMock(return_value=mock_global)), \
         patch.object(md, "fear_and_greed_index", AsyncMock(return_value=mock_fng)), \
         patch.object(md, "coingecko_trending", AsyncMock(return_value=mock_trending)):
        res = client.get("/api/market/global-stats")
        assert res.status_code == 200
        body = res.json()
        assert body["global"]["btc_dominance"] == 56.2
        assert body["fear_greed"]["value"] == 62
        assert body["trending"][0]["symbol"] == "BTC"

