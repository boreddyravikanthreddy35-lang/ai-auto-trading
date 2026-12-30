"""Comprehensive unit & API tests for Settings, Performance, and Admin Owner upgrades.

Uses an isolated in-memory async database double so real Supabase / local backup records
are NEVER modified or polluted during tests.
"""
import asyncio
import copy
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services import ai_signals, ledger_service, plans, supabase_db  # noqa: E402
from services.auth import create_access_token  # noqa: E402


class _FakeResult:
    def __init__(self, matched: int = 0, modified: int = 0):
        self.matched_count = matched
        self.modified_count = modified


class _FakeCursor:
    def __init__(self, docs: List[Dict[str, Any]]):
        self._docs = docs

    def sort(self, field: str, direction: int = -1):
        self._docs.sort(key=lambda d: str(d.get(field) or ""), reverse=(direction < 0))
        return self

    def limit(self, n: int):
        self._docs = self._docs[:n]
        return self

    async def to_list(self, n: int = 100):
        return copy.deepcopy(self._docs[:n])


class _FakeCollection:
    def __init__(self, store: List[Dict[str, Any]]):
        self._store = store

    def _matches(self, doc: Dict[str, Any], filt: Optional[Dict[str, Any]]) -> bool:
        for k, v in (filt or {}).items():
            if doc.get(k) != v:
                return False
        return True

    def find(self, filt: Optional[Dict[str, Any]] = None, _proj: Optional[Dict[str, Any]] = None):
        matched = [copy.deepcopy(d) for d in self._store if self._matches(d, filt)]
        return _FakeCursor(matched)

    async def find_one(self, filt: Optional[Dict[str, Any]] = None, _proj: Optional[Dict[str, Any]] = None):
        for d in self._store:
            if self._matches(d, filt):
                return copy.deepcopy(d)
        return None

    async def insert_one(self, doc: Dict[str, Any]):
        self._store.append(copy.deepcopy(doc))
        return _FakeResult(1, 1)

    async def update_one(self, filt: Dict[str, Any], update: Dict[str, Any], upsert: bool = False):
        setter = update.get("$set", update)
        for d in self._store:
            if self._matches(d, filt):
                d.update(copy.deepcopy(setter))
                return _FakeResult(1, 1)
        if upsert:
            row = copy.deepcopy(filt)
            row.update(copy.deepcopy(setter))
            self._store.append(row)
            return _FakeResult(1, 1)
        return _FakeResult(0, 0)

    async def update_many(self, filt: Dict[str, Any], update: Dict[str, Any]):
        setter = update.get("$set", update)
        c = 0
        for d in self._store:
            if self._matches(d, filt):
                d.update(copy.deepcopy(setter))
                c += 1
        return _FakeResult(c, c)

    async def delete_one(self, filt: Dict[str, Any]):
        for i, d in enumerate(self._store):
            if self._matches(d, filt):
                self._store.pop(i)
                return _FakeResult(1, 1)
        return _FakeResult(0, 0)

    async def delete_many(self, filt: Dict[str, Any]):
        before = len(self._store)
        self._store[:] = [d for d in self._store if not self._matches(d, filt)]
        removed = before - len(self._store)
        return _FakeResult(removed, removed)

    async def count_documents(self, filt: Optional[Dict[str, Any]] = None):
        return sum(1 for d in self._store if self._matches(d, filt))


class _FakeDB:
    def __init__(self, seed: Optional[Dict[str, List[Dict[str, Any]]]] = None):
        self._tables: Dict[str, List[Dict[str, Any]]] = seed or {}

    def __getattr__(self, name: str) -> _FakeCollection:
        if name not in self._tables:
            self._tables[name] = []
        return _FakeCollection(self._tables[name])


