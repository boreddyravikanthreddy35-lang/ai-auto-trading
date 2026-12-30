"""Tests for Enterprise Autonomous Crypto Trading Platform upgrades."""
import asyncio
import uuid
import pandas as pd
from fastapi.testclient import TestClient

from server import app, db
from services.indicators import compute_indicators
from services.exchange_adapters import SUPPORTED_EXCHANGES
from services.risk_engine import evaluate_enterprise_risk
from services.trade_intelligence import build_full_trade_intelligence
from api.auth_routes import CURRENT_POLICY_VERSION


def _create_user(client):
    email = f"ent-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Enterprise Tester",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r.status_code == 200
    b = r.json()
    return email, b["user"]["id"], b["token"]


def _bars(n: int = 210):
    rows = []
    for i in range(n):
        c = 100.0 + i * 0.4
        rows.append({
            "open_time": pd.Timestamp("2026-11-01", tz="UTC") + pd.Timedelta(hours=i),
            "open": c - 0.1,
            "high": c + 1.0,
            "low": c - 1.0,
            "close": c,
            "volume": 10_000.0 + i * 50,
        })
    return pd.DataFrame(rows)


def test_indicators_include_ema_9_21_50_200_and_adx():
    ind = compute_indicators(_bars(210))
    for k in ("ema_9", "ema_21", "ema_50", "ema_200", "adx_14", "plus_di", "minus_di"):
        assert ind.get(k) is not None, f"Missing indicator {k}"
    assert ind["ema_9"] > ind["ema_21"] > ind["ema_50"] > ind["ema_200"]
    assert 0 <= ind["adx_14"] <= 100


def test_supported_exchanges_include_binance_coindcx_okx_with_own_brand_names():
    for key in ("binance_spot", "binance_testnet", "coindcx", "okx"):
        assert key in SUPPORTED_EXCHANGES
        assert SUPPORTED_EXCHANGES[key]["name"].startswith("SignalForge")


def test_six_tier_decision_envelope_and_policy_version():
    assert CURRENT_POLICY_VERSION == "2026-12-21"
    ind = compute_indicators(_bars(210))
    meta = {"symbol": "BTCUSDT", "current_price": ind["price"], "total_volume": 900_000_000.0, "price_change_percentage_24h": 3.5}
    sig = {"action": "BUY", "confidence": 0.85, "entry_price": ind["price"], "stop_loss": ind["price"] * 0.98, "take_profit": ind["price"] * 1.06, "risk_level": "low"}
    intel = build_full_trade_intelligence(sig, ind, meta)
    env = intel["signal_envelope"]
    assert env["direction"] in ("STRONG BUY", "BUY", "HOLD", "SELL", "STRONG SELL", "NO TRADE")
    assert env["signal_expiration"] > env["signal_timestamp"]
    assert "NOT a guaranteed" in env["confidence_note"]


def test_enterprise_endpoints_analytics_orders_health_and_emergency_stop():
    client = TestClient(app)
    for ep in ("/api/enterprise/analytics", "/api/enterprise/orders", "/api/enterprise/system-health", "/api/enterprise/exchanges"):
        assert client.get(ep).status_code == 401

    email, uid, token = _create_user(client)
    hdr = {"Authorization": f"Bearer {token}"}

    # System health (8 components)
    sh = client.get("/api/enterprise/system-health", headers=hdr)
    assert sh.status_code == 200
    assert len(sh.json()["components"]) == 8

    # Exchanges (zero secrets exposed)
    ex = client.get("/api/enterprise/exchanges", headers=hdr)
    assert ex.status_code == 200
    assert any(e["id"] == "coindcx" for e in ex.json()["exchanges"])
    assert "api_secret" not in str(ex.json())

    # Paper vs Live isolated analytics
    ap = client.get("/api/enterprise/analytics", headers=hdr, params={"mode": "PAPER"})
    al = client.get("/api/enterprise/analytics", headers=hdr, params={"mode": "LIVE"})
    assert ap.status_code == 200 and ap.json()["mode"] == "PAPER"
    assert al.status_code == 200 and al.json()["mode"] == "LIVE"

    # CSV export
    csv_r = client.get("/api/enterprise/analytics/export", headers=hdr, params={"mode": "PAPER"})
    assert csv_r.status_code == 200 and "text/csv" in csv_r.headers["content-type"]

    # Global Emergency STOP blocks independent risk engine + auto-trader START
    em = client.post("/api/enterprise/emergency-stop", headers=hdr, json={"reason": "Test kill switch"})
    assert em.status_code == 200 and em.json()["emergency_stop_active"] is True

    risk_check = asyncio.run(
        evaluate_enterprise_risk(
            db, uid, mode="PAPER", symbol="BTCUSDT", side="BUY",
            quote_amount=50.0, entry_price=100.0, stop_loss=98.0, take_profit=105.0,
        )
    )
    assert risk_check["approved"] is False
    assert "Emergency STOP" in risk_check["reason"]

    # Attempting to start Auto AI Trader while Emergency STOP is active must fail 400
    st = client.post("/api/auto-trader/control", headers=hdr, json={"action": "START"})
    assert st.status_code == 400

    # Clear emergency stop explicitly
    cl = client.post("/api/enterprise/emergency-resume", headers=hdr)
    assert cl.status_code == 200 and cl.json()["emergency_stop_active"] is False

    # Cleanup temp user
    client.request("DELETE", "/api/auth/account", headers=hdr, json={"confirm_email": email})
