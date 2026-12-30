"""Security & RBAC tests for SignalForge Admin Dashboard API."""
import uuid
from fastapi.testclient import TestClient

from server import app
from services.admin_auth import PRIMARY_ADMIN_EMAIL
from services.auth import create_access_token


def _client():
    return TestClient(app)


def _admin_headers():
    token = create_access_token("admin-test-owner", PRIMARY_ADMIN_EMAIL, session_id="adm-sess", token_version=0)
    return {"Authorization": f"Bearer {token}"}


def test_admin_requires_auth_and_blocks_non_admin():
    client = _client()
    # Unauthenticated -> 401
    assert client.get("/api/admin/overview").status_code == 401

    # Ordinary user signup -> 403 across admin endpoints
    email = f"regular-{uuid.uuid4().hex[:8]}@example.com"
    r_su = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Regular Trader",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r_su.status_code == 200
    assert r_su.json()["user"]["is_admin"] is False
    assert r_su.json()["user"]["role"] == "user"
    user_hdr = {"Authorization": f"Bearer {r_su.json()['token']}"}

    for ep in ("/api/admin/overview", "/api/admin/users", "/api/admin/policies", "/api/admin/payments", "/api/admin/settings"):
        resp = client.get(ep, headers=user_hdr)
        assert resp.status_code == 403, f"Expected 403 on {ep}, got {resp.status_code}"

    # Cleanup
    client.request("DELETE", "/api/auth/account", headers=user_hdr, json={"confirm_email": email})


def test_owner_admin_endpoints_and_no_secret_leaks():
    client = _client()
    hdr = _admin_headers()

    for ep in (
        "/api/admin/overview",
        "/api/admin/users",
        "/api/admin/policies",
        "/api/admin/signals",
        "/api/admin/bots",
        "/api/admin/payments",
        "/api/admin/subscriptions",
        "/api/admin/inquiries",
        "/api/admin/audit-logs",
        "/api/admin/system",
        "/api/admin/settings",
    ):
        r = client.get(ep, headers=hdr)
        assert r.status_code == 200, f"Expected 200 on {ep}, got {r.status_code}: {r.text}"
        text = r.text.lower()
        assert "password_hash" not in text
        assert "two_factor_secret_enc" not in text
        assert "razorpay_key_secret" not in text

    # Policy CSV export
    rcsv = client.get("/api/admin/policies/export-csv", headers=hdr)
    assert rcsv.status_code == 200
    assert "text/csv" in rcsv.headers.get("content-type", "")
    assert "no_liability_acknowledged" in rcsv.text

    # Allowlist only contains owner Gmail by default
    rset = client.get("/api/admin/settings", headers=hdr).json()
    assert PRIMARY_ADMIN_EMAIL in rset["authorized_admins"]


def test_admin_suspend_user_and_revoke_session():
    client = _client()
    email = f"suspend-{uuid.uuid4().hex[:8]}@example.com"
    r_su = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Suspend Target",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r_su.status_code == 200
    uid = r_su.json()["user"]["id"]
    user_hdr = {"Authorization": f"Bearer {r_su.json()['token']}"}
    adm_hdr = _admin_headers()

    # Step-up blocks without CONFIRM
    r_bad = client.post(
        f"/api/admin/users/{uid}/status",
        headers=adm_hdr,
        json={"suspend": True, "reason": "Test suspension", "confirm_text": "nope"},
    )
    assert r_bad.status_code == 400

    # Suspend with CONFIRM
    r_susp = client.post(
        f"/api/admin/users/{uid}/status",
        headers=adm_hdr,
        json={"suspend": True, "reason": "Test suspension check", "confirm_text": "CONFIRM"},
    )
    assert r_susp.status_code == 200
    assert r_susp.json()["is_suspended"] is True

    # Suspended user's existing JWT is rejected immediately
    r_me_blocked = client.get("/api/auth/me", headers=user_hdr)
    assert r_me_blocked.status_code in (401, 403)

    # Reactivate & clean up
    r_res = client.post(
        f"/api/admin/users/{uid}/status",
        headers=adm_hdr,
        json={"suspend": False, "reason": "Test complete", "confirm_text": "CONFIRM"},
    )
    assert r_res.status_code == 200

    # Re-login works again & cleanup
    r_li = client.post("/api/auth/login", json={"email": email, "password": "StrongPassword123!"})
    assert r_li.status_code == 200
    clean_hdr = {"Authorization": f"Bearer {r_li.json()['token']}"}
    assert client.request("DELETE", "/api/auth/account", headers=clean_hdr, json={"confirm_email": email}).status_code == 200
