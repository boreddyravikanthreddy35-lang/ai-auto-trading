"""Tests for Live Market Terminal upgrades: VWAP/BB/MACD, depth/trades, alert conditions."""
import uuid
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from server import app
from services.indicators import compute_indicators, compute_indicator_series


def test_indicators_include_vwap_bb_and_macd_hist():
    ts = pd.date_range("2026-12-01", periods=60, freq="h", tz="UTC")
    close = np.linspace(100, 130, 60) + np.sin(np.linspace(0, 6, 60)) * 2
    df = pd.DataFrame({
        "open_time": ts,
        "open": close - 0.5,
        "high": close + 1.0,
        "low": close - 1.0,
        "close": close,
        "volume": np.linspace(1000, 2000, 60),
    })
    ind = compute_indicators(df)
    assert ind["vwap"] is not None and ind["vwap"] > 0
    assert ind["bb_upper"] > ind["bb_mid"] > ind["bb_lower"]

    ser = compute_indicator_series(df)
    assert len(ser["vwap"]) == 60
    assert len(ser["bb_upper"]) > 30
    assert len(ser["macd_hist"]) == 60
    assert all(isinstance(p["time"], int) and p["time"] > 1_700_000_000 for p in ser["vwap"])


def test_order_book_and_trades_endpoints():
    client = TestClient(app)
    r_d = client.get("/api/market/depth", params={"symbol": "BTCUSDT", "limit": 10})
    assert r_d.status_code == 200
    d = r_d.json()
    assert "available" in d and "bids" in d and "asks" in d

    r_t = client.get("/api/market/trades", params={"symbol": "BTCUSDT", "limit": 10})
    assert r_t.status_code == 200
    t = r_t.json()
    assert "available" in t and "trades" in t


def test_live_catalog_returns_signalforge_brand_and_full_breadth():
    client = TestClient(app)
    r_small = client.get("/api/market/live", params={"scope": "all", "limit": 10})
    r_big = client.get("/api/market/live", params={"scope": "all", "limit": 100})
    assert r_small.status_code == 200 and r_big.status_code == 200
    ds, db = r_small.json(), r_big.json()
    assert ds["source"] == "signalforge_unified"
    assert db["source"] == "signalforge_unified"
    assert ds["breadth"]["total"] == db["breadth"]["total"] == ds["total_count"]
    assert ds["breadth"]["up"] + ds["breadth"]["down"] == ds["breadth"]["total"]
    assert ds["breadth"]["top_gainer"] is not None
    assert ds["breadth"]["top_loser"] is not None


def test_upgraded_alerts_crud_and_conditions():
    client = TestClient(app)
    email = f"alert-{uuid.uuid4().hex[:8]}@example.com"
    r_su = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Alert Tester",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r_su.status_code == 200
    hdr = {"Authorization": f"Bearer {r_su.json()['token']}"}

    # Invalid condition rejected
    r_bad = client.post("/api/watch/alerts", headers=hdr, json={"symbol": "BTCUSDT", "condition": "invalid", "threshold": 100})
    assert r_bad.status_code == 400

    # Valid pct_change_up alert
    r_ok = client.post("/api/watch/alerts", headers=hdr, json={"symbol": "BTCUSDT", "condition": "pct_change_up", "threshold": 5.5, "enabled": True})
    assert r_ok.status_code == 200
    aid = r_ok.json()["id"]
    assert r_ok.json()["enabled"] is True

    # Pause/edit alert
    r_p = client.patch(f"/api/watch/alerts/{aid}", headers=hdr, json={"enabled": False, "threshold": 7.0})
    assert r_p.status_code == 200
    assert r_p.json()["enabled"] is False
    assert r_p.json()["threshold"] == 7.0

    # Delete alert + cleanup user
    assert client.delete(f"/api/watch/alerts/{aid}", headers=hdr).status_code == 200
    assert client.request("DELETE", "/api/auth/account", headers=hdr, json={"confirm_email": email}).status_code == 200
