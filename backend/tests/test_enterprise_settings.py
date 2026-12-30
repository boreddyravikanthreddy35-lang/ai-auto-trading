"""Tests for Enterprise AI Auto Trading Settings Dashboard backend services & APIs."""
import asyncio
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from services import crypto_vault, exchange_adapters, user_settings_service as uss
from services.auth import create_access_token


def test_crypto_vault_fernet_and_totp():
    plain = "sk_live_secret_value_123456789"
    enc = crypto_vault.encrypt_secret(plain)
    assert enc.startswith("enc:v1:")
    assert plain not in enc
    assert crypto_vault.is_encrypted(enc) is True
    assert crypto_vault.decrypt_secret(enc) == plain
    # Legacy plaintext stays readable
    assert crypto_vault.decrypt_secret("legacy_plain_key") == "legacy_plain_key"
    assert crypto_vault.mask_api_key(enc) == "sk_l••••••••••••6789"

    # RFC 6238 TOTP round-trip
    secret = crypto_vault.generate_totp_secret()
    uri = crypto_vault.build_totp_uri(secret, "test@signalforge.ai")
    assert uri.startswith("otpauth://totp/")
    code = crypto_vault._totp_code_for_counter(secret, int(time.time()) // 30)
    assert crypto_vault.verify_totp_code(secret, code) is True
    assert crypto_vault.verify_totp_code(secret, "000000") in (True, False)
    assert crypto_vault.verify_totp_code(secret, "12") is False

    plain_codes, hashed_codes = crypto_vault.generate_backup_codes(8)
    assert len(plain_codes) == 8 and len(hashed_codes) == 8
    assert crypto_vault.hash_backup_code(plain_codes[0]) == hashed_codes[0]


def test_expiry_alert_and_ip_validation():
    past = (datetime.now(tz=timezone.utc) - timedelta(days=2)).isoformat()
    soon = (datetime.now(tz=timezone.utc) + timedelta(days=5)).isoformat()
    far = (datetime.now(tz=timezone.utc) + timedelta(days=90)).isoformat()
    assert exchange_adapters.compute_expiry_alert(past)["level"] == "expired"
    assert exchange_adapters.compute_expiry_alert(soon)["level"] == "warning"
    assert exchange_adapters.compute_expiry_alert(far)["level"] == "ok"

    assert uss.validate_ip_whitelist(["203.0.113.10", "198.51.100.0/24"]) == ["203.0.113.10", "198.51.100.0/24"]
    with pytest.raises(ValueError):
        uss.validate_ip_whitelist(["999.999.1.1"])


def test_sanitize_notifications_strips_raw_token():
    settings = uss.default_user_settings("u1")
    settings["notifications"]["telegram_bot_token_enc"] = crypto_vault.encrypt_secret("123456:ABCDEF_secret_token")
    sanitized = uss.sanitize_settings_for_client(settings)
    assert "telegram_bot_token_enc" not in sanitized["notifications"]
    assert sanitized["notifications"]["telegram_bot_token_configured"] is True
    assert "ABCDEF" not in (sanitized["notifications"]["telegram_bot_token_masked"] or "")


def test_risk_validation_and_reports_pdf_csv():
    class _MemCursor:
        def __init__(self, rows):
            self._rows = rows

        def sort(self, *a, **kw):
            return self

        def limit(self, n):
            self._rows = self._rows[:n]
            return self

        async def to_list(self, n=None):
            return self._rows[:n] if n else self._rows

    class _MemColl:
        def __init__(self):
            self.rows = []

        async def find_one(self, flt, proj=None):
            for r in self.rows:
                if all(r.get(k) == v for k, v in flt.items()):
                    return dict(r)
            return None

        def find(self, flt=None, proj=None):
            flt = flt or {}
            return _MemCursor([dict(r) for r in self.rows if all(r.get(k) == v for k, v in flt.items())])

        async def update_one(self, flt, upd, upsert=False):
            data = upd.get("$set", upd)
            for r in self.rows:
                if all(r.get(k) == v for k, v in flt.items()):
                    r.update(data)
                    return
            if upsert:
                doc = dict(flt)
                doc.update(data)
                self.rows.append(doc)

        async def insert_one(self, doc):
            self.rows.append(dict(doc))

    class _MemDB:
        def __init__(self):
            self.user_settings = _MemColl()
            self.ai_trader_orders = _MemColl()
            self.ai_trader_positions = _MemColl()
            self.ai_trader_configs = _MemColl()

    async def _run():
        db = _MemDB()
        uid = "risk_u1"
        ok, _ = await uss.validate_trade_against_user_settings(db, uid, "PAPER", 50.0, allocated_usdt=200.0)
        assert ok is True

        # Max per trade check
        ok2, msg2 = await uss.validate_trade_against_user_settings(db, uid, "PAPER", 150.0, allocated_usdt=500.0)
        assert ok2 is False and "max investment per trade" in msg2.lower()

        # Emergency stop blocks immediately
        st = await uss.get_user_settings(db, uid)
        st["risk_management"]["emergency_stop_active"] = True
        await uss.save_settings_section(db, uid, "risk_management", st["risk_management"])
        ok3, msg3 = await uss.validate_trade_against_user_settings(db, uid, "PAPER", 20.0, allocated_usdt=200.0)
        assert ok3 is False and "emergency stop" in msg3.lower()

        # Report generation (JSON + CSV + valid PDF 1.4 bytes)
        now = datetime.now(tz=timezone.utc).isoformat()
        await db.ai_trader_orders.insert_one({"id": "o1", "user_id": uid, "status": "FILLED", "created_at": now})
        await db.ai_trader_orders.insert_one({"id": "o2", "user_id": uid, "status": "FAILED", "created_at": now})
        await db.ai_trader_positions.insert_one({
            "user_id": uid, "symbol": "BTCUSDT", "mode": "PAPER", "status": "CLOSED",
            "entry_regime": "TRENDING", "average_entry_price": 90000.0, "close_price": 92000.0,
            "realized_pnl_usdt": 4.25, "buy_fee_usdt": 0.1, "sell_fee_usdt": 0.1,
            "closed_at": now, "close_reason": "TP",
        })
        rep = await uss.build_trading_report(db, uid, period="monthly")
        assert rep["summary"]["total_trades"] == 2
        assert rep["summary"]["successful_trades"] == 1
        assert rep["summary"]["failed_trades"] == 1
        assert rep["summary"]["win_rate"] == 100.0
        assert rep["summary"]["net_pnl_usdt"] == 4.25
        assert rep["summary"]["best_strategy"]["name"] == "TRENDING"

        csv_out = uss.render_report_csv(rep)
        assert "BTCUSDT" in csv_out and "TRENDING" in csv_out

        pdf_out = uss.render_report_pdf(rep, user_email="trader@example.com")
        assert pdf_out.startswith(b"%PDF-1.4") and pdf_out.rstrip().endswith(b"%%EOF")

        inv_html = uss.render_invoice_html(
            {"id": "inv_123456", "session_id": "order_1", "amount": 2000, "currency": "INR", "payment_status": "paid", "metadata": {"gateway": "RAZORPAY", "purpose": "wallet_deposit"}},
            {"name": "Tester", "email": "trader@example.com"},
        )
        assert "RAZORPAY" in inv_html and "2,000.00 INR" in inv_html

    asyncio.run(_run())


def test_settings_api_endpoints_auth_encryption_and_live_guard():
    import server

    client = TestClient(server.app)

    # Unauthenticated request must return 401
    assert client.get("/api/settings/dashboard").status_code == 401

    uid = "settings_api_test_user"
    email = "settings-test@signalforge.ai"
    token = create_access_token(uid, email, token_version=0)
    headers = {"Authorization": f"Bearer {token}"}

    # Seed isolated user for token_version + cleanup
    asyncio.run(server.db.users.update_one(
        {"id": uid},
        {"$set": {"id": uid, "email": email, "name": "Test Trader", "provider": "email", "token_version": 0, "created_at": datetime.now(tz=timezone.utc).isoformat()}},
        upsert=True,
    ))
    try:
        r_dash = client.get("/api/settings/dashboard", headers=headers)
        assert r_dash.status_code == 200
        assert r_dash.json()["settings"]["trading_mode"]["mode"] == "PAPER"

        # LIVE mode requires explicit confirmation phrase
        bad_live = client.put("/api/settings/trading-mode", headers=headers, json={
            "mode": "LIVE", "live_confirmation": "yes"
        })
        assert bad_live.status_code == 400

        # Reject exchange key with withdrawals enabled
        bad_ex = client.post("/api/settings/exchanges", headers=headers, json={
            "exchange": "binance_testnet",
            "label": "Unsafe Key",
            "api_key": "testkey_12345678",
            "api_secret": "testsecret_12345678",
            "withdrawals_disabled": False,
        })
        assert bad_ex.status_code == 400

        # Save encrypted multi-exchange key & verify secret is NEVER leaked
        good_ex = client.post("/api/settings/exchanges", headers=headers, json={
            "exchange": "bybit",
            "label": "Bybit Primary",
            "api_key": "BYBIT_KEY_ABCDEF1234",
            "api_secret": "BYBIT_SECRET_DO_NOT_EXPOSE",
            "withdrawals_disabled": True,
        })
        assert good_ex.status_code == 200
        body_text = good_ex.text
        assert "BYBIT_SECRET_DO_NOT_EXPOSE" not in body_text
        key_id = good_ex.json()["key"]["id"]
        assert good_ex.json()["key"]["encrypted"] is True

        # Reports CSV & PDF download
        r_csv = client.get("/api/settings/reports/export?format=csv&period=monthly", headers=headers)
        assert r_csv.status_code == 200 and "SignalForge Trading Performance Report" in r_csv.text
        r_pdf = client.get("/api/settings/reports/export?format=pdf&period=monthly", headers=headers)
        assert r_pdf.status_code == 200 and r_pdf.content.startswith(b"%PDF-1.4")

        # Emergency stop & resume
        r_em = client.post("/api/settings/emergency-stop", headers=headers, json={"reason": "test", "cancel_pending_orders": True, "close_open_positions": False})
        assert r_em.status_code == 200 and r_em.json()["emergency_stop_active"] is True
        r_res = client.post("/api/settings/emergency-stop/resume", headers=headers)
        assert r_res.status_code == 200 and r_res.json()["emergency_stop_active"] is False

        # Clean up exchange key
        assert client.delete(f"/api/settings/exchanges/{key_id}", headers=headers).status_code == 200

        # Sign out from all devices revokes current JWT immediately
        assert client.post("/api/auth/logout-all", headers=headers).status_code == 200
        assert client.get("/api/settings/dashboard", headers=headers).status_code == 401
    finally:
        asyncio.run(server.db.exchange_api_keys.delete_many({"user_id": uid}))
        asyncio.run(server.db.user_settings.delete_many({"user_id": uid}))
        asyncio.run(server.db.users.delete_one({"id": uid}))