def _seed_db() -> _FakeDB:
    now = datetime.now(tz=timezone.utc).isoformat()
    exp = (datetime.now(tz=timezone.utc) + timedelta(days=30)).isoformat()
    return _FakeDB({
        "users": [
            {"id": "owner-1", "email": "boreddyravikanthreddy35@gmail.com", "name": "Owner", "provider": "google", "two_factor_enabled": False, "token_version": 0, "created_at": now},
            {"id": "user-2", "email": "trader@example.com", "name": "=HYPERLINK(\"bad\")", "provider": "email", "two_factor_enabled": False, "token_version": 0, "created_at": now},
            {"id": "user-3", "email": "free@example.com", "name": "Free User", "provider": "email", "two_factor_enabled": False, "token_version": 0, "created_at": now},
        ],
        "user_sessions": [
            {"id": "s-owner-cur", "user_id": "owner-1", "ip": "127.0.0.1", "user_agent": "Mozilla/5.0 Chrome/131", "provider": "google", "revoked": False, "created_at": now, "last_seen_at": now},
            {"id": "s-owner-old", "user_id": "owner-1", "ip": "127.0.0.1", "user_agent": "Mozilla/5.0 Firefox/130", "provider": "google", "revoked": False, "created_at": now, "last_seen_at": now},
            {"id": "s-orphan", "user_id": "deleted-ghost", "ip": "127.0.0.1", "revoked": False, "created_at": now, "last_seen_at": now},
        ],
        "subscriptions": [
            {"user_id": "user-2", "plan_id": "pro", "activated_at": now, "expires_at": exp, "updated_at": now},
        ],
        "payment_transactions": [
            {
                "id": "tx-paid-1",
                "user_id": "user-2",
                "amount": 1672.0,
                "currency": "INR",
                "status": "paid",
                "metadata": {"gateway": "razorpay", "payment_id": "pay_123", "usdt_credited": 19.0},
                "created_at": now,
            },
            {
                "id": "tx-init-1",
                "user_id": "user-3",
                "amount": 500.0,
                "currency": "INR",
                "status": "initiated",
                "metadata": {"gateway": "razorpay"},
                "created_at": now,
            },
        ],
        "ai_trader_configs": [
            {"user_id": "user-2", "status": "ACTIVE", "execution_mode": "PAPER", "selection_mode": "AUTO"},
            {"user_id": "ghost-user-9999", "status": "STOPPED", "execution_mode": "PAPER", "selection_mode": "MANUAL"},
        ],
        "ai_trader_vaults": [
            {"user_id": "user-2", "mode": "PAPER", "allocated_capital_usdt": 100.0, "realized_pnl_usdt": -17.71},
        ],
        "bots": [
            {"id": "bot-1", "user_id": "user-2", "name": "BTC Hourly", "symbol": "BTCUSDT", "status": "active", "enabled": True, "created_at": now},
        ],
        "wallets": [{"id": "w-2", "user_id": "user-2", "wallet_type": "SPOT"}],
        "ledger_transactions": [
            {"id": "ltx-1", "user_id": "user-2", "type": "BUY", "status": "POSTED", "metadata": {"symbol": "ETHUSDT", "quote_amount": 55.25, "fee": 0.055}, "created_at": now},
            {"id": "ltx-2", "user_id": "user-2", "type": "DEPOSIT", "status": "POSTED", "metadata": {}, "created_at": now},
        ],
        "ledger_entries": [
            {"id": "le-1", "ledger_transaction_id": "ltx-2", "wallet_id": "w-2", "asset": "USDT", "direction": "CREDIT", "amount": 250.0, "created_at": now},
        ],
    })


def test_supabase_read_cache_and_invalidation():
    supabase_db.invalidate_table_cache(None)
    k = supabase_db._cache_key("users", "find_one", {"id": "u1"})
    supabase_db._cache_set(k, {"id": "u1", "name": "Alice"}, 10.0)
    hit, val = supabase_db._cache_get(k)
    assert hit is True and val["name"] == "Alice"
    supabase_db.invalidate_table_cache("users")
    hit2, _ = supabase_db._cache_get(k)
    assert hit2 is False


