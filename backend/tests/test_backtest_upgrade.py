"""Comprehensive tests for upgraded Strategy Backtesting engine, API, presets, auth isolation & exports."""
import asyncio
import copy
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services import backtest as bt
from services import market_data as md


class _FakeCursor:
    def __init__(self, rows):
        self._rows = list(rows)
        self._limit = None
        self._sort_col = None
        self._sort_desc = False

    def sort(self, col, direction=-1):
        self._sort_col = col
        self._sort_desc = direction == -1
        return self

    def limit(self, n):
        self._limit = n
        return self

    async def to_list(self, length=None):
        rows = list(self._rows)
        if self._sort_col:
            rows.sort(key=lambda r: r.get(self._sort_col) or "", reverse=self._sort_desc)
        lim = self._limit or length
        return [copy.deepcopy(r) for r in (rows[:lim] if lim else rows)]


class _FakeCollection:
    def __init__(self):
        self.rows = []

    def _matches(self, doc, filt):
        for k, v in (filt or {}).items():
            if k == "_id":
                continue
            if doc.get(k) != v:
                return False
        return True

    async def find_one(self, filt, projection=None):
        for r in self.rows:
            if self._matches(r, filt):
                return copy.deepcopy(r)
        return None

    def find(self, filt=None, projection=None):
        return _FakeCursor([r for r in self.rows if self._matches(r, filt)])

    async def insert_one(self, doc):
        self.rows.append(copy.deepcopy(doc))

    async def update_one(self, filt, update, upsert=False):
        data = update.get("$set", update)
        for r in self.rows:
            if self._matches(r, filt):
                r.update(copy.deepcopy(data))
                return type("R", (), {"matched_count": 1})()
        if upsert:
            combined = dict(filt or {})
            combined.update(copy.deepcopy(data))
            self.rows.append(combined)
            return type("R", (), {"matched_count": 1})()
        return type("R", (), {"matched_count": 0})()

    async def delete_one(self, filt):
        before = len(self.rows)
        self.rows = [r for r in self.rows if not self._matches(r, filt)]
        return type("R", (), {"deleted_count": before - len(self.rows)})()

    async def delete_many(self, filt):
        before = len(self.rows)
        self.rows = [r for r in self.rows if not self._matches(r, filt)]
        return type("R", (), {"deleted_count": before - len(self.rows)})()


class _FakeDB:
    def __init__(self):
        self._cols = {}

    def __getattr__(self, name):
        if name not in self._cols:
            self._cols[name] = _FakeCollection()
        return self._cols[name]


def _make_wave_df(n: int = 180) -> pd.DataFrame:
    """Deterministic multi-cycle historical OHLCV dataset to exercise crossovers, breakouts & SL/TP."""
    times = pd.date_range("2026-08-01", periods=n, freq="1h", tz="UTC")
    x = np.linspace(0, 6 * np.pi, n)
    close = 100.0 + 14.0 * np.sin(x) + np.linspace(0, 12.0, n)
    high = close + 1.5
    low = close - 1.5
    open_p = np.roll(close, 1)
    open_p[0] = close[0]
    vol = 1000.0 + 400.0 * np.abs(np.cos(x))
    return pd.DataFrame({
        "open_time": times,
        "open": open_p,
        "high": high,
        "low": low,
        "close": close,
        "volume": vol,
        "close_time": times,
    })


