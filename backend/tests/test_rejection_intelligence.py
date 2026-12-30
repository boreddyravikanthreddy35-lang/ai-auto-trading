"""Tests for Advanced Trade Rejection Intelligence & Decision Explanation Engine."""
import asyncio
import uuid
from unittest.mock import AsyncMock, patch

import pandas as pd
from fastapi.testclient import TestClient

from server import app, db
from services.trade_intelligence import build_full_trade_intelligence
from services.rejection_service import log_rejection_event, compute_rejection_analytics, reevaluate_symbol


def _create_user(client):
    email = f"rej-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Rejection Tester",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r.status_code == 200
    body = r.json()
    return email, body["user"]["id"], body["token"]


def _sample_df(uptrend: bool = True, bars: int = 60):
    base = 100.0
    rows = []
    for i in range(bars):
        c = base + (i * 0.8 if uptrend else -i * 0.4)
        rows.append({
            "open_time": pd.Timestamp("2026-12-01", tz="UTC") + pd.Timedelta(hours=i),
            "open": c - 0.2,
            "high": c + 1.0,
            "low": c - 1.0,
            "close": c,
            "volume": 5000.0 + i * 100,
        })
    return pd.DataFrame(rows)


def test_rejection_engine_rules_breakdown_and_status_separation():
    # Case 1: Poor R:R + High RSI + Negative MACD + Low volume + Daily loss limit
    indicators = {
        "price": 100.0,
        "sma20": 102.0,
        "sma50": 104.0,
        "ema12": 101.0,
        "ema26": 103.0,
        "rsi": 74.5,
        "macd_hist": -0.35,
        "volume_ratio": 0.45,
        "volatility": 0.09,
        "high_24h": 101.0,
        "low_24h": 95.0,
        "bb_upper": 101.0,
        "bb_lower": 96.0,
        "atr_14": 1.5,
        "pct_change_24h": -0.1,
    }
    coin_meta = {"symbol": "BTCUSDT", "current_price": 100.0, "total_volume": 500_000.0, "price_change_percentage_24h": -0.1}
    signal = {
        "action": "BUY",
        "confidence": 0.48,
        "entry_price": 100.0,
        "stop_loss": 99.0,
        "take_profit": 100.8,
        "risk_level": "high",
    }
    risk_ctx = {"account_balance": 1000.0, "max_risk_pct": 1.0, "daily_loss_limit_reached": True, "open_positions": 2, "max_open_positions": 5}

    intel = build_full_trade_intelligence(signal, indicators, coin_meta, risk_context=risk_ctx)
    ra = intel["rejection_analysis"]
    codes = {c["code"] for c in ra["failed_conditions"]}

    # Specific real failures triggered
    assert "RSI_OVERBOUGHT" in codes
    assert "MACD_NO_CONFIRMATION" in codes
    assert "EMA_TREND_DISAGREEMENT" in codes
    assert "LOW_TRADING_VOLUME" in codes
    assert "EXCESSIVE_VOLATILITY" in codes
    assert "POOR_RISK_REWARD" in codes
    assert "CIRCUIT_BREAKER_TRIPPED" in codes
    assert "DAILY_LOSS_LIMIT_REACHED" in codes

    # De-correlated score breakdown sums to 1.00
    sb = intel["rejection_score_breakdown"]
    assert len(sb["components"]) == 6
    assert abs(sum(c["weight"] for c in sb["components"]) - 1.0) < 1e-6

    # Enriched 5-Agent fields
    for ag in intel["five_agents"].values():
        assert ag["name"]
        assert ag["recommendation"] in ("BUY", "SELL", "WAIT", "REJECT")
        assert isinstance(ag["passed_conditions"], list)
        assert isinstance(ag["failed_conditions"], list)
        assert "caused_rejection" in ag

    # 4-Path Counterfactual Engine marked estimated
    cf = intel["counterfactual_engine"]
    actions = {s["action"] for s in cf["scenarios"]}
    assert actions == {"ENTER BUY NOW", "ENTER SELL NOW", "WAIT FOR CONFIRMATION", "DO NOTHING"}
    assert all(s["is_estimated"] is True for s in cf["scenarios"])

    # Strict 4-layer status separation
    st = intel["statuses"]
    assert st["ai_recommendation"] == "BUY"
    assert st["risk_validation"] == "REJECTED"
    assert st["execution_status"] == "NOT SUBMITTED"
    assert st["final_decision"] == "REJECTED"


