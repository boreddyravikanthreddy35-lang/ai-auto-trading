"""Tests for upgraded AI Trading Bots (7-step gate, 5-Agent history, analytics, risk & locks)."""
import asyncio
import uuid
import pandas as pd
from fastapi.testclient import TestClient

import server
from server import app, db
from services import bot_runner, market_data as md
from services import ai_signals as ai_sig


def _signup(client):
    em = f"bot-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/api/auth/signup",
        json={
            "email": em,
            "password": "StrongPassword123!",
            "name": "Bot Tester",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r.status_code == 200, r.text
    b = r.json()
    return em, b["user"]["id"], {"Authorization": f"Bearer {b['token']}"}


def _fake_bars(n: int = 80, base: float = 100.0):
    rows = []
    for i in range(n):
        c = base + i * 0.6
        rows.append({
            "open_time": pd.Timestamp("2026-12-01", tz="UTC") + pd.Timedelta(hours=i),
            "open": c - 0.2,
            "high": c + 1.0,
            "low": c - 1.0,
            "close": c,
            "volume": 500_000.0 + i * 1000.0,
        })
    return pd.DataFrame(rows)


def _cleanup(uid: str, bot_ids=None):
    async def _run():
        for bid in (bot_ids or []):
            await db.bot_runs.delete_many({"bot_id": bid})
            await db.bots.delete_one({"id": bid})
        for col in ("bots", "bot_runs", "trades", "positions", "portfolios", "notifications", "trade_rejections", "users"):
            key = "id" if col == "users" else "user_id"
            try:
                await getattr(db, col).delete_many({key: uid})
            except Exception:
                pass
    asyncio.run(_run())


def test_bot_auth_guards_and_live_mode_requires_authorization():
    client = TestClient(app)
    assert client.get("/api/bots").status_code == 401
    assert client.post("/api/bots/emergency-stop").status_code == 401
    assert client.get("/api/bots/fake/analytics").status_code == 401
    assert client.get("/api/bots/fake/runs").status_code == 401

    _em, uid, hdr = _signup(client)
    try:
        # Unverified user blocked 403 by Trading Account KYC gate
        r0 = client.post("/api/bots", headers=hdr, json={"name": "Live Bot", "trading_mode": "live", "live_authorized": True})
        assert r0.status_code == 403

        # Approve KYC for this test user so authorization/exchange checks execute
        async def _approve_kyc():
            from services import crypto_vault
            await db.trading_accounts.insert_one({
                "id": f"ta-{uid[:6]}",
                "user_id": uid,
                "trading_account_id": f"SF-CTA-TEST-{uid[:6].upper()}",
                "email_verified": True,
                "mobile_verified": True,
                "digilocker_verified": True,
                "digilocker_environment": "production",
                "pan_verified": True,
                "liveness_verified": True,
                "pan_encrypted": crypto_vault.encrypt_secret("ABCDE1234F"),
                "residential_address": {"line1": "1 Test St", "city": "Hyd", "state": "TS", "pincode": "500001"},
                "terms_accepted": True,
                "kyc_status": "KYC_APPROVED",
            })

        asyncio.run(_approve_kyc())

        # Live without explicit authorization rejected
        r1 = client.post("/api/bots", headers=hdr, json={"name": "Live Bot", "trading_mode": "live", "live_authorized": False})
        assert r1.status_code == 400

        # Live with explicit authorization but no verified Spot API key rejected
        r2 = client.post("/api/bots", headers=hdr, json={"name": "Live Bot", "trading_mode": "live", "live_authorized": True})
        assert r2.status_code == 400
    finally:
        asyncio.run(db.trading_accounts.delete_many({"user_id": uid}))
        _cleanup(uid)


def test_bot_crud_run_now_analytics_filters_risk_and_emergency_stop(monkeypatch):
    client = TestClient(app)
    _em, uid, hdr = _signup(client)
    bot_ids = []

    async def _mock_klines(symbol, timeframe, limit=250):
        return _fake_bars(80, 100.0), "mock_live"

    async def _mock_signal(model_key, symbol, coin_meta, indicators, timeframe, session_id=""):
        return {
            "signal": {
                "action": "BUY",
                "confidence": 0.85,
                "entry_price": 147.0,
                "stop_loss": 144.0,
                "take_profit": 156.0,
                "risk_level": "low",
                "reasoning": "Mock bullish confluence",
            },
            "trade_intelligence": {
                "decision_engine": {
                    "verdict": "TRADE",
                    "trade_score": 84,
                    "circuit_breaker_tripped": False,
                    "reason": "Strong risk-reward and aligned trend.",
                },
                "five_agents": {
                    "trend": {"name": "Trend Agent", "analysis_result": "PASS", "confidence": 85, "state": "UP", "recommendation": "BUY", "explanation": "Above SMA20/SMA50"},
                    "liquidity": {"name": "Liquidity Agent", "analysis_result": "PASS", "confidence": 82, "state": "GOOD", "recommendation": "BUY", "explanation": "Deep turnover"},
                    "volume": {"name": "Volume Agent", "analysis_result": "PASS", "confidence": 80, "state": "HIGH", "recommendation": "BUY", "explanation": "Healthy volume"},
                    "sentiment": {"name": "Sentiment Agent", "analysis_result": "PASS", "confidence": 78, "state": "POSITIVE", "recommendation": "BUY", "explanation": "Positive momentum"},
                    "risk": {"name": "Risk Agent", "analysis_result": "PASS", "confidence": 88, "state": "LOW_RISK", "recommendation": "BUY", "explanation": "R:R 3.0x"},
                },
            },
        }

    monkeypatch.setattr(md, "get_klines", _mock_klines)
    monkeypatch.setattr(ai_sig, "generate_signal", _mock_signal)

    try:
        # 1. Create Paper bot
        rc = client.post(
            "/api/bots",
            headers=hdr,
            json={
                "name": "BTC Trend Bot",
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "model": "claude",
                "interval_minutes": 60,
                "size_usd": 100,
                "max_trade_amount": 150,
                "max_daily_loss": 200,
                "min_confidence": 0.65,
                "trading_mode": "paper",
                "max_consecutive_failures": 2,
                "active": False,
            },
        )
        assert rc.status_code == 200, rc.text
        bot = rc.json()
        bid = bot["id"]
        bot_ids.append(bid)
        assert bot["trading_mode"] == "paper"

        # 2. Run Now executes in PAPER mode with full 5-Agent breakdown & 7 checks
        rr = client.post(f"/api/bots/{bid}/run", headers=hdr)
        assert rr.status_code == 200, rr.text
        run = rr.json()
        assert run["status"] == "executed", run
        assert len(run["checks"]) == 7
        assert all(c["passed"] for c in run["checks"])
        assert set(run["five_agents"].keys()) == {"trend", "liquidity", "volume", "sentiment", "risk"}
        assert run["execution"]["trade"]["bot_id"] == bid
        assert run["execution"]["trade"]["environment"] == "PAPER"
        assert run["execution"]["trade"]["is_simulated"] is True

        # 3. Raise size_usd > max_trade_amount -> Risk gate blocks trade & records rejection reason
        rp = client.patch(f"/api/bots/{bid}", headers=hdr, json={"size_usd": 300, "max_trade_amount": 100})
        assert rp.status_code == 200
        rr2 = client.post(f"/api/bots/{bid}/run", headers=hdr)
        assert rr2.status_code == 200
        assert rr2.json()["status"] == "skipped"
        assert "max_trade_amount" in rr2.json()["skip_reason"]

        # 4. Analytics separates Paper vs Live cleanly
        ra = client.get(f"/api/bots/{bid}/analytics", headers=hdr)
        assert ra.status_code == 200, ra.text
        a = ra.json()
        assert a["paper"]["total_trades"] == 1
        assert a["live"]["total_trades"] == 0
        assert a["total_runs"] == 2
        assert a["latest_run"]["five_agents"]["risk"]["analysis_result"] == "PASS"

        # 5. Execution history filtering & pagination
        rh_exec = client.get(f"/api/bots/{bid}/runs?status=executed&page=1&page_size=5", headers=hdr)
        assert rh_exec.status_code == 200
        assert rh_exec.json()["total"] == 1
        rh_skip = client.get(f"/api/bots/{bid}/runs?status=skipped&sort=desc", headers=hdr)
        assert rh_skip.status_code == 200
        assert rh_skip.json()["total"] == 1

        # 6. Emergency stop halts bot & blocks subsequent manual runs
        em = client.post(f"/api/bots/{bid}/emergency-stop", headers=hdr)
        assert em.status_code == 200
        assert em.json()["bot"]["emergency_stopped"] is True
        rr3 = client.post(f"/api/bots/{bid}/run", headers=hdr)
        assert rr3.json()["status"] == "skipped"
        assert "emergency stop" in rr3.json()["skip_reason"].lower()

        # 7. Delete bot safely removes config while preserving trade record
        rd = client.delete(f"/api/bots/{bid}", headers=hdr)
        assert rd.status_code == 200
        assert client.get(f"/api/bots/{bid}/analytics", headers=hdr).status_code == 404
        left_trades = asyncio.run(db.trades.count_documents({"user_id": uid, "bot_id": bid}))
        assert left_trades == 1
    finally:
        _cleanup(uid, bot_ids)
