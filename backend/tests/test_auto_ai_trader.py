"""Unit & integration tests for the AI-Powered Automated Crypto Trading Engine."""
import asyncio
import copy
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services import ai_trading_engine as engine
from services import ledger_service, wallet_service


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
            if isinstance(v, dict) and "$ne" in v:
                if doc.get(k) == v["$ne"]:
                    return False
            elif doc.get(k) != v:
                return False
        return True

    async def find_one(self, filt, projection=None):
        for r in self.rows:
            if self._matches(r, filt):
                return copy.deepcopy(r)
        return None

    def find(self, filt=None, projection=None):
        return _FakeCursor([r for r in self.rows if self._matches(r, filt)])

    async def count_documents(self, filt):
        return sum(1 for r in self.rows if self._matches(r, filt))

    async def insert_one(self, doc):
        self.rows.append(copy.deepcopy(doc))

    async def update_one(self, filt, update, upsert=False):
        data = update.get("$set", update)
        for r in self.rows:
            if self._matches(r, filt):
                r.update(copy.deepcopy(data))
                return
        if upsert:
            combined = {k: v for k, v in (filt or {}).items() if not isinstance(v, dict)}
            combined.update(copy.deepcopy(data))
            self.rows.append(combined)

    async def delete_many(self, filt):
        before = len(self.rows)
        self.rows = [r for r in self.rows if not self._matches(r, filt)]
        return before - len(self.rows)


class _FakeDB:
    def __init__(self):
        self._cols = {}

    def __getattr__(self, name):
        if name not in self._cols:
            self._cols[name] = _FakeCollection()
        return self._cols[name]


def _run(coro):
    return asyncio.run(coro)


def _bullish_df(price_end: float = 100.0) -> pd.DataFrame:
    # 100 bars with healthy consolidation/pullback so RSI sits cleanly in 55-64 with bullish MACD & EMA12 > EMA26
    n = 100
    closes = np.empty(n)
    closes[:65] = np.linspace(price_end * 0.94, price_end * 1.01, 65)
    closes[65:90] = np.linspace(price_end * 1.01, price_end * 0.965, 25)
    closes[90:] = np.linspace(price_end * 0.968, price_end, 10)
    closes += np.sin(np.arange(n) * 1.3) * (price_end * 0.004)
    closes[-1] = price_end
    closes[-2] = price_end * 0.996
    highs = closes * 1.004
    lows = closes * 0.996
    vols = np.full(n, 1000.0)
    vols[-5:] = 1900.0
    times = pd.date_range("2026-01-01", periods=n, freq="h", tz="UTC")
    return pd.DataFrame({
        "open_time": times,
        "open": closes * 0.998,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": vols,
    })


def test_strict_inr_capital_cap_and_profit_separation():
    async def _case():
        db = _FakeDB()
        uid = "u_cap_1"
        engine._RECENT_TRADE_TS.clear()

        # Allocate strictly ₹2,000 in PAPER mode
        res = await engine.allocate_capital(db, uid, amount=2000.0, currency="INR", mode="PAPER")
        vault = res["vault"]
        expected_usdt = round(2000.0 / engine.INR_PER_USDT, 6)
        assert abs(vault["allocated_capital_usdt"] - expected_usdt) < 1e-4

        # Configure Manual coins (BTC, ETH, BNB, LTC, ADA) with 40% max per position
        await engine.update_config(db, uid, {
            "execution_mode": "PAPER",
            "selection_mode": "MANUAL",
            "manual_coins": ["BTCUSDT", "ETHUSDT", "BNBUSDT", "LTCUSDT", "ADAUSDT"],
            "max_position_pct": 40.0,
            "max_open_positions": 5,
            "min_entry_score": 55,
            "stop_loss_pct": 2.5,
            "take_profit_pct": 5.0,
        })
        await engine.control_trader(db, uid, "START")

        df_map = {
            "BTCUSDT": _bullish_df(90000.0),
            "ETHUSDT": _bullish_df(3200.0),
            "BNBUSDT": _bullish_df(620.0),
            "LTCUSDT": _bullish_df(95.0),
            "ADAUSDT": _bullish_df(0.85),
        }
        fake_meta = {sym: {"symbol": sym, "name": sym, "total_volume": 800_000_000, "price_change_percentage_24h": 3.5} for sym in df_map}

        async def _mock_klines(s, tf="1h", limit=120):
            return (df_map[s], "mock")

        async def _mock_tickers(syms):
            return ([{"symbol": s, "lastPrice": str(float(df_map[s]["close"].iloc[-1]))} for s in syms if s in df_map], "mock")

        with patch.object(engine.md, "get_klines", side_effect=_mock_klines), \
             patch.object(engine.md, "ticker_24hr", side_effect=_mock_tickers), \
             patch.object(engine, "_get_market_meta_map", AsyncMock(return_value=fake_meta)):
            cycle = await engine.run_trading_cycle(db, uid, manual_trigger=True)

            assert cycle["summary"]["buys"] >= 3
            state = await engine.get_dashboard_state(db, uid, refresh_scanner=False)
        v = state["vault"]
        # Invariant: invested + available <= allocated (strictly capped at ₹2,000)
        assert v["invested"]["usdt"] <= v["allocated"]["usdt"] + 1e-3
        assert abs((v["invested"]["usdt"] + v["available"]["usdt"]) - v["allocated"]["usdt"]) < 1e-2
        assert v["available"]["usdt"] == 0.0  # ₹2,000 deployed 100%, stopped cleanly

        # Close BTCUSDT manually at +10% gain -> profit tracked SEPARATELY from original ₹2,000 principal
        with patch.object(engine.md, "ticker_24hr", AsyncMock(return_value=([{"symbol": "BTCUSDT", "lastPrice": "99000.0"}], "mock"))):
            sell_res = await engine.close_position_manual(db, uid, "BTCUSDT", mode="PAPER")

            assert sell_res["realized_pnl_usdt"] > 0
            state2 = await engine.get_dashboard_state(db, uid, refresh_scanner=False)
        v2 = state2["vault"]
        # Principal returned only up to original cost_basis; profit sits in profit_vault
        assert v2["profit_vault"]["usdt"] > 0
        assert abs(v2["profit_vault"]["usdt"] - sell_res["realized_pnl_usdt"]) < 1e-3
        assert abs(v2["allocated"]["inr"] - 2000.0) < 0.5
        assert v2["available"]["usdt"] + v2["invested"]["usdt"] <= v2["allocated"]["usdt"] + 1e-3

        # Withdraw profit separately while keeping principal intact
        wd = await engine.withdraw_from_vault(db, uid, target="PROFIT", currency="USDT", mode="PAPER")
        assert wd["withdrawn_profit_usdt"] > 0
        assert abs(wd["vault"]["profit_vault_usdt"]) < 1e-6

    _run(_case())



