"""Strict Paper vs Live Environment Isolation Tests."""
import asyncio
import uuid
from unittest.mock import AsyncMock, patch

import pandas as pd
from fastapi.testclient import TestClient

from server import app, db


def _create_user(client):
    email = f"iso-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Isolation Tester",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r.status_code == 200
    b = r.json()
    return email, b["user"]["id"], b["token"]


def _df(px: float):
    return pd.DataFrame([
        {"open_time": pd.Timestamp("2026-12-21", tz="UTC"), "open": px, "high": px, "low": px, "close": px, "volume": 100.0}
    ])


def test_paper_trading_strictly_isolated_from_live_and_tracks_real_sim_pnl():
    client = TestClient(app)
    email, uid, token = _create_user(client)
    hdr = {"Authorization": f"Bearer {token}"}

    # 1. Add $500k simulated cash — total_pnl MUST remain $0.00 (never inflated!)
    r_add = client.post("/api/paper/add-funds", headers=hdr, json={"amount": 500_000.0})
    assert r_add.status_code == 200
    assert r_add.json()["total_deposited"] == 1_500_000.0

    with patch("api.paper.md.get_klines", new=AsyncMock(return_value=(_df(100.0), "mock_feed"))):
        p0 = client.get("/api/paper/portfolio", headers=hdr).json()
        assert p0["environment"] == "PAPER"
        assert p0["is_simulated"] is True
        assert p0["total_pnl"] == 0.0
        assert p0["total_deposited"] == 1_500_000.0

        # 2. LIMIT BUY below market rejected cleanly
        lim_bad = client.post(
            "/api/paper/order",
            headers=hdr,
            json={"symbol": "BTCUSDT", "side": "BUY", "order_type": "LIMIT", "limit_price": 90.0, "quote_amount": 1000.0},
        )
        assert lim_bad.status_code == 400

        # 3. Simulated MARKET BUY @ $100 with $1000 -> fee $1.00
        b = client.post("/api/paper/order", headers=hdr, json={"symbol": "BTCUSDT", "side": "BUY", "quote_amount": 1000.0})
        assert b.status_code == 200
        assert b.json()["environment"] == "PAPER"
        assert abs(b.json()["fee"] - 1.0) < 1e-4

    # 4. Inject a LIVE trade and a TESTNET trade into db.trades — must NOT leak into PAPER!
    live_id = str(uuid.uuid4())
    tn_id = str(uuid.uuid4())
    asyncio.run(db.trades.insert_one({
        "id": live_id, "user_id": uid, "environment": "LIVE", "symbol": "ETHUSDT", "side": "SELL",
        "quantity": 1.0, "price": 2000.0, "fee": 2.0, "realized_pnl": 500.0, "source": "AI_TRADER_LIVE",
        "created_at": "2026-12-21T10:00:00+00:00",
    }))
    asyncio.run(db.trades.insert_one({
        "id": tn_id, "user_id": uid, "environment": "TESTNET", "symbol": "SOLUSDT", "side": "SELL",
        "quantity": 5.0, "price": 100.0, "fee": 0.0, "realized_pnl": 99.0, "source": "binance_testnet",
        "created_at": "2026-12-21T10:01:00+00:00",
    }))

    # 5. Simulated SELL @ $120 (realized profit net of sell fee)
    with patch("api.paper.md.get_klines", new=AsyncMock(return_value=(_df(120.0), "mock_feed"))):
        s = client.post("/api/paper/order", headers=hdr, json={"symbol": "BTCUSDT", "side": "SELL", "quantity": 10.0})
        assert s.status_code == 200
        assert s.json()["environment"] == "PAPER"
        # Gross profit = (120-100)*10 = 200; sell fee = 1.2 -> realized = 198.8
        assert abs(s.json()["realized_pnl"] - 198.8) < 1e-3

        p1 = client.get("/api/paper/portfolio", headers=hdr).json()
        # Only PAPER fees ($1.00 + $1.20 = $2.20), NEVER LIVE's $2.00 or +$500 PnL!
        assert abs(p1["total_fees"] - 2.2) < 1e-2
        assert abs(p1["realized_pnl"] - 198.8) < 1e-2

    tr_list = client.get("/api/paper/trades", headers=hdr).json()["trades"]
    assert len(tr_list) == 2
    assert all(t.get("environment") == "PAPER" for t in tr_list)

    # 6. Reset PAPER must delete ONLY PAPER trades and PRESERVE LIVE + TESTNET trades!
    rst = client.post("/api/paper/reset", headers=hdr)
    assert rst.status_code == 200
    assert rst.json()["deleted_paper_trades"] == 2

    remaining_live = asyncio.run(db.trades.find_one({"id": live_id}, {"_id": 0}))
    remaining_tn = asyncio.run(db.trades.find_one({"id": tn_id}, {"_id": 0}))
    assert remaining_live is not None and remaining_tn is not None

    # Clean up test records & temp user
    asyncio.run(db.trades.delete_many({"user_id": uid}))
    client.request("DELETE", "/api/auth/account", headers=hdr, json={"confirm_email": email})
