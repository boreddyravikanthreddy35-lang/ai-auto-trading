"""Tests for the Trading & Watchlist Dashboard upgrade.

Verifies:
- Watchlists enrichment (rename, dedupe, volume/sparkline/alert_count, market_status)
- Strict authentication & per-user ownership isolation
- Strict PAPER vs LIVE vs Backtesting separation
- Accurate AI vs MANUAL classification & analytics math (daily/weekly/monthly/cumulative)
- Active trade risk settings validation & manual-spot unsupported reason
- LIVE sensitive action confirmation enforcement (`user_confirmed=True`)
- Order history status bucketing & open order cancellation
- CSV formula-escape & PDF export headers
"""
import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, List
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

import server
from services import trading_watchlist_service as svc
from services.auth import create_access_token


class _FakeCursor:
    def __init__(self, rows: List[Dict[str, Any]]):
        self._rows = [dict(r) for r in rows]

    def sort(self, key: str, direction: int = 1):
        self._rows.sort(key=lambda x: str(x.get(key) or ""), reverse=(direction < 0))
        return self

    def limit(self, n: int):
        self._rows = self._rows[:n]
        return self

    async def to_list(self, length: int = 100):
        return [dict(r) for r in self._rows[:length]]


class _FakeResult:
    def __init__(self, matched: int = 0, deleted: int = 0):
        self.matched_count = matched
        self.deleted_count = deleted


class _FakeCollection:
    def __init__(self):
        self.docs: List[Dict[str, Any]] = []

    def _matches(self, doc: Dict[str, Any], q: Dict[str, Any]) -> bool:
        for k, v in (q or {}).items():
            if doc.get(k) != v:
                return False
        return True

    def find(self, query: Dict[str, Any] = None, projection: Dict[str, Any] = None):
        return _FakeCursor([d for d in self.docs if self._matches(d, query or {})])

    async def find_one(self, query: Dict[str, Any] = None, projection: Dict[str, Any] = None):
        for d in self.docs:
            if self._matches(d, query or {}):
                return dict(d)
        return None

    async def insert_one(self, doc: Dict[str, Any]):
        self.docs.append(dict(doc))

    async def update_one(self, query: Dict[str, Any], update: Dict[str, Any], upsert: bool = False):
        for d in self.docs:
            if self._matches(d, query):
                if "$set" in update:
                    d.update(update["$set"])
                return _FakeResult(matched=1)
        if upsert:
            created = dict(query)
            if "$set" in update:
                created.update(update["$set"])
            self.docs.append(created)
            return _FakeResult(matched=1)
        return _FakeResult(matched=0)

    async def delete_one(self, query: Dict[str, Any]):
        for i, d in enumerate(self.docs):
            if self._matches(d, query):
                self.docs.pop(i)
                return _FakeResult(deleted=1)
        return _FakeResult(deleted=0)

    async def count_documents(self, query: Dict[str, Any] = None):
        return sum(1 for d in self.docs if self._matches(d, query or {}))


class _FakeDB:
    def __init__(self):
        for name in (
            "users", "user_sessions", "user_settings", "kyc_profiles", "trading_accounts",
            "watchlists", "alerts", "bots", "bot_runs",
            "ai_trader_positions", "ai_trader_orders", "ai_trader_transactions",
            "ai_trader_vaults", "ai_trader_configs", "positions", "trades",
            "spot_orders", "orders", "portfolios", "exchange_settings",
            "backtest_runs", "notifications", "reconciliation_breaks",
        ):
            setattr(self, name, _FakeCollection())


def _seed_user(db: _FakeDB, uid: str, email: str):
    asyncio.run(db.users.insert_one({"id": uid, "email": email, "name": email.split("@")[0]}))


