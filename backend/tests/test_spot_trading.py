"""Tests for Manual Spot Trading Desk (`/api/spot/*` + `services/spot_service.py`)."""
import asyncio
import uuid
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from server import app, db
from services import crypto_vault


def _create_user(client):
    email = f"spot-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Spot Trader",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r.status_code == 200, r.text
    b = r.json()
    return email, b["user"]["id"], b["token"]


def _cleanup(uid: str, email: str, token: str):
    async def _del():
        for col in (
            "spot_orders",
            "trades",
            "positions",
            "portfolios",
            "trading_accounts",
            "exchange_settings",
            "user_settings",
            "notifications",
            "audit_logs",
        ):
            try:
                await getattr(db, col).delete_many({"user_id": uid})
            except Exception:
                pass

    asyncio.run(_del())
    TestClient(app).request(
        "DELETE",
        "/api/auth/account",
        headers={"Authorization": f"Bearer {token}"},
        json={"confirm_email": email},
    )


def test_spot_auth_guards():
    client = TestClient(app)
    assert client.get("/api/spot/dashboard").status_code == 401
    assert client.post("/api/spot/order", json={"symbol": "BTCUSDT", "side": "BUY", "quote_amount": 100}).status_code == 401
    assert client.post("/api/spot/orders/fake-id/cancel").status_code == 401
    assert client.post("/api/spot/orders/sync", json={"mode": "PAPER"}).status_code == 401


def test_paper_manual_spot_market_limit_sync_and_cancel():
    client = TestClient(app)
    email, uid, token = _create_user(client)
    hdr = {"Authorization": f"Bearer {token}"}
    try:
        # 1. Market BUY BTCUSDT @ $50,000 spending $1,000 -> 0.02 BTC, fee $1.00
        with patch("services.spot_service._live_symbol_price", AsyncMock(return_value=(50000.0, "mock"))), \
             patch("services.spot_service._price_map_for_symbols", AsyncMock(return_value={"BTCUSDT": 50000.0})):
            r_buy = client.post(
                "/api/spot/order",
                headers=hdr,
                json={"symbol": "BTCUSDT", "side": "BUY", "order_type": "MARKET", "mode": "PAPER", "quote_amount": 1000.0},
            )
            assert r_buy.status_code == 200, r_buy.text
            o_buy = r_buy.json()["order"]
            assert o_buy["status"] == "FILLED"
            assert abs(o_buy["quantity"] - 0.02) < 1e-6
            assert abs(o_buy["fee_usdt"] - 1.0) < 1e-4

            dash1 = client.get("/api/spot/dashboard?symbol=BTCUSDT&mode=PAPER", headers=hdr).json()
            assert abs(dash1["paper_summary"]["cash_usdt"] - 998999.0) < 0.1
            assert len(dash1["holdings"]) == 1
            assert abs(dash1["holdings"][0]["available"] - 0.02) < 1e-6

            # 2. Resting LIMIT BUY @ $40,000 while market is $50,000 -> stays OPEN & reserves Paper cash
            r_lim = client.post(
                "/api/spot/order",
                headers=hdr,
                json={
                    "symbol": "BTCUSDT",
                    "side": "BUY",
                    "order_type": "LIMIT",
                    "mode": "PAPER",
                    "quantity": 0.01,
                    "limit_price": 40000.0,
                },
            )
            assert r_lim.status_code == 200, r_lim.text
            lim_id = r_lim.json()["order"]["id"]
            assert r_lim.json()["order"]["status"] == "OPEN"

            # Cancel restores full reserved Paper cash
            r_can = client.post(f"/api/spot/orders/{lim_id}/cancel", headers=hdr)
            assert r_can.status_code == 200, r_can.text
            assert r_can.json()["order"]["status"] == "CANCELLED"
            dash2 = client.get("/api/spot/dashboard?symbol=BTCUSDT&mode=PAPER", headers=hdr).json()
            assert abs(dash2["paper_summary"]["cash_usdt"] - 998999.0) < 0.1

            # 3. Resting LIMIT SELL @ $60,000 -> fills automatically when price moves to $60,000
            r_lim_sell = client.post(
                "/api/spot/order",
                headers=hdr,
                json={
                    "symbol": "BTCUSDT",
                    "side": "SELL",
                    "order_type": "LIMIT",
                    "mode": "PAPER",
                    "quantity": 0.02,
                    "limit_price": 60000.0,
                },
            )
            assert r_lim_sell.status_code == 200
            assert r_lim_sell.json()["order"]["status"] == "OPEN"

        with patch("services.spot_service._live_symbol_price", AsyncMock(return_value=(60000.0, "mock"))), \
             patch("services.spot_service._price_map_for_symbols", AsyncMock(return_value={"BTCUSDT": 60000.0})):
            r_sync = client.post("/api/spot/orders/sync", headers=hdr, json={"mode": "PAPER"})
            assert r_sync.status_code == 200
            assert r_sync.json()["filled"] == 1
            dash3 = client.get("/api/spot/dashboard?symbol=BTCUSDT&mode=PAPER", headers=hdr).json()
            assert len(dash3["holdings"]) == 0
            # Gross profit = (60k - 50k) * 0.02 = 200, minus 0.1% sell fee (1.20) = 198.80
            assert abs(dash3["paper_summary"]["realized_pnl"] - 198.8) < 0.2
    finally:
        _cleanup(uid, email, token)