def test_plans_runtime_overrides():
    old = plans.get_runtime_overrides()
    try:
        plans.set_runtime_overrides({
            "free": {"price_monthly": 99.0, "limits": {"signals_per_day": 10}},
            "pro": {"price_monthly": 29.0, "limits": {"signals_per_day": 250, "max_bots": 8}},
        })
        assert plans.get_plan("free")["price_monthly"] == 0.0
        assert plans.get_plan("free")["limits"]["signals_per_day"] == 10
        assert plans.get_plan("pro")["price_monthly"] == 29.0
        assert plans.get_plan("pro")["limits"]["max_bots"] == 8
    finally:
        plans.set_runtime_overrides(old)


def test_ledger_history_enrichment():
    fake_db = _seed_db()
    rows = asyncio.run(ledger_service.get_ledger_history(fake_db, "user-2", limit=10))
    by_id = {r["id"]: r for r in rows}
    assert by_id["ltx-1"]["amount"] == 55.25
    assert by_id["ltx-1"]["asset"] == "USDT"
    assert by_id["ltx-1"]["fee"] == 0.055
    assert by_id["ltx-2"]["amount"] == 250.0
    assert by_id["ltx-2"]["asset"] == "USDT"


def test_ai_signals_404_cooldown():
    ai_signals._LLM_COOLDOWNS.clear()
    ai_signals._mark_llm_cooldown("gemini:models/gemini-2.5-pro", 3600.0)
    assert ai_signals._is_llm_cooling("gemini:models/gemini-2.5-pro") is True
    assert ai_signals._LLM_COOLDOWNS["gemini:models/gemini-2.5-pro"] - time.time() > 3500
    ai_signals._LLM_COOLDOWNS.clear()


