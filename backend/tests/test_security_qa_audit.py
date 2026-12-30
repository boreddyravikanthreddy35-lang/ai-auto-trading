"""Security QA & Authorization Regression Tests."""
import asyncio
import base64
import json
import sys
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import app, db  # noqa: E402
from services.auth import create_access_token, hash_password  # noqa: E402


def _create_user(client: TestClient, suffix: str):
    email = f"secqa_{suffix}_{uuid.uuid4().hex[:6]}@example.com"
    r = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword!123",
            "name": f"SecQA {suffix}",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r.status_code == 200, r.text
    data = r.json()
    return email, data["user"]["id"], {"Authorization": f"Bearer {data['token']}"}


def _cleanup_user(uid: str):
    async def _del():
        for coll in (
            "users",
            "user_sessions",
            "login_activity",
            "policy_acceptances",
            "orders",
            "ai_decisions",
            "signal_runs",
            "wallet_balances",
            "ledger_transactions",
            "ledger_entries",
        ):
            try:
                await getattr(db, coll).delete_many({"user_id": uid})
            except Exception:
                pass
        try:
            await db.users.delete_many({"id": uid})
        except Exception:
            pass

    asyncio.run(_del())


def test_forged_unsigned_google_token_is_rejected(monkeypatch):
    client = TestClient(app)
    hdr_b64 = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').decode().rstrip("=")
    pay_b64 = base64.urlsafe_b64encode(
        b'{"email":"boreddyravikanthreddy35@gmail.com","name":"Spoofed Owner"}'
    ).decode().rstrip("=")
    forged_jwt = f"{hdr_b64}.{pay_b64}."

    r = client.post("/api/auth/google-token", json={"credential": forged_jwt})
    assert r.status_code == 401


def test_demo_login_never_uses_owner_uuid_in_fresh_db(monkeypatch):
    from api import auth_routes

    class _MemColl:
        def __init__(self):
            self.docs = []

        async def find_one(self, q, _proj=None):
            for d in self.docs:
                if all(d.get(k) == v for k, v in q.items()):
                    return dict(d)
            return None

        async def insert_one(self, doc):
            self.docs.append(dict(doc))

    class _MemDB:
        def __init__(self):
            self.users = _MemColl()
            self.user_sessions = _MemColl()
            self.login_activity = _MemColl()
            self.user_account_controls = _MemColl()
            self.policy_acceptances = _MemColl()

        def __getattr__(self, _name):
            return _MemColl()

    fake_db = _MemDB()
    monkeypatch.setattr(auth_routes, "_db", lambda: fake_db)
    client = TestClient(app)
    r = client.post("/api/auth/demo")
    assert r.status_code == 200
    u = r.json()["user"]
    assert u["id"] != "aabf552e-7359-40b0-95ce-2d6e046022f4"
    assert u["is_admin"] is False


def test_strict_auth_and_idor_isolation_across_endpoints():
    client = TestClient(app)

    # 1. Unauthenticated callers must get 401 across all protected financial & AI endpoints
    protected_gets = [
        "/api/reconciliation/summary",
        "/api/reconciliation/breaks",
        "/api/wallet/balances",
        "/api/wallet/summary",
        "/api/wallet/transactions",
        "/api/wallet/deposit-history",
        "/api/wallet/withdrawal-history",
        "/api/orders",
        "/api/orders/open",
        "/api/orders/fake-order-id/events",
        "/api/ai-decisions",
        "/api/ai-decisions/stats",
        "/api/ai-decisions/latest",
        "/api/ai/history",
        "/api/auto-trader/dashboard",
        "/api/continuous-trader/dashboard",
        "/api/continuous-trader/status",
    ]
    for path in protected_gets:
        resp = client.get(path)
        assert resp.status_code == 401, f"Expected 401 for GET {path}, got {resp.status_code}"

    protected_posts = [
        ("/api/reconciliation/run", {}),
        ("/api/orders/fake-order-id/cancel", {}),
        ("/api/ai/train", {}),
        ("/api/auto-trader/refresh-scanner", {}),
        ("/api/auto-trader/analyze-symbol", {"symbol": "BTCUSDT"}),
        ("/api/continuous-trader/start", {}),
        ("/api/continuous-trader/stop", {}),
    ]
    for path, body in protected_posts:
        resp = client.post(path, json=body)
        assert resp.status_code == 401, f"Expected 401 for POST {path}, got {resp.status_code}"

    # 2. Cross-user & non-admin authorization checks
    _e1, uid1, h1 = _create_user(client, "u1")
    _e2, uid2, h2 = _create_user(client, "u2")
    order_id = f"ord_{uuid.uuid4().hex[:10]}"
    dec_id = f"dec_{uuid.uuid4().hex[:10]}"
    sig_id = f"sig_{uuid.uuid4().hex[:10]}"
    try:
        # Non-admin blocked 403 on reconciliation endpoints
        assert client.get("/api/reconciliation/summary", headers=h1).status_code == 403
        assert client.post("/api/reconciliation/run", headers=h1).status_code == 403
        assert client.get("/api/reconciliation/breaks", headers=h1).status_code == 403

        async def _seed():
            await db.orders.insert_one({
                "id": order_id,
                "user_id": uid1,
                "symbol": "BTCUSDT",
                "side": "BUY",
                "status": "OPEN",
                "quantity": 0.1,
            })
            await db.ai_decisions.insert_one({
                "id": dec_id,
                "user_id": uid1,
                "symbol": "BTCUSDT",
                "decision": "BUY",
                "confidence": 80.0,
                "risk_verdict": "APPROVED",
            })
            await db.signal_runs.insert_one({
                "id": sig_id,
                "user_id": uid1,
                "symbol": "BTCUSDT",
                "model": "gemini",
            })

        asyncio.run(_seed())

        # User 2 trying to pass ?user_id=uid1 must only receive their own (empty) data, never User 1's!
        assert client.get(f"/api/orders?user_id={uid1}", headers=h2).json()["orders"] == []
        assert client.get(f"/api/orders/open?user_id={uid1}", headers=h2).json()["orders"] == []
        assert client.get(f"/api/orders/{order_id}/events", headers=h2).status_code == 404
        assert client.post(f"/api/orders/{order_id}/cancel", headers=h2).status_code == 404

        assert client.get(f"/api/ai-decisions?user_id={uid1}", headers=h2).json()["decisions"] == []
        assert client.get(f"/api/ai-decisions/latest?user_id={uid1}", headers=h2).json()["decisions"] == []
        assert client.get(f"/api/ai-decisions/stats?user_id={uid1}", headers=h2).json()["total_decisions"] == 0

        # Wallet endpoints ignore spoofed user_id and return User 2's own user_id
        w_bal = client.get(f"/api/wallet/balances?user_id={uid1}", headers=h2)
        assert w_bal.status_code == 200
        assert w_bal.json()["user_id"] == uid2

        # Anonymous signal history never exposes authenticated user signal runs
        anon = client.get("/api/ai/history/anonymous")
        assert anon.status_code == 200
        assert all(s.get("id") != sig_id and s.get("user_id") is None for s in anon.json().get("signals", []))
    finally:
        _cleanup_user(uid1)
        _cleanup_user(uid2)
