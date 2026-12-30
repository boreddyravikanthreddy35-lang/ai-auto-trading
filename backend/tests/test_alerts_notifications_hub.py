"""Tests for upgraded combined Price Alerts + Notification Center APIs."""
import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, List
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import server
from api import watch as watch_api
from services.auth import create_access_token


class _FakeCursor:
    def __init__(self, rows: List[Dict[str, Any]]):
        self._rows = [dict(r) for r in rows]

    def sort(self, key: str, direction: int = 1):
        self._rows.sort(key=lambda x: str(x.get(key) or ""), reverse=(direction < 0))
        return self

    def limit(self, n: int):
        self._rows = self._rows[:n]
        return self

    async def to_list(self, length: int = 100):
        return [dict(r) for r in self._rows[:length]]


class _FakeRes:
    def __init__(self, matched=0, modified=0, deleted=0):
        self.matched_count = matched
        self.modified_count = modified
        self.deleted_count = deleted


class _FakeCol:
    def __init__(self):
        self.docs: List[Dict[str, Any]] = []

    def _m(self, d, q):
        return all(d.get(k) == v for k, v in (q or {}).items())

    def find(self, q=None, proj=None):
        return _FakeCursor([d for d in self.docs if self._m(d, q)])

    async def find_one(self, q=None, proj=None):
        return next((dict(d) for d in self.docs if self._m(d, q)), None)

    async def insert_one(self, d):
        self.docs.append(dict(d))

    async def update_one(self, q, u):
        for d in self.docs:
            if self._m(d, q):
                d.update(u.get("$set", {}))
                return _FakeRes(matched=1, modified=1)
        return _FakeRes()

    async def update_many(self, q, u):
        cnt = 0
        for d in self.docs:
            if self._m(d, q):
                d.update(u.get("$set", {}))
                cnt += 1
        return _FakeRes(matched=cnt, modified=cnt)

    async def delete_one(self, q):
        for i, d in enumerate(self.docs):
            if self._m(d, q):
                self.docs.pop(i)
                return _FakeRes(deleted=1)
        return _FakeRes()

    async def delete_many(self, q):
        before = len(self.docs)
        self.docs = [d for d in self.docs if not self._m(d, q)]
        return _FakeRes(deleted=before - len(self.docs))

    async def count_documents(self, q=None):
        return sum(1 for d in self.docs if self._m(d, q))


class _FakeDB:
    def __init__(self):
        for n in ("users", "user_sessions", "alerts", "notifications", "watchlists"):
            setattr(self, n, _FakeCol())


@pytest.fixture()
def hub_client(monkeypatch):
    fdb = _FakeDB()
    monkeypatch.setattr(server, "db", fdb)
    asyncio.run(fdb.users.insert_one({"id": "u1", "email": "u1@example.com"}))
    asyncio.run(fdb.users.insert_one({"id": "u2", "email": "u2@example.com"}))
    monkeypatch.setattr(
        watch_api.md,
        "ticker_24hr",
        AsyncMock(return_value=([
            {"symbol": "BTCUSDT", "lastPrice": "50000", "priceChangePercent": "2.5", "quoteVolume": "250000000"},
        ], "bybit")),
    )
    return TestClient(server.app), fdb


def _hdr(uid: str, email: str):
    return {"Authorization": f"Bearer {create_access_token(uid, email)}"}


def test_alerts_live_enrichment_summary_and_controls(hub_client):
    client, _ = hub_client
    h1 = _hdr("u1", "u1@example.com")
    h2 = _hdr("u2", "u2@example.com")

    r1 = client.post("/api/watch/alerts", json={"symbol": "BTCUSDT", "condition": "above", "threshold": 52500}, headers=h1)
    assert r1.status_code == 200
    aid = r1.json()["id"]

    r2 = client.post("/api/watch/alerts", json={"symbol": "BTCUSDT", "condition": "pct_change_up", "threshold": 5.0}, headers=h1)
    assert r2.status_code == 200

    # Pause first alert
    assert client.patch(f"/api/watch/alerts/{aid}", json={"enabled": False}, headers=h1).status_code == 200
    # Cross-user blocked
    assert client.patch(f"/api/watch/alerts/{aid}", json={"enabled": True}, headers=h2).status_code == 404

    gl = client.get("/api/watch/alerts", headers=h1)
    assert gl.status_code == 200
    body = gl.json()
    assert body["summary"]["total"] == 2
    assert body["summary"]["active"] == 1
    assert body["summary"]["paused"] == 1
    row = [a for a in body["alerts"] if a["id"] == aid][0]
    assert row["current_price"] == 50000.0
    assert row["distance_pct"] == 5.0


def test_notifications_counts_filtered_mark_clear_and_csv(hub_client):
    client, fdb = hub_client
    h1 = _hdr("u1", "u1@example.com")
    now = datetime.now(tz=timezone.utc).isoformat()

    asyncio.run(fdb.notifications.insert_one({
        "id": "n1", "user_id": "u1", "category": "EXECUTED", "event_type": "ORDER_FILLED",
        "symbol": "BTCUSDT", "title": "[ORDER EXECUTED] BUY BTCUSDT", "body": "Filled", "read": False, "created_at": now,
    }))
    asyncio.run(fdb.notifications.insert_one({
        "id": "n2", "user_id": "u1", "category": "SYSTEM", "event_type": "PRICE_ALERT",
        "symbol": "ETHUSDT", "title": "[ALERT] ETHUSDT above 1590", "body": "Crossed", "read": False, "created_at": now,
    }))
    asyncio.run(fdb.notifications.insert_one({
        "id": "n3", "user_id": "u2", "category": "SYSTEM", "title": "Other user", "read": False, "created_at": now,
    }))

    res = client.get("/api/notifications", headers=h1)
    assert res.status_code == 200
    data = res.json()
    assert data["unread_count"] == 2
    assert data["category_counts"]["ALL"] == 2
    assert data["category_counts"]["EXECUTED"] == 1
    assert data["category_counts"]["SYSTEM"] == 1

    # Filtered mark-read marks ONLY EXECUTED
    mr = client.post("/api/notifications/mark-read?category=EXECUTED", headers=h1)
    assert mr.status_code == 200
    assert mr.json()["unread_count"] == 1

    # CSV export contains only u1 notifications
    csv_r = client.get("/api/notifications/export", headers=h1)
    assert csv_r.status_code == 200
    assert "text/csv" in csv_r.headers["content-type"]
    assert "BTCUSDT" in csv_r.text
    assert "Other user" not in csv_r.text

    # Clear read-only deletes ONLY n1 (read), preserves n2 (unread)
    cl = client.delete("/api/notifications/clear?only_read=true", headers=h1)
    assert cl.status_code == 200
    assert cl.json()["deleted"] == 1
    assert cl.json()["unread_count"] == 1