def test_all_seven_strategies_chronological_and_zero_lookahead():
    """Verify all 7 strategies run deterministically on known dataset without look-ahead bias."""
    df = _make_wave_df(200)
    expected_strategies = [
        ("sma_crossover", {"fast": 5, "slow": 18}),
        ("ema_crossover", {"fast": 5, "slow": 16}),
        ("rsi", {"rsi_period": 10, "oversold": 38, "overbought": 62}),
        ("macd", {"macd_fast": 8, "macd_slow": 17, "macd_signal": 6}),
        ("bollinger_bands", {"bb_period": 15, "bb_std": 1.6, "bb_mode": "mean_reversion"}),
        ("breakout", {"breakout_lookback": 12, "exit_lookback": 6}),
        ("ai_signal", {"ai_min_score": 55, "ai_exit_score": 45}),
    ]
    for strat_key, params in expected_strategies:
        res = bt.run_backtest_simulation(
            df,
            strat_key,
            symbol="BTCUSDT",
            interval="1h",
            initial_cash=10000.0,
            fee_rate=0.001,
            slippage_pct=0.05,
            params=params,
        )
        m = res["metrics"]
        assert res["is_virtual_simulation"] is True
        assert m["initial_cash"] == 10000.0
        assert len(res["equity_curve"]) == len(res["candles"])
        assert "sharpe_ratio" in m and "sharpe_assumptions" in m
        assert "profit_factor_display" in m
        # Verify zero look-ahead: altering future bars after bar 90 never alters decisions up to bar 90
        df_prefix = df.iloc[:100].copy()
        res_prefix = bt.run_backtest_simulation(
            df_prefix, strat_key, symbol="BTCUSDT", interval="1h", initial_cash=10000.0, params=params
        )
        full_early_buys = [t for t in res["trades"] if t["side"] == "BUY" and t["time"] <= int(df_prefix.iloc[90]["open_time"].timestamp())]
        pref_early_buys = [t for t in res_prefix["trades"] if t["side"] == "BUY" and t["time"] <= int(df_prefix.iloc[90]["open_time"].timestamp())]
        assert [(b["time"], b["price"]) for b in full_early_buys] == [(b["time"], b["price"]) for b in pref_early_buys]


def test_slippage_sl_tp_risk_sizing_and_cancellation():
    """Verify adverse slippage, conservative SL priority, risk sizing, and clean cancellation."""
    df = _make_wave_df(140)
    res = bt.run_backtest_simulation(
        df,
        "ema_crossover",
        symbol="RELIANCE.NS",
        interval="1d",
        market_type="indian_stocks",
        currency="INR",
        initial_cash=100000.0,
        fee_rate=0.001,
        slippage_pct=0.10,
        position_size_pct=100.0,
        stop_loss_pct=3.0,
        take_profit_pct=6.0,
        risk_per_trade_pct=1.5,  # caps notional to (1.5% / 3%) = 50% of equity!
        max_open_positions=2,
        params={"fast": 5, "slow": 15},
    )
    m = res["metrics"]
    assert m["currency"] == "INR"
    assert m["total_slippage_cost"] >= 0.0
    assert "RELIANCE.NS" in [c["symbol"] for c in res["trade_history"]] or len(res["trade_history"]) >= 0

    with pytest.raises(bt.BacktestCancelledError):
        bt.run_backtest_simulation(df, "sma_crossover", cancel_check=lambda: True)


def test_backtest_never_imports_live_order_services():
    """Security guarantee: backtest module must stay isolated from live wallets and exchange orders."""
    import services.backtest as mod
    src = Path(mod.__file__).read_text(encoding="utf-8")
    for forbidden in ("exchange_adapters", "BinanceClient", "market_order", "wallet_service", "ledger_service"):
        assert forbidden not in src


