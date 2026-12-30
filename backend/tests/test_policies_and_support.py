"""Tests for mandatory policy acceptance and public support/policy endpoints."""
import uuid
from fastapi.testclient import TestClient

from api.auth_routes import CURRENT_POLICY_VERSION
from server import app


def _client():
    return TestClient(app)


def test_support_policies_metadata():
    client = _client()
    r = client.get("/api/support/policies")
    assert r.status_code == 200
    data = r.json()
    assert data["policy_version"] == CURRENT_POLICY_VERSION
    assert "not responsible for trading profits, losses" in data["no_liability_summary"].lower()
    paths = {d["path"] for d in data["documents"]}
    assert {"/terms", "/privacy", "/security", "/risk-disclosure", "/refund-policy"} <= paths


def test_support_contact_creates_ticket():
    client = _client()
    r = client.post(
        "/api/support/contact",
        json={
            "name": "Test Trader",
            "email": "test.support@example.com",
            "category": "security",
            "subject": "Policy question",
            "message": "Testing contact ticket creation without sharing any secrets.",
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["ticket_id"].startswith("SF-")


def test_signup_requires_policy_acceptance_and_persists():
    client = _client()
    email = f"policy-{uuid.uuid4().hex[:8]}@example.com"

    # Must reject registration if policies are not accepted
    r_bad = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Policy Tester",
            "accept_terms": False,
            "accept_privacy": False,
            "acknowledge_risk": False,
        },
    )
    assert r_bad.status_code == 400

    # Succeeds when policies are explicitly accepted
    r_ok = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Policy Tester",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    user = body["user"]
    token = body["token"]
    assert user["policies_accepted"] is True
    assert user["policy_version"] == CURRENT_POLICY_VERSION
    assert user["policy_accepted_at"]

    headers = {"Authorization": f"Bearer {token}"}
    r_me = client.get("/api/auth/me", headers=headers)
    assert r_me.status_code == 200
    assert r_me.json()["policies_accepted"] is True

    # Reject incomplete accept-policies call
    r_inc = client.post(
        "/api/auth/accept-policies",
        headers=headers,
        json={
            "accept_terms": True,
            "accept_privacy": False,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r_inc.status_code == 400

    # Accept-policies endpoint succeeds when all boxes checked
    r_acc = client.post(
        "/api/auth/accept-policies",
        headers=headers,
        json={
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r_acc.status_code == 200
    assert r_acc.json()["user"]["policies_accepted"] is True

    # Clean up test user
    r_del = client.request(
        "DELETE",
        "/api/auth/account",
        headers=headers,
        json={"confirm_email": email},
    )
    assert r_del.status_code == 200