def test_live_mode_locks_wallet_and_never_fakes_exchange_fill():
    async def _case():
        db = _FakeDB()
        uid = "u_live_1"
        engine._RECENT_TRADE_TS.clear()

        # Fund main wallet with 100 USDT; approve KYC; allocate only ₹2,000 (~22.73 USDT) to LIVE vault
        await ledger_service.post_deposit(db, uid, "USDT", 100.0, deposit_id="dep1")
        await db.trading_accounts.insert_one({"user_id": uid, "kyc_status": "KYC_APPROVED", "pan_encrypted": "enc_test", "pan_verified": True, "email_verified": True, "mobile_verified": True, "digilocker_verified": True, "digilocker_environment": "production", "liveness_verified": True, "residential_address": {"line1": "1 St"}, "terms_accepted": True})

        await engine.allocate_capital(db, uid, amount=2000.0, currency="INR", mode="LIVE")
        bal = await wallet_service.get_balance(db, uid, "USDT")
        assert abs(bal["locked"] - (2000.0 / engine.INR_PER_USDT)) < 1e-4
        assert abs(bal["available"] - (100.0 - 2000.0 / engine.INR_PER_USDT)) < 1e-4

        # Over-allocation beyond remaining wallet available must fail
        with pytest.raises(ValueError):
            await engine.allocate_capital(db, uid, amount=10000.0, currency="INR", mode="LIVE")

        # Configure LIVE mode WITHOUT exchange API keys -> Step 6 pre-start gate MUST block START, AND cycle never fakes fills
        await engine.update_config(db, uid, {
            "execution_mode": "LIVE",
            "exchange_venue": "binance_live",
            "selection_mode": "MANUAL",
            "manual_coins": ["BTCUSDT"],
            "min_entry_score": 55,
        })
        with pytest.raises(ValueError, match="not configured"):
            await engine.control_trader(db, uid, "START")

        # Even if status were toggled to ACTIVE while keys are removed, cycle must return EXCHANGE_FAILED and NEVER fake fill
        await db.ai_trader_configs.update_one({"user_id": uid}, {"$set": {"status": "ACTIVE"}})

        async def _mock_btc_kline(s, tf="1h", limit=120):
            return (_bullish_df(90000.0), "mock")

        fake_meta = {"BTCUSDT": {"symbol": "BTCUSDT", "name": "Bitcoin", "total_volume": 800_000_000, "price_change_percentage_24h": 4.0}}
        with patch.object(engine.md, "get_klines", side_effect=_mock_btc_kline), \
             patch.object(engine, "_get_market_meta_map", AsyncMock(return_value=fake_meta)):
            cycle = await engine.run_trading_cycle(db, uid, manual_trigger=True)

        assert cycle["summary"]["buys"] == 0
        assert any(a["action"] == "EXCHANGE_FAILED" for a in cycle["actions"])
        # Confirm NO fake open position exists
        open_pos = await db.ai_trader_positions.find({"user_id": uid, "mode": "LIVE", "status": "OPEN"}).to_list(10)
        assert len(open_pos) == 0

        # Withdraw uninvested LIVE capital returns lock back to main wallet available
        await engine.withdraw_from_vault(db, uid, target="CAPITAL", currency="USDT", mode="LIVE")
        bal_after = await wallet_service.get_balance(db, uid, "USDT")
        assert abs(bal_after["available"] - 100.0) < 1e-3
        assert abs(bal_after["locked"]) < 1e-3

    _run(_case())



