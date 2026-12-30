"""Tests for Institutional Real-Time Notification System (REST, WS, dedup, legacy parser)."""
import asyncio
import uuid
from fastapi.testclient import TestClient

from server import app, db
from services.notifications import emit_notification, serialize_notification


def _create_user(client):
    email = f"notif-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Notif Tester",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r.status_code == 200
    body = r.json()
    return email, body["user"]["id"], body["token"]


def test_legacy_notification_parser_extracts_fields():
    legacy = {
        "id": "leg-1",
        "user_id": "u1",
        "kind": "bot_skip",
        "title": "[AI Bot] skipped HOLD BTCUSDT",
        "body": "action HOLD not in allow_actions; confidence 0.4901 < min 0.65; Setup quality score: 69/100",
        "read": False,
        "created_at": "2026-12-21T02:33:00+00:00",
    }
    norm = serialize_notification(legacy)
    assert norm["category"] == "SKIPPED"
    assert norm["event_type"] == "SKIPPED_HOLD"
    assert norm["symbol"] == "BTCUSDT"
    assert norm["confidence"] == 49.01
    assert norm["setup_quality"] == 69
    assert norm["status"] == "SKIPPED"
    assert norm["is_read"] is False


def test_notifications_rest_dedup_filter_clear_and_auth():
    client = TestClient(app)
    assert client.get("/api/notifications").status_code == 401

    email, uid, token = _create_user(client)
    hdr = {"Authorization": f"Bearer {token}"}

    # Emit structured notifications + verify 60s dedup
    n1 = asyncio.run(
        emit_notification(
            db,
            user_id=uid,
            kind="bot_skip",
            event_type="SKIPPED_BUY",
            category="SKIPPED",
            symbol="BTCUSDT",
            title="[AI Bot] SKIPPED BUY BTCUSDT",
            body="Confidence below threshold",
            confidence=0.4901,
            setup_quality=69,
            risk_assessment="WAIT",
            status="SKIPPED",
        )
    )
    n1_dup = asyncio.run(
        emit_notification(
            db,
            user_id=uid,
            kind="bot_skip",
            event_type="SKIPPED_BUY",
            category="SKIPPED",
            symbol="BTCUSDT",
            title="[AI Bot] SKIPPED BUY BTCUSDT",
            body="Confidence below threshold",
            confidence=0.4901,
            setup_quality=69,
            risk_assessment="WAIT",
            status="SKIPPED",
        )
    )
    assert n1 is not None and n1_dup is None  # Deduplicated!

    asyncio.run(
        emit_notification(
            db,
            user_id=uid,
            kind="bot_trade",
            event_type="ORDER_FILLED",
            category="EXECUTED",
            symbol="ETHUSDT",
            title="[ORDER EXECUTED] BUY ETHUSDT",
            body="Mode: PAPER · FILLED",
            confidence=87.5,
            setup_quality=92,
            order_id="ord-test-123",
            risk_assessment="APPROVED",
            status="SUCCESS",
        )
    )

    # Filter by category & symbol search
    r_all = client.get("/api/notifications", headers=hdr)
    assert r_all.status_code == 200
    assert r_all.json()["unread_count"] == 2

    r_skip = client.get("/api/notifications", headers=hdr, params={"category": "SKIPPED", "search": "BTC"})
    assert len(r_skip.json()["notifications"]) == 1
    assert r_skip.json()["notifications"][0]["confidence"] == 49.01

    r_exec = client.get("/api/notifications", headers=hdr, params={"category": "EXECUTED"})
    assert len(r_exec.json()["notifications"]) == 1
    assert r_exec.json()["notifications"][0]["order_id"] == "ord-test-123"

    # Mark single read
    r_one = client.post(f"/api/notifications/{n1['id']}/read", headers=hdr)
    assert r_one.status_code == 200
    assert r_one.json()["unread_count"] == 1

    # Mark all read
    r_mr = client.post("/api/notifications/mark-read", headers=hdr)
    assert r_mr.status_code == 200
    assert r_mr.json()["unread_count"] == 0

    # Authenticated WebSocket connects and receives initial unread count
    with client.websocket_connect(f"/api/notifications/ws?token={token}") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connected"
        assert hello["unread_count"] == 0
        ws.send_text("ping")
        assert ws.receive_json()["type"] == "pong"

    # Clear notifications removes ONLY notifications
    r_clr = client.delete("/api/notifications/clear", headers=hdr)
    assert r_clr.status_code == 200
    assert r_clr.json()["deleted"] == 2

    # Clean up test user
    client.request("DELETE", "/api/auth/account", headers=hdr, json={"confirm_email": email})