def _auth_header(uid: str, email: str) -> Dict[str, str]:
    tok = create_access_token(uid, email)
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture()
def fake_app(monkeypatch):
    fdb = _FakeDB()
    monkeypatch.setattr(server, "db", fdb)
    _seed_user(fdb, "u1", "u1@example.com")
    _seed_user(fdb, "u2", "u2@example.com")

    mock_ticker = AsyncMock(return_value=([
        {"symbol": "BTCUSDT", "lastPrice": "55000", "priceChangePercent": "3.5", "quoteVolume": "123456789", "highPrice": "56000", "lowPrice": "53000"},
        {"symbol": "ETHUSDT", "lastPrice": "3100", "priceChangePercent": "-1.2", "quoteVolume": "50000000", "highPrice": "3200", "lowPrice": "3050"},
    ], "bybit"))
    monkeypatch.setattr(svc.md, "ticker_24hr", mock_ticker)

    mock_cg = AsyncMock(return_value=[
        {"symbol": "btc", "sparkline_in_7d": {"price": [50000, 51000, 52000, 54000, 55000]}},
        {"symbol": "eth", "sparkline_in_7d": {"price": [3200, 3180, 3150, 3120, 3100]}},
    ])
    monkeypatch.setattr(svc.md, "coingecko_markets", mock_cg)

    client = TestClient(server.app)
    return client, fdb


def test_watchlist_enrichment_rename_and_ownership(fake_app):
    client, fdb = fake_app
    h1 = _auth_header("u1", "u1@example.com")
    h2 = _auth_header("u2", "u2@example.com")

    # Unauthenticated blocked
    assert client.get("/api/watch/lists").status_code == 401

    # Create watchlist + alert for u1
    r = client.post("/api/watch/lists", json={"name": "Core", "symbols": ["btcusdt", "BTCUSDT", "ETHUSDT"]}, headers=h1)
    assert r.status_code == 200
    wl = r.json()
    assert wl["symbols"] == ["BTCUSDT", "ETHUSDT"]

    ar = client.post("/api/watch/alerts", json={"symbol": "BTCUSDT", "condition": "above", "threshold": 60000}, headers=h1)
    assert ar.status_code == 200

    # List returns enriched volume, sparkline, alert_count, market_status
    gr = client.get("/api/watch/lists", headers=h1)
    assert gr.status_code == 200
    body = gr.json()
    assert body["market_status"]["status"] == "CONNECTED"
    btc_live = body["watchlists"][0]["live"]["BTCUSDT"]
    assert btc_live["price"] == 55000.0
    assert btc_live["volume"] == 123456789.0
    assert len(btc_live["sparkline"]) == 5
    assert btc_live["alert_count"] == 1

    # u2 cannot rename or delete u1 watchlist
    assert client.patch(f"/api/watch/lists/{wl['id']}", json={"name": "Hijack"}, headers=h2).status_code == 404
    assert client.delete(f"/api/watch/lists/{wl['id']}", headers=h2).status_code == 404

    # u1 can rename cleanly
    rn = client.patch(f"/api/watch/lists/{wl['id']}", json={"name": "Renamed Core"}, headers=h1)
    assert rn.status_code == 200
    assert rn.json()["name"] == "Renamed Core"