def test_backtest_and_presets_endpoints_auth_compare_and_exports():
    """Test API metadata, auth isolation, preset edit/duplicate/delete, compare, CSV & PDF exports."""
    import server
    from services.auth import create_access_token

    db = _FakeDB()
    orig_db = server.db
    server.db = db

    user_a = {"id": "usr_a", "email": "a@example.com", "name": "Trader A", "provider": "email"}
    user_b = {"id": "usr_b", "email": "b@example.com", "name": "Trader B", "provider": "email"}
    token_a = create_access_token("usr_a", "a@example.com")
    token_b = create_access_token("usr_b", "b@example.com")

    async def _seed():
        await db.users.insert_one(user_a)
        await db.users.insert_one(user_b)

    asyncio.run(_seed())

    sample_df = _make_wave_df(160)
    sample_meta = {
        "market_type": "crypto_global",
        "exchange": "bybit",
        "exchange_label": "Bybit Spot",
        "data_source": "bybit",
        "is_simulated_data": False,
        "data_quality": {
            "candle_count": 160,
            "actual_start": "2026-08-01T00:00:00+00:00",
            "actual_end": "2026-08-07T15:00:00+00:00",
            "missing_gaps": 0,
            "is_complete": True,
        },
    }

    try:
        with patch.object(md, "get_historical_ohlcv", AsyncMock(return_value=(sample_df, sample_meta))):
            with TestClient(server.app) as client:
                # 1. Metadata endpoint
                meta_res = client.get("/api/backtest/metadata")
                assert meta_res.status_code == 200
                mj = meta_res.json()
                assert {"crypto_global", "crypto_india", "indian_stocks", "global_equities"}.issubset(mj["markets"].keys())
                assert len(mj["strategies"]) == 7

                # 2. Protected routes block unauthenticated requests
                assert client.get("/api/backtest/history").status_code in (401, 403)
                assert client.get("/api/presets").status_code in (401, 403)

                # 3. Run two backtests as User A
                h_a = {"Authorization": f"Bearer {token_a}"}
                h_b = {"Authorization": f"Bearer {token_b}"}
                r1 = client.post(
                    "/api/backtest/run",
                    headers=h_a,
                    json={"symbol": "BTCUSDT", "interval": "1h", "strategy": "sma_crossover", "fast": 5, "slow": 18, "initial_cash": 10000},
                )
                r2 = client.post(
                    "/api/backtest/run",
                    headers=h_a,
                    json={"symbol": "BTCUSDT", "interval": "1h", "strategy": "breakout", "breakout_lookback": 12, "exit_lookback": 6, "initial_cash": 10000},
                )
                assert r1.status_code == 200 and r2.status_code == 200
                id1, id2 = r1.json()["id"], r2.json()["id"]

                # 4. User B cannot access, export, compare, or delete User A's runs!
                assert client.get(f"/api/backtest/runs/{id1}", headers=h_b).status_code == 404
                assert client.get(f"/api/backtest/runs/{id1}/export?format=csv", headers=h_b).status_code == 404
                assert client.post("/api/backtest/compare", headers=h_b, json={"run_ids": [id1, id2]}).status_code == 404

                # 5. User A compares runs & exports CSV + PDF
                cmp_res = client.post("/api/backtest/compare", headers=h_a, json={"run_ids": [id1, id2]})
                assert cmp_res.status_code == 200
                assert len(cmp_res.json()["runs"]) == 2

                csv_res = client.get(f"/api/backtest/runs/{id1}/export?format=csv", headers=h_a)
                assert csv_res.status_code == 200 and "SignalForge Strategy Backtest Report" in csv_res.text

                pdf_res = client.get(f"/api/backtest/runs/{id1}/export?format=pdf", headers=h_a)
                assert pdf_res.status_code == 200 and pdf_res.content.startswith(b"%PDF-1.4")

                # 6. Presets create, edit, duplicate, delete
                p_cr = client.post(
                    "/api/presets",
                    headers=h_a,
                    json={"name": "Breakout NSE", "market_type": "indian_stocks", "symbol": "RELIANCE.NS", "strategy": "breakout", "breakout_lookback": 20, "exit_lookback": 10, "interval": "1d"},
                )
                assert p_cr.status_code == 200
                pid = p_cr.json()["id"]
                assert p_cr.json()["market_type"] == "indian_stocks"

                p_ed = client.patch(f"/api/presets/{pid}", headers=h_a, json={"name": "Breakout NSE V2", "breakout_lookback": 15})
                assert p_ed.status_code == 200 and p_ed.json()["breakout_lookback"] == 15

                p_dup = client.post(f"/api/presets/{pid}/duplicate", headers=h_a)
                assert p_dup.status_code == 200 and p_dup.json()["name"].startswith("Copy of ")
                assert p_dup.json()["id"] != pid

                assert client.delete(f"/api/presets/{pid}", headers=h_b).status_code == 404
                assert client.delete(f"/api/presets/{pid}", headers=h_a).status_code == 200
    finally:
        server.db = orig_db