def test_pause_blocks_buys_but_executes_stop_loss_and_stop_closes():
    async def _case():
        db = _FakeDB()
        uid = "u_ctrl_1"
        engine._RECENT_TRADE_TS.clear()

        # Cannot START with zero allocated capital
        with pytest.raises(ValueError):
            await engine.control_trader(db, uid, "START")

        await engine.allocate_capital(db, uid, amount=50.0, currency="USDT", mode="PAPER")
        await engine.update_config(db, uid, {
            "execution_mode": "PAPER",
            "selection_mode": "AUTO",
            "min_entry_score": 55,
            "stop_loss_pct": 2.0,
            "take_profit_pct": 5.0,
            "pause_exit_monitoring": True,
        })
        await engine.control_trader(db, uid, "START")

        fake_meta = {"BTCUSDT": {"symbol": "BTCUSDT", "name": "Bitcoin", "total_volume": 900_000_000, "price_change_percentage_24h": 4.0},
                     "ETHUSDT": {"symbol": "ETHUSDT", "name": "Ethereum", "total_volume": 500_000_000, "price_change_percentage_24h": 3.0}}

        async def _up_df(sym, tf="1h", limit=120):
            return (_bullish_df(100.0), "mock")

        with patch.object(engine.md, "get_klines", side_effect=_up_df), \
             patch.object(engine, "_get_market_meta_map", AsyncMock(return_value=fake_meta)):
            c1 = await engine.run_trading_cycle(db, uid, manual_trigger=True)
        assert c1["summary"]["buys"] >= 1

        # Pause trader: should NOT open any new buys, but if price drops -4% -> SL triggers SELL!
        await engine.control_trader(db, uid, "PAUSE")

        async def _drop_df(sym, tf="1h", limit=120):
            return (_bullish_df(94.0), "mock")

        with patch.object(engine.md, "get_klines", side_effect=_drop_df), \
             patch.object(engine, "_get_market_meta_map", AsyncMock(return_value=fake_meta)):
            c2 = await engine.run_trading_cycle(db, uid, manual_trigger=False)

        assert c2["summary"]["buys"] == 0
        assert c2["summary"]["sells"] >= 1

        # Stopped state skips cycle cleanly
        await engine.control_trader(db, uid, "STOP")
        c3 = await engine.run_trading_cycle(db, uid, manual_trigger=False)
        assert c3["status"] == "skipped"

    _run(_case())



def test_verified_live_exchange_order_and_website_signal_integration():
    async def _case():
        db = _FakeDB()
        uid = "u_live_exec"
        engine._RECENT_TRADE_TS.clear()

        # Fund wallet & approve KYC & lock ₹2,000 in LIVE vault + save Binance Spot keys
        await ledger_service.post_deposit(db, uid, "USDT", 50.0, deposit_id="dep_live")
        await db.trading_accounts.insert_one({"user_id": uid, "kyc_status": "KYC_APPROVED", "pan_encrypted": "enc_test", "pan_verified": True, "email_verified": True, "mobile_verified": True, "digilocker_verified": True, "digilocker_environment": "production", "liveness_verified": True, "residential_address": {"line1": "1 St"}, "terms_accepted": True})
        await engine.allocate_capital(db, uid, amount=2000.0, currency="INR", mode="LIVE")
        await db.exchange_settings.insert_one({
            "user_id": uid,
            "exchange": "binance_live",
            "api_key": "live_key_123",
            "api_secret": "live_secret_123",
            "enabled": True,
        })
        await engine.update_config(db, uid, {
            "execution_mode": "LIVE",
            "exchange_venue": "binance_live",
            "selection_mode": "MANUAL",
            "manual_coins": ["BTCUSDT", "ETHUSDT"],
            "min_entry_score": 55,
            "use_trade_intelligence": True,
        })
        valid_live_check = {
            "status": "ok",
            "permissions": {"read": True, "spot_trade": True, "withdrawals_enabled": False},
            "account": {"canTrade": True, "balances": [{"asset": "USDT", "free": 50.0, "locked": 0.0}]},
        }
        with patch.object(engine.exchange_adapters, "test_exchange_credentials", AsyncMock(return_value=valid_live_check)):
            await engine.control_trader(db, uid, "START")

        # Website Trade AI Intelligence recently warned SELL on ETHUSDT -> ETHUSDT should NOT buy!
        await db.signal_runs.insert_one({
            "id": "sig_eth_warn",
            "user_id": uid,
            "symbol": "ETHUSDT",
            "results": [{
                "model_display": "Gemini 2.5 Pro",
                "signal": {"action": "SELL", "confidence": 0.90, "reasoning": "Overextended near resistance"},
                "trade_intelligence": {"decision_engine": {"trade_score": 35, "verdict": "NO TRADE"}},
            }],
            "created_at": engine._now_iso(),
        })

        fake_client = AsyncMock()
        fake_client.get_asset_balance = AsyncMock(return_value={"free": 50.0, "locked": 0.0})
        fake_client.market_order = AsyncMock(return_value={"orderId": 987654, "status": "FILLED"})
        fake_client.verify_order_execution = AsyncMock(return_value={
            "verified": True,
            "status": "FILLED",
            "exchange_order_id": "987654",
            "client_order_id": "cli_1",
            "executed_qty": 0.000101,
            "cummulative_quote_qty": 9.09,
            "avg_price": 90000.0,
            "fee_usdt": 0.009,
        })

        df_map = {"BTCUSDT": _bullish_df(90000.0), "ETHUSDT": _bullish_df(3200.0)}
        fake_meta = {
            "BTCUSDT": {"symbol": "BTCUSDT", "name": "Bitcoin", "total_volume": 800_000_000, "price_change_percentage_24h": 4.0},
            "ETHUSDT": {"symbol": "ETHUSDT", "name": "Ethereum", "total_volume": 500_000_000, "price_change_percentage_24h": 1.0},
        }

        async def _mock_k(s, tf="1h", limit=120):
            return (df_map[s], "mock")

        with patch.object(engine.md, "get_klines", side_effect=_mock_k), \
             patch.object(engine, "_get_market_meta_map", AsyncMock(return_value=fake_meta)), \
             patch.object(engine, "_get_binance_client_for_venue", AsyncMock(return_value=(fake_client, None))):
            cycle = await engine.run_trading_cycle(db, uid, manual_trigger=True)

        buy_syms = [a["symbol"] for a in cycle["actions"] if a.get("action") == "BUY"]
        assert "BTCUSDT" in buy_syms
        assert "ETHUSDT" not in buy_syms  # Vetoed by Trade Intelligence SELL signal!
        btc_buy = next(a for a in cycle["actions"] if a["symbol"] == "BTCUSDT")
        assert btc_buy["exchange_order_id"] == "987654"

    _run(_case())