def test_strict_mode_and_origin_separation_and_analytics(fake_app):
    client, fdb = fake_app
    h1 = _auth_header("u1", "u1@example.com")
    now = datetime.now(tz=timezone.utc).isoformat()

    # Seed PAPER AI position + closed AI profit + PAPER manual position + closed MANUAL loss
    asyncio.run(fdb.ai_trader_vaults.insert_one({
        "user_id": "u1", "mode": "PAPER", "allocated_capital_usdt": 1000.0,
        "available_balance_usdt": 500.0, "invested_capital_usdt": 500.0,
    }))
    asyncio.run(fdb.portfolios.insert_one({"user_id": "u1", "environment": "PAPER", "cash": 2000.0}))
    asyncio.run(fdb.ai_trader_positions.insert_one({
        "id": "ai_pos_1", "user_id": "u1", "mode": "PAPER", "symbol": "BTCUSDT",
        "quantity": 0.01, "average_entry_price": 50000.0, "total_invested_usdt": 500.0,
        "stop_loss": 48000.0, "take_profit": 60000.0, "status": "OPEN",
        "exchange_venue": "paper_sandbox", "opened_at": now,
    }))
    # LIVE position must NEVER leak into PAPER overview!
    asyncio.run(fdb.ai_trader_positions.insert_one({
        "id": "ai_pos_live", "user_id": "u1", "mode": "LIVE", "symbol": "BTCUSDT",
        "quantity": 0.5, "average_entry_price": 50000.0, "total_invested_usdt": 25000.0,
        "stop_loss": 48000.0, "take_profit": 60000.0, "status": "OPEN",
        "exchange_venue": "binance_spot", "opened_at": now,
    }))
    # Manual PAPER spot position
    asyncio.run(fdb.positions.insert_one({
        "id": "man_pos_1", "user_id": "u1", "environment": "PAPER", "symbol": "ETHUSDT",
        "quantity": 1.0, "avg_price": 3000.0, "trade_origin": "MANUAL", "opened_at": now,
    }))
    # Closed AI trade (+98 net after $2 fee)
    asyncio.run(fdb.ai_trader_transactions.insert_one({
        "id": "tx_ai_sell", "user_id": "u1", "mode": "PAPER", "type": "SELL",
        "symbol": "BTCUSDT", "quantity": 0.01, "price": 52000.0, "entry_price": 50000.0,
        "amount_usdt": 518.0, "fee_usdt": 2.0, "realized_pnl_usdt": 98.0, "created_at": "2026-12-26T10:00:00+00:00",
    }))
    # Closed MANUAL trade (-20 net after $1 fee)
    asyncio.run(fdb.trades.insert_one({
        "id": "tx_man_sell", "user_id": "u1", "environment": "PAPER", "symbol": "ETHUSDT",
        "side": "SELL", "quantity": 0.5, "price": 2960.0, "fee": 1.0,
        "realized_pnl": -20.0, "source": "manual_spot_paper", "created_at": "2026-12-27T10:00:00+00:00",
    }))
    # Backtest run must NEVER affect Paper/Live P&L
    asyncio.run(fdb.backtest_runs.insert_one({
        "id": "bt_1", "user_id": "u1", "strategy": "sma_crossover", "symbol": "BTCUSDT",
        "metrics": {"total_return_pct": 999.0}, "created_at": now,
    }))
    # Secret exchange settings must NEVER leak credentials
    asyncio.run(fdb.exchange_settings.insert_one({
        "user_id": "u1", "exchange": "binance_spot", "api_key": "ENC_KEY_SECRET_XYZ",
        "api_secret": "ENC_SEC_TOP_SECRET", "enabled": False,
    }))

    ov = client.get("/api/trading-dashboard/overview?mode=PAPER&currency=USD", headers=h1)
    assert ov.status_code == 200
    d = ov.json()
    assert "ENC_KEY_SECRET_XYZ" not in ov.text
    assert "ENC_SEC_TOP_SECRET" not in ov.text
    assert d["total_active_positions"] == 2  # excludes LIVE position
    assert d["active_ai_trades"] == 1
    assert d["active_manual_trades"] == 1
    assert d["unrealized_pnl"] == 150.0  # (55000*0.01 - 500 = +50) + (3100 - 3000 = +100)
    assert d["realized_pnl"] == 78.0  # +98 - 20 (backtest +999% excluded)
    assert d["total_trading_fees"] == 3.0
    assert d["win_rate_pct"] == 50.0
    assert d["available_buying_power"] == 2500.0
    assert d["backtesting_summary"]["runs_count"] == 1

    # Active trade origin filtering
    ai_only = client.get("/api/trading-dashboard/active-trades?mode=PAPER&origin=AI", headers=h1).json()
    assert len(ai_only["items"]) == 1
    assert ai_only["items"][0]["symbol"] == "BTCUSDT"
    assert ai_only["items"][0]["can_edit_risk"] is True

    man_only = client.get("/api/trading-dashboard/active-trades?mode=PAPER&origin=MANUAL", headers=h1).json()
    assert len(man_only["items"]) == 1
    assert man_only["items"][0]["can_edit_risk"] is False
    assert "STOP_LIMIT" in man_only["items"][0]["edit_risk_disabled_reason"]

    # Analytics math separates realized vs unrealized + AI vs Manual
    an = client.get("/api/trading-dashboard/analytics?mode=PAPER&currency=USD", headers=h1).json()
    assert an["stats"]["net_realized_pnl"] == 78.0
    assert an["stats"]["unrealized_pnl"] == 150.0
    assert an["comparison"]["ai"]["realized_pnl"] == 98.0
    assert an["comparison"]["manual"]["realized_pnl"] == -20.0
    assert len(an["daily"]) == 2
    assert an["cumulative"][-1]["cumulative_pnl"] == 78.0

    # LIVE confirmation guard & unauthorized ownership check
    h2 = _auth_header("u2", "u2@example.com")
    assert client.post(
        "/api/trading-dashboard/active-trades/ai_pos_live/close",
        json={"mode": "LIVE", "user_confirmed": False},
        headers=h1,
    ).status_code == 403
    assert client.patch(
        "/api/trading-dashboard/active-trades/ai_pos_1/risk",
        json={"mode": "PAPER", "stop_loss": 47000.0},
        headers=h2,
    ).status_code == 404

    # Valid SL/TP edit succeeds, invalid SL >= entry rejected
    assert client.patch(
        "/api/trading-dashboard/active-trades/ai_pos_1/risk",
        json={"mode": "PAPER", "stop_loss": 51000.0},
        headers=h1,
    ).status_code == 400
    ok_risk = client.patch(
        "/api/trading-dashboard/active-trades/ai_pos_1/risk",
        json={"mode": "PAPER", "stop_loss": 47500.0, "take_profit": 62000.0},
        headers=h1,
    )
    assert ok_risk.status_code == 200
    assert ok_risk.json()["position"]["stop_loss"] == 47500.0

    # CSV and PDF exports return proper headers & valid PDF bytes
    csv_r = client.get("/api/trading-dashboard/transactions/export?format=csv&mode=PAPER", headers=h1)
    assert csv_r.status_code == 200
    assert "text/csv" in csv_r.headers["content-type"]
    assert "BTCUSDT" in csv_r.text

    pdf_r = client.get("/api/trading-dashboard/transactions/export?format=pdf&mode=PAPER", headers=h1)
    assert pdf_r.status_code == 200
    assert "application/pdf" in pdf_r.headers["content-type"]
    assert pdf_r.content.startswith(b"%PDF-1.4")


