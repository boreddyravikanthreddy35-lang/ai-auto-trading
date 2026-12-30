"""Unit & API tests for real payment gateway integration (Razorpay, Cashfree, Stripe)
and removal of simulated/demo payment bypasses.
"""
import asyncio
import base64
import copy
import hashlib
import hmac
import json
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server
from services import payment_gateway as pg
from services.auth import create_access_token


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


class _FakeDB:
    def __init__(self):
        self._cols = {}

    def __getattr__(self, name):
        if name not in self._cols:
            self._cols[name] = _FakeCollection()
        return self._cols[name]


def _run(coro):
    return asyncio.run(coro)


def test_signature_rejects_simulated_and_accepts_valid_hmac(monkeypatch):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_realkey12345")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "super_secret_razorpay_key")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "whsec_razorpay_real")

    assert pg.verify_razorpay_signature("order_123", "pay_456", "simulated_success") is False
    assert pg.verify_razorpay_signature("order_123", "pay_456", "demo_signature") is False
    assert pg.verify_razorpay_signature("order_123", "pay_456", "") is False

    expected = hmac.new(b"super_secret_razorpay_key", b"order_123|pay_456", hashlib.sha256).hexdigest()
    assert pg.verify_razorpay_signature("order_123", "pay_456", expected) is True

    body = b'{"event":"payment.captured"}'
    wh_sig = hmac.new(b"whsec_razorpay_real", body, hashlib.sha256).hexdigest()
    assert pg.verify_razorpay_webhook_signature(body, wh_sig) is True
    assert pg.verify_razorpay_webhook_signature(body, "bad_sig") is False


def test_cashfree_and_stripe_webhook_hmac(monkeypatch):
    monkeypatch.setenv("CASHFREE_APP_ID", "cf_app_real")
    monkeypatch.setenv("CASHFREE_SECRET_KEY", "cf_secret_real")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_realstripekey123")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_stripe_real123")

    ts = str(int(time.time()))
    cf_body = b'{"type":"PAYMENT_SUCCESS_WEBHOOK"}'
    cf_sig = base64.b64encode(hmac.new(b"cf_secret_real", ts.encode() + cf_body, hashlib.sha256).digest()).decode()
    assert pg.verify_cashfree_webhook_signature(cf_body, ts, cf_sig) is True
    assert pg.verify_cashfree_webhook_signature(cf_body, ts, "invalid") is False

    st_body = b'{"type":"checkout.session.completed"}'
    st_v1 = hmac.new(b"whsec_stripe_real123", f"{ts}.".encode() + st_body, hashlib.sha256).hexdigest()
    assert pg.verify_stripe_webhook_signature(st_body, f"t={ts},v1={st_v1}") is True
    assert pg.verify_stripe_webhook_signature(st_body, f"t={ts},v1=deadbeef") is False


def test_placeholder_credentials_fail_closed(monkeypatch):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_1DP5mmOlF5G5ag")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "s8vX2aZ8yD9L6k3M4n1P0q7R")
    monkeypatch.setenv("CASHFREE_APP_ID", "")
    monkeypatch.setenv("CASHFREE_SECRET_KEY", "")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_emergent")

    status = pg.get_gateway_status()["gateways"]
    assert status["razorpay"]["configured"] is False
    assert status["cashfree"]["configured"] is False
    assert status["stripe"]["configured"] is False

    fake_db = _FakeDB()
    with pytest.raises(pg.PaymentConfigError):
        _run(pg.create_razorpay_order(fake_db, "u1", 1000.0))
    with pytest.raises(pg.PaymentConfigError):
        _run(pg.create_cashfree_order(
            fake_db, user_id="u1", customer_email="a@b.com", customer_name="A",
            customer_phone="9999999999", amount_inr=1000.0, return_url="http://localhost:3000/wallet"
        ))
    with pytest.raises(pg.PaymentConfigError):
        _run(pg.create_stripe_checkout_session(
            fake_db, user_id="u1", user_email="a@b.com", amount_usd=19.0,
            product_name="Pro", success_url="http://localhost/s", cancel_url="http://localhost/c"
        ))