def test_auto_trader_fastapi_endpoints_with_auth():
    import httpx
    import server
    from services.auth import create_access_token

    async def _case():
        db = _FakeDB()
        orig_db = server.db
        server.db = db
        engine._RECENT_TRADE_TS.clear()
        uid = "api_user_99"
        token = create_access_token(uid, "trader@example.com")
        headers = {"Authorization": f"Bearer {token}"}

        fake_meta = {"BTCUSDT": {"symbol": "BTCUSDT", "name": "Bitcoin", "total_volume": 800_000_000, "price_change_percentage_24h": 3.5}}

        async def _mock_k(s, tf="1h", limit=120):
            return (_bullish_df(90000.0), "mock")

        async def _mock_tickers(syms):
            return ([{"symbol": s, "lastPrice": "90000.0"} for s in syms], "mock")

        try:
            with patch.object(engine.md, "get_klines", side_effect=_mock_k), \
                 patch.object(engine.md, "ticker_24hr", side_effect=_mock_tickers), \
                 patch.object(engine, "_get_market_meta_map", AsyncMock(return_value=fake_meta)):
                transport = httpx.ASGITransport(app=server.app)
                async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                    # Unauthenticated mutation rejected 401
                    r_no_auth = await client.post(
                        "/api/auto-trader/allocate",
                        json={"amount": 2000, "currency": "INR", "mode": "PAPER", "user_confirmed": True},
                    )
                    assert r_no_auth.status_code == 401

                    # Missing explicit user_confirmed rejected 400
                    r_unconf = await client.post(
                        "/api/auto-trader/allocate",
                        headers=headers,
                        json={"amount": 2000, "currency": "INR", "mode": "PAPER"},
                    )
                    assert r_unconf.status_code == 400

                    r_alloc = await client.post(
                        "/api/auto-trader/allocate",
                        headers=headers,
                        json={"amount": 2000, "currency": "INR", "mode": "PAPER", "user_confirmed": True},
                    )
                    assert r_alloc.status_code == 200
                    assert abs(r_alloc.json()["vault"]["allocated_capital_usdt"] - (2000 / engine.INR_PER_USDT)) < 1e-3

                    r_cfg = await client.post(
                        "/api/auto-trader/config",
                        headers=headers,
                        json={"selection_mode": "MANUAL", "manual_coins": ["BTCUSDT", "ETHUSDT"], "min_entry_score": 55},
                    )
                    assert r_cfg.status_code == 200

                    r_start = await client.post(
                        "/api/auto-trader/control",
                        headers=headers,
                        json={"action": "START"},
                    )
                    assert r_start.status_code == 200
                    assert r_start.json()["status"] == "ACTIVE"

                    r_cycle = await client.post("/api/auto-trader/run-cycle", headers=headers, json={})
                    assert r_cycle.status_code == 200
                    assert r_cycle.json()["summary"]["buys"] >= 1

                    r_dash = await client.get("/api/auto-trader/dashboard", headers=headers)
                    assert r_dash.status_code == 200
                    data = r_dash.json()
                    assert data["vault"]["allocated"]["inr"] == 2000.0
                    assert data["vault"]["invested"]["usdt"] <= data["vault"]["allocated"]["usdt"] + 1e-3
                    assert len(data["active_positions"]) >= 1

                    r_pause = await client.post("/api/auto-trader/control", headers=headers, json={"action": "PAUSE"})
                    assert r_pause.status_code == 200
                    assert r_pause.json()["status"] == "PAUSED"

                    r_stop = await client.post(
                        "/api/auto-trader/control",
                        headers=headers,
                        json={"action": "STOP", "close_positions": True},
                    )
                    assert r_stop.status_code == 200
                    assert r_stop.json()["status"] == "STOPPED"
        finally:
            server.db = orig_db

    _run(_case())