def test_admin_owner_controls_and_settings_endpoints():
    import server
    from api import admin_api

    fake_db = _seed_db()
    admin_api._clear_admin_cache()
    owner_token = create_access_token("owner-1", "boreddyravikanthreddy35@gmail.com", session_id="s-owner-cur", token_version=0)
    user_token = create_access_token("user-2", "trader@example.com", session_id="s-u2", token_version=0)
    owner_hdr = {"Authorization": f"Bearer {owner_token}"}
    user_hdr = {"Authorization": f"Bearer {user_token}"}

    old_overrides = plans.get_runtime_overrides()
    try:
        with patch.object(server, "db", fake_db):
            client = TestClient(server.app)

            # 1. Public platform status endpoint
            ps = client.get("/api/platform/status")
            assert ps.status_code == 200
            assert "banner_enabled" in ps.json()
            assert "spot_trading_enabled" in ps.json()

            # 2. Non-admin RBAC guard intact
            denied = client.get("/api/admin/overview", headers=user_hdr)
            assert denied.status_code == 403

            # 3. Overview fixes: revenue ₹1,672 + active_users_7d excludes orphan + free count
            ov = client.get("/api/admin/overview", headers=owner_hdr)
            assert ov.status_code == 200
            m = ov.json()["metrics"]
            assert m["total_users"] == 3
            assert m["active_users_7d"] == 1  # ghost session excluded!
            assert m["revenue_inr_verified"] == 1672.0
            assert m["revenue_usdt_credited"] == 19.0
            assert m["total_subscriptions"] == 1
            assert m["free_subscribers"] == 2

            # 4. Subscriptions counts Free users accurately
            subs = client.get("/api/admin/subscriptions", headers=owner_hdr)
            assert subs.status_code == 200
            assert subs.json()["free_users_count"] == 2
            by_pid = {p["id"]: p["active_users"] for p in subs.json()["plans"]}
            assert by_pid["free"] == 2 and by_pid["pro"] == 1

            # 5. Bots labels orphaned config cleanly & uses UPPERCASE status
            bots = client.get("/api/admin/bots", headers=owner_hdr)
            assert bots.status_code == 200
            traders = {t["user_id"]: t for t in bots.json()["ai_traders"]}
            assert traders["ghost-user-9999"]["is_orphaned"] is True
            assert "Orphaned" in traders["ghost-user-9999"]["email"]
            assert traders["user-2"]["status"] == "ACTIVE"

            # 6. Refund guard rejects marking unpaid initiated tx refunded
            bad_ref = client.post("/api/admin/payments/tx-init-1/refund-review", json={
                "review_status": "refunded_manual",
                "note": "Should be rejected",
                "confirm_text": "CONFIRM",
            }, headers=owner_hdr)
            assert bad_ref.status_code == 400

            # 7. Owner bot control writes UPPERCASE PAUSED and pause-all works
            ctl = client.post("/api/admin/bots/user-2/control", json={
                "action": "PAUSE",
                "reason": "Testing owner pause",
                "confirm_text": "CONFIRM",
            }, headers=owner_hdr)
            assert ctl.status_code == 200 and ctl.json()["new_status"] == "PAUSED"
            assert fake_db._tables["ai_trader_configs"][0]["status"] == "PAUSED"

            # Resume & global pause-all
            client.post("/api/admin/bots/user-2/control", json={"action": "RESUME", "reason": "Resume test", "confirm_text": "CONFIRM"}, headers=owner_hdr)
            pa = client.post("/api/admin/bots/pause-all", json={"reason": "Emergency drill", "confirm_text": "CONFIRM"}, headers=owner_hdr)
            assert pa.status_code == 200
            assert pa.json()["paused_ai_traders"] == 1
            assert pa.json()["paused_scheduled_bots"] == 1

            # 8. Owner cannot delete owner account; can edit & delete regular user
            del_owner = client.delete("/api/admin/users/owner-1?confirm_text=CONFIRM&reason=test", headers=owner_hdr)
            assert del_owner.status_code == 400
            ed = client.patch("/api/admin/users/user-3", json={
                "name": "Updated Free",
                "paper_cash_set": 25000,
                "live_trading_override": "deny",
                "reason": "Owner adjustment test",
                "confirm_text": "CONFIRM",
            }, headers=owner_hdr)
            assert ed.status_code == 200 and ed.json()["changes"]["paper_cash_set"] == 25000.0
            dl = client.delete("/api/admin/users/user-3?confirm_text=CONFIRM&reason=cleanup", headers=owner_hdr)
            assert dl.status_code == 200

            # 9. Broadcast, clear-cache, reconcile, expanded settings + plan_overrides
            bc = client.post("/api/admin/broadcast", json={"title": "Test Notice", "message": "Hello everyone", "target": "all", "severity": "INFO"}, headers=owner_hdr)
            assert bc.status_code == 200 and bc.json()["sent_count"] == 2

            cc = client.post("/api/admin/system/clear-cache", headers=owner_hdr)
            assert cc.status_code == 200

            st = client.patch("/api/admin/settings", json={
                "banner_enabled": True,
                "banner_message": "Maintenance at 02:00 UTC",
                "spot_trading_enabled": False,
                "plan_overrides": {"pro": {"price_monthly": 24.0}},
                "reason": "Test config update",
                "confirm_text": "CONFIRM",
            }, headers=owner_hdr)
            assert st.status_code == 200
            ps2 = client.get("/api/platform/status").json()
            assert ps2["banner_enabled"] is True and ps2["spot_trading_enabled"] is False
            assert plans.get_plan("pro")["price_monthly"] == 24.0

            # 10. CSV Export neutralizes formula injection
            exp = client.get("/api/admin/export/users", headers=owner_hdr)
            assert exp.status_code == 200 and "text/csv" in exp.headers.get("content-type", "")
            assert "'=HYPERLINK" in exp.text

            # 11. Auth sessions revoke-others keeps current session active
            ro = client.post("/api/auth/sessions/revoke-others", headers=owner_hdr)
            assert ro.status_code == 200 and ro.json()["revoked_count"] == 1
            sess_by_id = {s["id"]: s for s in fake_db._tables["user_sessions"]}
            assert sess_by_id["s-owner-cur"]["revoked"] is False
            assert sess_by_id["s-owner-old"]["revoked"] is True
    finally:
        plans.set_runtime_overrides(old_overrides)
        admin_api._clear_admin_cache()