def test_risk_approved_wait_is_not_treated_as_trade_or_hard_rejection():
    indicators = {"price": 100.0, "sma20": 99.5, "sma50": 99.0, "ema12": 100.1, "ema26": 99.8, "rsi": 54.0, "macd_hist": 0.05, "volume_ratio": 1.0, "volatility": 0.02, "pct_change_24h": 0.5}
    coin_meta = {"symbol": "ETHUSDT", "current_price": 100.0, "total_volume": 80_000_000.0, "price_change_percentage_24h": 0.5}
    signal = {"action": "HOLD", "confidence": 0.55, "entry_price": 100.0, "stop_loss": 98.0, "take_profit": 104.0, "risk_level": "medium"}
    intel = build_full_trade_intelligence(signal, indicators, coin_meta)
    st = intel["statuses"]
    assert st["risk_validation"] == "APPROVED"
    assert st["strategy_validation"] == "FAILED"
    assert st["final_decision"] == "WAIT"
    assert st["execution_status"] == "NOT SUBMITTED"


def test_rejection_persistence_analytics_and_reevaluation_api():
    client = TestClient(app)
    assert client.get("/api/ai-decisions/rejections").status_code == 401
    assert client.get("/api/ai-decisions/rejections/analytics").status_code == 401

    email, uid, token = _create_user(client)
    hdr = {"Authorization": f"Bearer {token}"}

    # Insert a rejected event + verify dedup
    bad_ind = {"price": 100.0, "sma20": 102.0, "rsi": 75.0, "macd_hist": -0.2, "volatility": 0.08, "volume_ratio": 0.4}
    bad_meta = {"symbol": "SOLUSDT", "current_price": 100.0, "total_volume": 500_000.0}
    bad_sig = {"action": "BUY", "confidence": 0.45, "entry_price": 100.0, "stop_loss": 99.0, "take_profit": 100.8, "risk_level": "high"}
    intel = build_full_trade_intelligence(bad_sig, bad_ind, bad_meta)

    r1 = asyncio.run(log_rejection_event(db, user_id=uid, symbol="SOLUSDT", timeframe="1h", source="unit_test", intel=intel, direction="BUY"))
    r1_dup = asyncio.run(log_rejection_event(db, user_id=uid, symbol="SOLUSDT", timeframe="1h", source="unit_test", intel=intel, direction="BUY"))
    assert r1 is not None and r1_dup is None

    # REST list & filter
    lst = client.get("/api/ai-decisions/rejections", headers=hdr, params={"symbol": "SOLUSDT", "decision": "REJECTED"})
    assert lst.status_code == 200
    assert len(lst.json()["rejections"]) == 1

    # REST analytics
    ana = client.get("/api/ai-decisions/rejections/analytics", headers=hdr)
    assert ana.status_code == 200
    body = ana.json()
    assert body["total_rejections"] == 1
    assert body["hard_rejected_count"] == 1
    assert len(body["by_reason"]) >= 1
    assert len(body["daily_trend"]) >= 1
    assert body["trading_memory"]["total_closed_trades"] == 0

    # Re-evaluate against live mocked uptrend candle frame (never auto-executes!)
    with patch("services.rejection_service.md.get_klines", new=AsyncMock(return_value=(_sample_df(True), "binance_mock"))):
        reev = client.post(f"/api/ai-decisions/rejections/{r1['id']}/reevaluate", headers=hdr)
        assert reev.status_code == 200
        assert reev.json()["auto_executed"] is False
        assert "trade_intelligence" in reev.json()

    # Clean up test rejection and temp user
    asyncio.run(db.trade_rejections.delete_many({"user_id": uid}))
    client.request("DELETE", "/api/auth/account", headers=hdr, json={"confirm_email": email})