def test_national_and_international_catalog_and_inr_klines():
    from services import market_data as md

    async def _case():
        assert md.parse_symbol_parts("BTCINR") == ("BTC", "INR")
        assert md.parse_symbol_parts("SOLUSDT") == ("SOL", "USDT")
        assert engine.normalize_symbol("btcinr") == "BTCINR"
        assert engine.normalize_symbol("pol/inr") == "POLINR"
        assert engine.normalize_symbol("sui") == "SUIUSDT"

        md._CACHE._store.clear()
        mock_cg = [
            {"id": "bitcoin", "symbol": "btc", "name": "Bitcoin", "market_cap_rank": 1, "current_price": 90000.0, "total_volume": 3e10, "price_change_percentage_24h": 2.0, "high_24h": 91000.0, "low_24h": 88000.0},
            {"id": "sui", "symbol": "sui", "name": "Sui", "market_cap_rank": 20, "current_price": 3.5, "total_volume": 8e8, "price_change_percentage_24h": 5.0, "high_24h": 3.6, "low_24h": 3.2},
        ]
        mock_bn = [
            {"symbol": "BTCUSDT", "lastPrice": "90000.0", "openPrice": "88000.0", "priceChange": "2000.0", "priceChangePercent": "2.27", "highPrice": "91000.0", "lowPrice": "87500.0", "quoteVolume": "2500000000", "bidPrice": "89999.0", "askPrice": "90001.0"},
            {"symbol": "SUIUSDT", "lastPrice": "3.5", "openPrice": "3.3", "priceChange": "0.2", "priceChangePercent": "6.06", "highPrice": "3.6", "lowPrice": "3.25", "quoteVolume": "450000000", "bidPrice": "3.49", "askPrice": "3.51"},
        ]
        mock_dcx = [
            {"market": "BTCINR", "last_price": "7650000.0", "change_24_hour": "2.5", "high": "7700000.0", "low": "7450000.0", "volume": "950000000", "bid": "7649000.0", "ask": "7651000.0"},
            {"market": "POLINR", "last_price": "45.5", "change_24_hour": "4.2", "high": "46.8", "low": "43.1", "volume": "120000000", "bid": "45.4", "ask": "45.6"},
            {"market": "USDTINR", "last_price": "85.0", "change_24_hour": "0.1", "high": "85.2", "low": "84.8", "volume": "500000000", "bid": "84.9", "ask": "85.1"},
        ]
        mock_dcx_details = {
            "BTCINR": {"target_currency_name": "Bitcoin", "target_currency_short_name": "BTC", "base_currency_short_name": "INR", "status": "active"},
            "POLINR": {"target_currency_name": "Polygon Ecosystem Token", "target_currency_short_name": "POL", "base_currency_short_name": "INR", "status": "active"},
        }

        with patch.object(md, "coingecko_markets", AsyncMock(return_value=mock_cg)), \
             patch.object(md, "binance_all_tickers_24hr", AsyncMock(return_value=mock_bn)), \
             patch.object(md, "coindcx_raw_tickers", AsyncMock(return_value=mock_dcx)), \
             patch.object(md, "coindcx_markets_details", AsyncMock(return_value=mock_dcx_details)):
            all_cat = await md.get_all_coins_catalog(scope="all", limit=100, ttl=15.0)
            nat_cat = await md.get_all_coins_catalog(scope="national", limit=100, ttl=15.0)
            intl_cat = await md.get_all_coins_catalog(scope="international", limit=100, ttl=15.0)
            pol_cat = await md.get_all_coins_catalog(scope="national", search="POL", limit=50, ttl=15.0)

            all_syms = {c["symbol"] for c in all_cat["coins"]}
            assert {"BTCUSDT", "SUIUSDT", "BTCINR", "POLINR"}.issubset(all_syms)
            assert all(c["quote"] == "INR" and c["scope"] == "NATIONAL" for c in nat_cat["coins"])
            assert all(c["quote"] == "USDT" and c["scope"] == "INTERNATIONAL" for c in intl_cat["coins"])
            assert [c["symbol"] for c in pol_cat["coins"]] == ["POLINR"]

        # Test FX-scaled INR klines fallback when native CoinDCX candle call raises
        md._CACHE._store.clear()
        sol_usdt_df = _bullish_df(150.0)
        with patch.object(md, "coindcx_klines", AsyncMock(side_effect=RuntimeError("dcx offline"))), \
             patch.object(md, "binance_klines", AsyncMock(return_value=sol_usdt_df)), \
             patch.object(md, "get_usdt_inr_rate", AsyncMock(return_value=85.0)):
            df_inr, src = await md.get_klines("SOLINR", interval="1h", limit=50, ttl=0.0)
            assert src.endswith("_inr")
            assert abs(float(df_inr["close"].iloc[-1]) - 150.0 * 85.0) < 1e-4

    _run(_case())



def test_inr_pair_paper_vault_execution_and_live_rejection():
    async def _case():
        db = _FakeDB()
        engine._RECENT_TRADE_TS.clear()
        uid = "inr_trader_user"

        await engine.allocate_capital(db, uid, amount=2000.0, currency="INR", mode="PAPER")
        await engine.update_config(
            db,
            uid,
            {
                "selection_mode": "MANUAL",
                "manual_coins": ["BTCINR"],
                "min_entry_score": 55,
                "max_open_positions": 1,
                "use_trade_intelligence": False,
            },
        )
        await engine.control_trader(db, uid, "START")

        btc_inr_price = 90000.0 * engine.INR_PER_USDT
        fake_meta = {"BTCINR": {"symbol": "BTCINR", "name": "Bitcoin", "total_volume": 600_000_000, "price_change_percentage_24h": 3.0}}

        async def _mock_klines(sym, interval="1h", limit=120):
            return (_bullish_df(btc_inr_price if sym.endswith("INR") else 90000.0), "coindcx_inr")

        async def _mock_tickers(syms):
            return ([{"symbol": s, "lastPrice": str(btc_inr_price if s.endswith("INR") else 90000.0)} for s in syms], "coindcx_inr")

        with patch.object(engine.md, "get_klines", side_effect=_mock_klines), \
             patch.object(engine.md, "ticker_24hr", side_effect=_mock_tickers), \
             patch.object(engine, "_get_market_meta_map", AsyncMock(return_value=fake_meta)):
            cycle = await engine.run_trading_cycle(db, uid, manual_trigger=True)
            assert cycle["summary"]["buys"] == 1

            dash = await engine.get_dashboard_state(db, uid, refresh_scanner=False)
            pos = dash["active_positions"][0]
            assert pos["symbol"] == "BTCINR"
            assert abs(pos["average_entry_price"] - btc_inr_price) < 1e-2
            assert abs(pos["current_price_inr"] - btc_inr_price) < 1e-2
            # Vault normalized cost stays strictly within ₹2,000 (~23.53 USDT)
            assert dash["vault"]["invested"]["usdt"] <= dash["vault"]["allocated"]["usdt"] + 1e-4

            # LIVE Binance mode must refuse *INR cleanly instead of faking a fill
            await engine.control_trader(db, uid, "STOP", close_positions=True)
            engine._RECENT_TRADE_TS.clear()
            await ledger_service.post_deposit(db, uid, "USDT", 100.0, deposit_id="dep_inr_live")
            await db.trading_accounts.insert_one({"user_id": uid, "kyc_status": "KYC_APPROVED", "pan_encrypted": "enc_test", "pan_verified": True, "email_verified": True, "mobile_verified": True, "digilocker_verified": True, "digilocker_environment": "production", "liveness_verified": True, "residential_address": {"line1": "1 St"}, "terms_accepted": True})
            from services import crypto_vault
            await db.exchange_settings.insert_one({
                "user_id": uid,
                "exchange": "binance_testnet",
                "api_key": crypto_vault.encrypt_secret("testnet_key_abc"),
                "api_secret": crypto_vault.encrypt_secret("testnet_secret_abc"),
                "enabled": True,
                "withdrawals_enabled": False,
            })
            await engine.allocate_capital(db, uid, amount=50.0, currency="USDT", mode="LIVE")
            await engine.update_config(db, uid, {"execution_mode": "LIVE", "exchange_venue": "binance_testnet"})
            valid_tn_check = {
                "status": "ok",
                "permissions": {"read": True, "spot_trade": True, "withdrawals_enabled": False},
                "account": {"canTrade": True, "balances": [{"asset": "USDT", "free": 50.0, "locked": 0.0}]},
            }
            with patch.object(engine.exchange_adapters, "test_exchange_credentials", AsyncMock(return_value=valid_tn_check)):
                await engine.control_trader(db, uid, "START")

            live_cycle = await engine.run_trading_cycle(db, uid, manual_trigger=True)
            assert live_cycle["summary"]["buys"] == 0
            fails = [a for a in live_cycle["actions"] if a.get("action") == "EXCHANGE_FAILED"]
            assert any(a["symbol"] == "BTCINR" and "INR quote pair" in a.get("reason", "") for a in fails)

    _run(_case())