def test_idempotent_settlement_wallet_and_subscription():
    fake_db = _FakeDB()
    _run(pg._record_initiated_tx(
        fake_db, session_id="order_abc", user_id="user_1",
        gateway="RAZORPAY", purpose="wallet_deposit", amount=880.0, currency="INR"
    ))

    res1 = _run(pg.settle_verified_payment(
        fake_db, session_id="order_abc", gateway="RAZORPAY",
        payment_id="pay_abc", verified_amount=880.0, verified_currency="INR"
    ))
    res2 = _run(pg.settle_verified_payment(
        fake_db, session_id="order_abc", gateway="RAZORPAY",
        payment_id="pay_abc", verified_amount=880.0, verified_currency="INR"
    ))

    assert res1["already_processed"] is False
    assert res1["usdt_credited"] == 10.0
    assert res2["already_processed"] is True
    assert res2["wallet_balance"]["available"] == 10.0
    assert len(fake_db.deposits.rows) == 1

    # Subscription settlement idempotency
    _run(pg._record_initiated_tx(
        fake_db, session_id="cs_sub_1", user_id="user_1",
        gateway="STRIPE", purpose="subscription", amount=19.0, currency="USD", plan_id="pro"
    ))
    s1 = _run(pg.settle_verified_payment(
        fake_db, session_id="cs_sub_1", gateway="STRIPE",
        payment_id="pi_1", verified_amount=19.0, verified_currency="USD"
    ))
    s2 = _run(pg.settle_verified_payment(
        fake_db, session_id="cs_sub_1", gateway="STRIPE",
        payment_id="pi_1", verified_amount=19.0, verified_currency="USD"
    ))
    assert s1["already_processed"] is False
    assert s1["plan_id"] == "pro"
    assert s2["already_processed"] is True
    assert fake_db.subscriptions.rows[0]["plan_id"] == "pro"


def test_api_blocks_simulated_endpoints_and_requires_auth(monkeypatch):
    fake_db = _FakeDB()
    monkeypatch.setattr(server, "db", fake_db)
    monkeypatch.setenv("RAZORPAY_KEY_ID", "")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "whsec_test")

    token = create_access_token("user_jwt_1", "trader@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    async def _exercise():
        transport = httpx.ASGITransport(app=server.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # Simulated endpoints disabled
            r_dep = await client.post("/api/wallet/deposit", json={"user_id": "u", "asset": "USDT", "amount": 100})
            r_wd = await client.post("/api/wallet/withdraw", json={"user_id": "u", "asset": "USDT", "amount": 10})
            r_init = await client.post("/api/wallet/initialize", json={"user_id": "u", "amount": 1000})
            r_sim = await client.post("/api/custody/deposit/simulate-blockchain", json={"user_id": "u", "amount": 100})
            assert r_dep.status_code == 410
            assert r_wd.status_code == 410
            assert r_init.status_code == 410
            assert r_sim.status_code == 410

            # Auth required on payment creation
            r_unauth = await client.post("/api/payment/razorpay/create-order", json={"amount_inr": 1000})
            assert r_unauth.status_code == 401

            # Authenticated request with unconfigured keys returns 503 (never fake order!)
            r_cfg_err = await client.post(
                "/api/payment/razorpay/create-order",
                json={"amount_inr": 1000},
                headers=headers,
            )
            assert r_cfg_err.status_code == 503

            # Webhook rejects missing/bad signature
            r_wh = await client.post(
                "/api/payment/webhook/razorpay",
                content=json.dumps({"event": "payment.captured"}).encode(),
                headers={"X-Razorpay-Signature": "simulated_webhook_verified"},
            )
            assert r_wh.status_code == 400

            # Real subscription status defaults to free when no active subscription
            r_sub = await client.get("/api/payments/subscription", headers=headers)
            assert r_sub.status_code == 200
            assert r_sub.json()["plan_id"] == "free"

    _run(_exercise())