def test_live_spot_compliance_gates_and_verified_exchange_execution():
    client = TestClient(app)
    email, uid, token = _create_user(client)
    hdr = {"Authorization": f"Bearer {token}"}
    try:
        # 1. Missing user_confirmed -> 403
        no_conf = client.post(
            "/api/spot/order",
            headers=hdr,
            json={"symbol": "BTCUSDT", "side": "BUY", "mode": "LIVE", "quote_amount": 25.0, "user_confirmed": False},
        )
        assert no_conf.status_code == 403

        # 2. With user_confirmed=True but no KYC -> 403
        no_kyc = client.post(
            "/api/spot/order",
            headers=hdr,
            json={"symbol": "BTCUSDT", "side": "BUY", "mode": "LIVE", "quote_amount": 25.0, "user_confirmed": True},
        )
        assert no_kyc.status_code == 403

        # 3. Approve KYC & configure Binance Spot keys, test *INR refusal, Emergency STOP, and real verified MARKET + LIMIT/CANCEL
        async def _seed_kyc_and_keys():
            await db.trading_accounts.insert_one({
                "id": f"ta-sp-{uid[:6]}",
                "user_id": uid,
                "trading_account_id": f"SF-CTA-SP-{uid[:6].upper()}",
                "pan_encrypted": crypto_vault.encrypt_secret("ABCDE1234F"),
                "residential_address": {"line1": "1 Test St", "city": "Hyd", "state": "TS", "pincode": "500001"},
                "terms_accepted": True,
                "email_verified": True,
                "mobile_verified": True,
                "digilocker_verified": True,
                "digilocker_environment": "production",
                "pan_verified": True,
                "liveness_verified": True,
                "kyc_status": "KYC_APPROVED",
            })
            await db.exchange_settings.insert_one({
                "user_id": uid,
                "exchange": "binance_spot",
                "api_key": crypto_vault.encrypt_secret("spot_key_123"),
                "api_secret": crypto_vault.encrypt_secret("spot_sec_123"),
                "enabled": True,
            })

        asyncio.run(_seed_kyc_and_keys())

        bad_inr = client.post(
            "/api/spot/order",
            headers=hdr,
            json={"symbol": "BTCINR", "side": "BUY", "mode": "LIVE", "quote_amount": 1000.0, "user_confirmed": True},
        )
        assert bad_inr.status_code == 400

        fake_client = AsyncMock()
        fake_client.market_order = AsyncMock(return_value={"orderId": 112233, "status": "FILLED"})
        fake_client.limit_order = AsyncMock(return_value={"orderId": 445566, "status": "NEW", "clientOrderId": "cli_lim_1"})
        fake_client.cancel_order = AsyncMock(return_value={"orderId": 445566, "status": "CANCELED"})
        fake_client.verify_order_execution = AsyncMock(side_effect=[
            {
                "verified": True,
                "status": "FILLED",
                "exchange_order_id": "112233",
                "client_order_id": "cli_mkt_1",
                "executed_qty": 0.0005,
                "cummulative_quote_qty": 45.0,
                "avg_price": 90000.0,
                "fee_usdt": 0.045,
            },
            {
                "verified": False,
                "status": "NEW",
                "exchange_order_id": "445566",
                "client_order_id": "cli_lim_1",
                "executed_qty": 0.0,
                "cummulative_quote_qty": 0.0,
                "avg_price": 0.0,
                "fee_usdt": 0.0,
            },
        ])

        with patch("services.spot_service._get_binance_client", AsyncMock(return_value=(fake_client, None))):
            r_mkt = client.post(
                "/api/spot/order",
                headers=hdr,
                json={"symbol": "BTCUSDT", "side": "BUY", "order_type": "MARKET", "mode": "LIVE", "quote_amount": 45.0, "user_confirmed": True},
            )
            assert r_mkt.status_code == 200, r_mkt.text
            assert r_mkt.json()["order"]["exchange_order_id"] == "112233"
            assert r_mkt.json()["order"]["status"] == "FILLED"

            r_lim = client.post(
                "/api/spot/order",
                headers=hdr,
                json={
                    "symbol": "BTCUSDT",
                    "side": "BUY",
                    "order_type": "LIMIT",
                    "mode": "LIVE",
                    "quantity": 0.001,
                    "limit_price": 80000.0,
                    "user_confirmed": True,
                },
            )
            assert r_lim.status_code == 200, r_lim.text
            lim_id = r_lim.json()["order"]["id"]
            assert r_lim.json()["order"]["status"] == "OPEN"

            r_can = client.post(f"/api/spot/orders/{lim_id}/cancel", headers=hdr)
            assert r_can.status_code == 200, r_can.text
            assert r_can.json()["order"]["status"] == "CANCELLED"
            fake_client.cancel_order.assert_awaited_once()

        # 4. Emergency STOP blocks manual orders cleanly
        client.post("/api/enterprise/emergency-stop", headers=hdr, json={"reason": "Test stop"})
        blocked = client.post(
            "/api/spot/order",
            headers=hdr,
            json={"symbol": "BTCUSDT", "side": "BUY", "mode": "PAPER", "quote_amount": 50.0},
        )
        assert blocked.status_code == 400
        assert "emergency stop" in blocked.text.lower()
        client.post("/api/enterprise/emergency-resume", headers=hdr)
    finally:
        _cleanup(uid, email, token)