def test_risk_engine_accepts_inr_and_usdt_pairs():
    from services import risk_engine

    async def _case():
        db = _FakeDB()
        with patch.object(wallet_service, "get_balance", AsyncMock(return_value={"available": 500.0, "locked": 0.0})):
            ok_inr, reason_inr, _ = await risk_engine.check_buy(
                db, "u1", "BTCINR", quote_amount=100.0, score=78,
                stop_loss=7400000.0, take_profit=8100000.0, entry_price=7650000.0, portfolio_value=1000.0,
            )
            ok_usdt, reason_usdt, _ = await risk_engine.check_buy(
                db, "u1", "SUIUSDT", quote_amount=100.0, score=78,
                stop_loss=3.2, take_profit=3.9, entry_price=3.5, portfolio_value=1000.0,
            )
            assert ok_inr, reason_inr
            assert ok_usdt, reason_usdt

    _run(_case())



def test_sell_proceeds_return_to_available_balance_and_reconcile_heals():
    async def _case():
        db = _FakeDB()
        engine._RECENT_TRADE_TS.clear()
        uid = "sell_recover_user"

        await engine.allocate_capital(db, uid, amount=2000.0, currency="INR", mode="PAPER")
        await engine.update_config(
            db,
            uid,
            {
                "selection_mode": "MANUAL",
                "manual_coins": ["MATICUSDT", "TONUSDT"],
                "min_entry_score": 55,
                "max_position_pct": 60.0,
                "max_open_positions": 5,
                "stop_loss_pct": 2.5,
                "take_profit_pct": 5.0,
                "use_trade_intelligence": False,
            },
        )
        await engine.control_trader(db, uid, "START")

        df_map = {
            "MATICUSDT": _bullish_df(0.40),
            "TONUSDT": _bullish_df(1.60),
        }
        fake_meta = {
            "MATICUSDT": {"symbol": "MATICUSDT", "name": "Polygon", "total_volume": 5e8, "price_change_percentage_24h": 2.0},
            "TONUSDT": {"symbol": "TONUSDT", "name": "Toncoin", "total_volume": 5e8, "price_change_percentage_24h": 2.0},
        }

        async def _mock_klines(sym, interval="1h", limit=120):
            return (df_map[sym], "mock")

        async def _mock_tickers(syms):
            return ([{"symbol": s, "lastPrice": str(float(df_map[s]["close"].iloc[-1]))} for s in syms if s in df_map], "mock")

        with patch.object(engine.md, "get_klines", side_effect=_mock_klines), \
             patch.object(engine.md, "ticker_24hr", side_effect=_mock_tickers), \
             patch.object(engine, "_get_market_meta_map", AsyncMock(return_value=fake_meta)):
            cycle = await engine.run_trading_cycle(db, uid, manual_trigger=True)
            assert cycle["summary"]["buys"] == 2

            # Crash MATICUSDT by ~80% -> Stop-Loss sell should return ~20% proceeds to Available Balance
            df_map["MATICUSDT"] = _bullish_df(0.08)
            sell_cycle = await engine.run_trading_cycle(db, uid, manual_trigger=True)
            assert sell_cycle["summary"]["sells"] == 1
            sell_act = next(a for a in sell_cycle["actions"] if a["action"] == "SELL")
            expected_proceeds = sell_act["net_proceeds_usdt"]
            assert expected_proceeds > 0

            dash1 = await engine.get_dashboard_state(db, uid, refresh_scanner=False)
            assert abs(dash1["vault"]["available"]["usdt"] - expected_proceeds) < 1e-3
            assert abs(dash1["vault"]["sell_returned_to_available"]["usdt"] - expected_proceeds) < 1e-3
            completed = dash1["completed_trades"][0]
            assert abs(completed["principal_returned_usdt"] - expected_proceeds) < 1e-3
            assert completed["profit_to_vault_usdt"] == 0.0

            # Simulate stale/corrupted vault available_balance_usdt=0.0 (e.g. from race) -> reconcile must self-heal
            await db.ai_trader_vaults.update_one(
                {"user_id": uid, "mode": "PAPER"},
                {"$set": {"available_balance_usdt": 0.0}},
            )
            dash2 = await engine.get_dashboard_state(db, uid, refresh_scanner=False)
            assert abs(dash2["vault"]["available"]["usdt"] - expected_proceeds) < 1e-3

    _run(_case())