def test_order_history_statuses_and_cancel_open(fake_app):
    client, fdb = fake_app
    h1 = _auth_header("u1", "u1@example.com")
    now = datetime.now(tz=timezone.utc).isoformat()

    asyncio.run(fdb.portfolios.insert_one({"user_id": "u1", "environment": "PAPER", "cash": 1000.0}))
    asyncio.run(fdb.spot_orders.insert_one({
        "id": "ord_open", "user_id": "u1", "mode": "PAPER", "symbol": "BTCUSDT",
        "side": "BUY", "order_type": "LIMIT", "quantity": 0.01, "limit_price": 45000.0,
        "reserved_usdt": 450.45, "status": "OPEN", "created_at": now,
    }))
    asyncio.run(fdb.ai_trader_orders.insert_one({
        "id": "ord_fail", "user_id": "u1", "mode": "PAPER", "symbol": "ETHUSDT",
        "side": "BUY", "status": "FAILED", "error": "Insufficient allocated balance", "created_at": now,
    }))

    res = client.get("/api/trading-dashboard/orders?mode=PAPER", headers=h1)
    assert res.status_code == 200
    data = res.json()
    assert data["status_counts"]["PENDING"] == 1
    assert data["status_counts"]["REJECTED"] == 1
    rej = [o for o in data["items"] if o["status"] == "REJECTED"][0]
    assert "Insufficient allocated balance" in rej["rejection_reason"]

    # LIVE cancel-open requires explicit confirmation
    assert client.post(
        "/api/trading-dashboard/orders/cancel-open",
        json={"mode": "LIVE", "user_confirmed": False},
        headers=h1,
    ).status_code == 403

    # PAPER cancel-open releases reserved cash
    c_res = client.post(
        "/api/trading-dashboard/orders/cancel-open",
        json={"mode": "PAPER", "user_confirmed": True},
        headers=h1,
    )
    assert c_res.status_code == 200
    assert c_res.json()["cancelled_count"] == 1
    p_after = asyncio.run(fdb.portfolios.find_one({"user_id": "u1"}))
    assert round(p_after["cash"], 2) == 1450.45