def test_multi_trade_scaling_up_to_ten_slots_without_hidden_cap():
    """Verify ₹50,000 budget with 10% per-coin & 10 open slots fills all 10 slots securely without hitting a hidden 5-slot cap."""
    async def _case():
        db = _FakeDB()
        uid = "u_scale10"
        coins = [
            "BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "ADAUSDT",
            "LTCUSDT", "TRXUSDT", "TONUSDT", "DOGEUSDT", "DOTUSDT", "UNIUSDT",
        ]
        await engine.allocate_capital(db, uid, amount=50000.0, currency="INR", mode="PAPER")
        await engine.update_config(
            db,
            uid,
            {
                "selection_mode": "MANUAL",
                "manual_coins": coins,
                "min_entry_score": 55,
                "max_position_pct": 10.0,
                "max_open_positions": 10,
                "stop_loss_pct": 1.5,
                "take_profit_pct": 1.0,
                "use_trade_intelligence": False,
            },
        )
        await engine.control_trader(db, uid, "START")

        df_map = {s: _bullish_df(10.0 + i) for i, s in enumerate(coins)}
        meta_map = {s: {"symbol": s, "name": s, "total_volume": 5e8, "price_change_percentage_24h": 2.5} for s in coins}

        async def _mock_klines(sym, interval="1h", limit=120):
            return (df_map[sym], "mock")

        async def _mock_tickers(syms):
            return ([{"symbol": s, "lastPrice": str(float(df_map[s]["close"].iloc[-1]))} for s in syms if s in df_map], "mock")

        with patch.object(engine.md, "get_klines", side_effect=_mock_klines), \
             patch.object(engine.md, "ticker_24hr", side_effect=_mock_tickers), \
             patch.object(engine, "_get_market_meta_map", AsyncMock(return_value=meta_map)):
            cycle = await engine.run_trading_cycle(db, uid, manual_trigger=True)
            assert cycle["summary"]["buys"] == 10, f"Expected 10 buys, got {cycle}"
            dash = await engine.get_dashboard_state(db, uid, refresh_scanner=False)
            assert len(dash["active_positions"]) == 10
            assert dash["vault"]["allocated"]["inr"] == 50000.0
            assert dash["vault"]["available"]["usdt"] < 0.05

    _run(_case())


def test_pre_start_live_validation_blocks_insecure_keys_and_activates_verified():
    """Step 6 validation must block missing KYC/withdrawals-enabled keys before START, and pass when verified."""
    async def _case():
        db = _FakeDB()
        uid = "u_live_gate"
        await ledger_service.post_deposit(db, uid, "USDT", 200.0, deposit_id="dep_live_gate")
        await engine.allocate_capital(db, uid, amount=10000.0, currency="INR", mode="LIVE")
        await engine.update_config(
            db,
            uid,
            {
                "execution_mode": "LIVE",
                "exchange_venue": "binance_testnet",
                "selection_mode": "AUTO",
                "stop_loss_pct": 2.0,
                "take_profit_pct": 4.0,
                "max_open_positions": 5,
            },
        )

        # 1) Block START when KYC is not approved
        with patch("services.trading_account_service.check_live_trading_allowed", AsyncMock(return_value=(False, "KYC_PENDING", "Complete KYC before LIVE trading"))):
            with pytest.raises(ValueError, match="Complete KYC"):
                await engine.control_trader(db, uid, "START")
        cfg_after = await engine.get_or_create_config(db, uid)
        assert cfg_after["status"] == "STOPPED"

        # 2) Store encrypted key in exchange_settings
        from services import crypto_vault
        await db.exchange_settings.insert_one(
            {
                "user_id": uid,
                "exchange": "binance_testnet",
                "api_key": crypto_vault.encrypt_secret("test_api_key_123456"),
                "api_secret": crypto_vault.encrypt_secret("test_api_secret_123456"),
                "enabled": True,
                "withdrawals_enabled": False,
            }
        )

        # Block START when live exchange reports withdrawals enabled
        withdraw_risk_res = {
            "status": "ok",
            "permissions": {"read": True, "spot_trade": True, "withdrawals_enabled": True},
            "account": {"canTrade": True, "balances": [{"asset": "USDT", "free": 120.0, "locked": 0.0}]},
        }
        with patch("services.trading_account_service.check_live_trading_allowed", AsyncMock(return_value=(True, "ACCOUNT_ACTIVE", "ok"))), \
             patch.object(engine.exchange_adapters, "test_exchange_credentials", AsyncMock(return_value=withdraw_risk_res)):
            with pytest.raises(ValueError, match="withdrawals"):
                await engine.control_trader(db, uid, "START")

        # 3) Pass START when KYC approved, trade-only key verified, withdrawals disabled, and USDT free >= MIN_LIVE_TRADE_USDT
        valid_live_res = {
            "status": "ok",
            "permissions": {"read": True, "spot_trade": True, "withdrawals_enabled": False},
            "account": {"canTrade": True, "balances": [{"asset": "USDT", "free": 120.0, "locked": 0.0}]},
        }
        with patch("services.trading_account_service.check_live_trading_allowed", AsyncMock(return_value=(True, "ACCOUNT_ACTIVE", "ok"))), \
             patch.object(engine.exchange_adapters, "test_exchange_credentials", AsyncMock(return_value=valid_live_res)):
            started = await engine.control_trader(db, uid, "START")
            assert started["config"]["status"] == "ACTIVE"
            assert started["config"]["last_validation"]["status"] == "PASSED"
            dash = await engine.get_dashboard_state(db, uid, refresh_scanner=False)
            assert dash["readiness"]["ready_to_start"] is True

    _run(_case())


def test_independent_24_7_headless_scheduler_and_worker_heartbeat():
    """Verify 24/7 loop runs active & stop-monitored traders headless and records worker heartbeat."""
    async def _case():
        db = _FakeDB()
        await db.ai_trader_configs.insert_one(
            {
                "user_id": "u_active",
                "status": "ACTIVE",
                "execution_mode": "PAPER",
                "stop_exit_monitoring": False,
            }
        )
        await db.ai_trader_configs.insert_one(
            {
                "user_id": "u_stopped_monitored",
                "status": "STOPPED",
                "execution_mode": "PAPER",
                "stop_exit_monitoring": True,
            }
        )
        await db.ai_trader_positions.insert_one(
            {
                "id": "p1",
                "user_id": "u_stopped_monitored",
                "mode": "PAPER",
                "symbol": "BTCUSDT",
                "quantity": 0.01,
                "status": "OPEN",
            }
        )

        called_users = []

        async def _fake_cycle(_db, uid, manual_trigger=False):
            called_users.append((uid, manual_trigger))
            return {"status": "ok"}

        with patch.object(engine, "run_trading_cycle", side_effect=_fake_cycle):
            stats = await engine.run_all_active_scheduled_traders(db, return_stats=True)
            assert stats["ran"] == 2
            assert stats["active_traders"] == 1
            assert stats["paused_monitored"] == 1
            assert ("u_active", False) in called_users
            assert ("u_stopped_monitored", False) in called_users

        await engine.record_worker_heartbeat(
            db,
            worker_mode="worker",
            worker_id="cloud-worker-1",
            cycles_completed=4,
            active_traders_count=1,
            paused_monitored_count=1,
            active_bots_count=2,
        )
        ws = await engine.get_worker_status(db)
        assert ws["online"] is True
        assert ws["worker_mode"] == "worker"
        assert ws["cycles_completed"] == 4
        assert ws["safe_to_close_browser"] is True

    _run(_case())


def test_signal_isolation_sell_sl_orientation_and_15_slots():
    """Foreign users' signal_runs must not leak; SELL override must orient SL/TP; 15 slots fill cleanly at 6.5% per coin."""
    async def _case():
        db = _FakeDB()
        uid = "u_15slots"
        engine._RECENT_TRADE_TS.clear()

        # Foreign user left a stale HOLD/NO TRADE signal on BNBUSDT — must NOT leak to uid!
        await db.signal_runs.insert_one({
            "id": "foreign_bnb",
            "user_id": "other_user",
            "symbol": "BNBUSDT",
            "results": [{"signal": {"action": "HOLD", "confidence": 0.50}, "trade_intelligence": {"decision_engine": {"trade_score": 45, "verdict": "NO TRADE"}}}],
            "created_at": engine._now_iso(),
        })
        # User's own SELL override on LTCUSDT must orient SL above entry cleanly (no invalid SL risk rejection)
        await db.signal_runs.insert_one({
            "id": "own_ltc_sell",
            "user_id": uid,
            "symbol": "LTCUSDT",
            "results": [{"signal": {"action": "SELL", "confidence": 0.85}, "trade_intelligence": {"decision_engine": {"trade_score": 78, "verdict": "TRADE"}}}],
            "created_at": engine._now_iso(),
        })

        coins = [
            "BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT",
            "ADAUSDT", "DOGEUSDT", "TRXUSDT", "TONUSDT", "SUIUSDT",
            "AVAXUSDT", "LINKUSDT", "DOTUSDT", "UNIUSDT", "NEARUSDT",
            "APTUSDT", "LTCUSDT",
        ]
        await engine.allocate_capital(db, uid, amount=50000.0, currency="INR", mode="PAPER")
        await engine.update_config(
            db,
            uid,
            {
                "selection_mode": "MANUAL",
                "manual_coins": coins,
                "min_entry_score": 55,
                "max_position_pct": 6.5,
                "max_open_positions": 15,
                "stop_loss_pct": 2.0,
                "take_profit_pct": 2.0,
                "use_trade_intelligence": True,
            },
        )
        await engine.control_trader(db, uid, "START")

        df_map = {s: _bullish_df(15.0 + i) for i, s in enumerate(coins)}
        meta_map = {s: {"symbol": s, "name": s, "total_volume": 6e8, "price_change_percentage_24h": 3.0} for s in coins}

        async def _mock_klines(sym, interval="1h", limit=120):
            return (df_map[sym], "mock")

        async def _mock_tickers(syms):
            return ([{"symbol": s, "lastPrice": str(float(df_map[s]["close"].iloc[-1]))} for s in syms if s in df_map], "mock")

        with patch.object(engine.md, "get_klines", side_effect=_mock_klines), \
             patch.object(engine.md, "ticker_24hr", side_effect=_mock_tickers), \
             patch.object(engine, "_get_market_meta_map", AsyncMock(return_value=meta_map)):
            cycle = await engine.run_trading_cycle(db, uid, manual_trigger=True)

            # LTCUSDT got own SELL override -> signal is SELL with valid SL (> entry), NOT bogus Risk validation failure
            ltc_ev = next(r for r in cycle["scanner"] if r["symbol"] == "LTCUSDT")
            assert ltc_ev["signal"] == "SELL"
            assert ltc_ev["stop_loss"] > ltc_ev["price"]

            # Foreign user's BNBUSDT signal did NOT block uid's BNBUSDT!
            bnb_ev = next(r for r in cycle["scanner"] if r["symbol"] == "BNBUSDT")
            assert bnb_ev["signal"] == "BUY"

            # All 15 slots filled cleanly inside ₹50,000 budget!
            assert cycle["summary"]["buys"] == 15
            dash = await engine.get_dashboard_state(db, uid, refresh_scanner=False)
            assert len(dash["active_positions"]) == 15

    _run(_case())





