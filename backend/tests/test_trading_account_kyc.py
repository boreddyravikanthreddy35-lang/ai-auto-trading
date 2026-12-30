"""Comprehensive tests for DigiLocker OAuth 2.0/PKCE KYC, Bypass Prevention, Webhooks & Admin Audit."""
import asyncio
import hashlib
import hmac
import json
import os
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient

from server import app, db
from services import digilocker_kyc_service as dl
from services.admin_auth import PRIMARY_ADMIN_EMAIL
from services.auth import create_access_token


def _signup(client):
    em = f"kyc-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/api/auth/signup",
        json={
            "email": em,
            "password": "StrongPassword123!",
            "name": "KYC Tester",
            "accept_terms": True,
            "accept_privacy": True,
            "accept_security": True,
            "acknowledge_risk": True,
        },
    )
    assert r.status_code == 200, r.text
    b = r.json()
    return em, b["user"]["id"], {"Authorization": f"Bearer {b['token']}"}


def _cleanup(uid: str, acct_id: str = "", event_id: str = ""):
    async def _run():
        for col in (
            "trading_accounts",
            "kyc_verification_requests",
            "kyc_consent_records",
            "kyc_document_references",
            "kyc_status_history",
            "kyc_compliance_reviews",
            "kyc_audit_logs",
            "notifications",
            "users",
        ):
            key = "id" if col == "users" else "user_id"
            try:
                await getattr(db, col).delete_many({key: uid})
            except Exception:
                pass
        if acct_id:
            await db.admin_audit_logs.delete_many({"target_id": acct_id})
        if event_id:
            await db.kyc_webhook_events.delete_many({"event_id": event_id})
    asyncio.run(_run())


def test_trading_account_auth_guards():
    client = TestClient(app)
    assert client.get("/api/trading-account/summary").status_code == 401
    assert client.post("/api/trading-account/digilocker/initiate", json={"consent_accepted": True}).status_code == 401
    assert client.post("/api/trading-account/pan/verify", json={"pan_number": "ABCDE1234F"}).status_code == 401
    assert client.post("/api/trading-account/liveness/initiate").status_code == 401
    assert client.get("/api/trading-account/statement").status_code == 401
    assert client.post("/api/trading-account/activate-live", json={"user_confirmed": True}).status_code == 401
    assert client.get("/api/trading-account/admin/kyc-queue").status_code == 401
    assert client.get("/api/trading-account/admin/providers").status_code == 401
    assert client.get("/api/trading-account/admin/audit-logs").status_code == 401
    assert client.post("/api/trading-account/admin/u1/review", json={"decision": "APPROVE"}).status_code == 401
    assert client.post("/api/trading-account/admin/u1/documents/inspect", json={"reason": "Authorized compliance inspection", "acknowledge_confidentiality": True, "confirm_text": "CONFIRM"}).status_code == 401


def test_digilocker_oauth_consent_webhook_and_admin_bypass_block():
    client = TestClient(app)
    _em, uid, hdr = _signup(client)
    dl._RATE_BUCKETS.clear()
    acct_id = ""
    wh_id = f"wh-{uuid.uuid4().hex[:8]}"
    try:
        # 1. Summary creates unique SF-CTA ID with 8 verification steps and no secrets exposed
        s1 = client.get("/api/trading-account/summary", headers=hdr)
        assert s1.status_code == 200, s1.text
        body = s1.json()
        acct = body["account"]
        acct_id = acct["trading_account_id"]
        assert acct_id.startswith("SF-CTA-")
        assert len(body["verification_steps"]) == 8
        assert acct["live_trading_eligible"] is False
        assert "client_secret" not in s1.text.lower()

        # 2. DigiLocker requires explicit consent (400) and refuses unconfigured credentials (503)
        no_cons = client.post("/api/trading-account/digilocker/initiate", headers=hdr, json={"consent_accepted": False})
        assert no_cons.status_code == 400
        with patch.dict(os.environ, {"DIGILOCKER_CLIENT_ID": "", "DIGILOCKER_CLIENT_SECRET": "", "DIGILOCKER_REDIRECT_URI": ""}, clear=False):
            unconf = client.post("/api/trading-account/digilocker/initiate", headers=hdr, json={"consent_accepted": True})
            assert unconf.status_code == 503
            assert "provider configuration required" in unconf.text.lower()

        # 3. With DigiLocker credentials configured (sandbox), produces official PKCE OAuth URL & records consent
        fake_env = {
            "DIGILOCKER_CLIENT_ID": "dl_test_client",
            "DIGILOCKER_CLIENT_SECRET": "dl_test_secret",
            "DIGILOCKER_REDIRECT_URI": "http://localhost:8000/api/trading-account/digilocker/callback",
            "DIGILOCKER_ENVIRONMENT": "sandbox",
            "KYC_PROVIDER_WEBHOOK_SECRET": "wh_sec_test_123",
        }
        with patch.dict(os.environ, fake_env, clear=False):
            dl_init = client.post("/api/trading-account/digilocker/initiate", headers=hdr, json={"consent_accepted": True})
            assert dl_init.status_code == 200, dl_init.text
            dl_url = dl_init.json()["authorization_url"]
            assert dl_url.startswith("https://digilocker.meripehchaan.gov.in/public/oauth2/1/authorize?")
            assert "code_challenge_method=S256" in dl_url
            assert dl_init.json()["is_sandbox"] is True
            # Secret never returned to frontend
            assert "dl_test_secret" not in dl_init.text

            # Webhook signature verification + replay deduplication
            wh_payload = json.dumps({"event_id": wh_id, "provider": "test_kyc", "event_type": "STEP_VERIFIED", "user_id": uid, "step": "pan", "status": "VERIFIED", "environment": "sandbox"}).encode("utf-8")
            bad_wh = client.post("/api/trading-account/webhooks/kyc", content=wh_payload, headers={"Content-Type": "application/json", "X-KYC-Signature": "deadbeef"})
            assert bad_wh.status_code == 401
            valid_sig = hmac.new(b"wh_sec_test_123", wh_payload, hashlib.sha256).hexdigest()
            ok_wh1 = client.post("/api/trading-account/webhooks/kyc", content=wh_payload, headers={"Content-Type": "application/json", "X-KYC-Signature": valid_sig})
            assert ok_wh1.status_code == 200 and ok_wh1.json()["status"] == "processed"
            ok_wh2 = client.post("/api/trading-account/webhooks/kyc", content=wh_payload, headers={"Content-Type": "application/json", "X-KYC-Signature": valid_sig})
            assert ok_wh2.status_code == 200 and ok_wh2.json()["status"] == "duplicate_ignored"

        # 4. Consent history recorded for user; raw Aadhaar doc type still rejected
        cons = client.get("/api/trading-account/consent-history", headers=hdr)
        assert cons.status_code == 200 and len(cons.json()["consents"]) >= 1
        bad_aad = client.post("/api/trading-account/kyc/submit", headers=hdr, json={
            "full_legal_name": "Valid User", "date_of_birth": "1995-05-01",
            "mobile_number": "9876543210", "pan_number": "ABCDE1234F",
            "identity_doc_type": "AADHAAR",
            "residential_address": {"line1": "12 MG Road", "city": "Hyderabad", "state": "TS", "pincode": "500001"},
            "terms_accepted": True,
        })
        assert bad_aad.status_code == 400

        # 5. Ordinary user blocked 403 from Admin KYC endpoints
        assert client.get("/api/trading-account/admin/kyc-queue", headers=hdr).status_code == 403
        assert client.post(f"/api/trading-account/admin/{uid}/review", headers=hdr, json={"decision": "APPROVE"}).status_code == 403
        assert client.post(f"/api/trading-account/admin/{uid}/documents/inspect", headers=hdr, json={"reason": "Authorized compliance review", "acknowledge_confidentiality": True, "confirm_text": "CONFIRM"}).status_code == 403

        # 6. Admin CANNOT bypass missing verification checks via simple APPROVE button!
        adm_hdr = {"Authorization": f"Bearer {create_access_token('admin-kyc-test', PRIMARY_ADMIN_EMAIL)}"}
        bypass_try = client.post(f"/api/trading-account/admin/{uid}/review", headers=adm_hdr, json={"decision": "APPROVE"})
        assert bypass_try.status_code == 400
        assert "cannot bypass" in bypass_try.text.lower()

        # 6b. Document inspection strictly enforces reason >= 10 chars, confidentiality ack, and CONFIRM step-up
        assert client.post(f"/api/trading-account/admin/{uid}/documents/inspect", headers=adm_hdr, json={"reason": "short", "acknowledge_confidentiality": True, "confirm_text": "CONFIRM"}).status_code in (400, 422)
        assert client.post(f"/api/trading-account/admin/{uid}/documents/inspect", headers=adm_hdr, json={"reason": "Compliance review of onboarding documents", "acknowledge_confidentiality": False, "confirm_text": "CONFIRM"}).status_code == 400
        assert client.post(f"/api/trading-account/admin/{uid}/documents/inspect", headers=adm_hdr, json={"reason": "Compliance review of onboarding documents", "acknowledge_confidentiality": True, "confirm_text": "WRONG"}).status_code == 400
        insp_ok = client.post(f"/api/trading-account/admin/{uid}/documents/inspect", headers=adm_hdr, json={"reason": "Compliance review of onboarding documents", "acknowledge_confidentiality": True, "confirm_text": "CONFIRM"})
        assert insp_ok.status_code == 200, insp_ok.text
        insp_text = insp_ok.text.lower()
        for forbidden in ("pan_encrypted", "code_verifier_enc", "state_hash", "nonce_hash", "mobile_otp_hash", "dl_test_secret"):
            assert forbidden not in insp_text, f"Sensitive field leaked: {forbidden}"
        insp_body = insp_ok.json()
        assert insp_body["access_grant"]["ttl_seconds"] == 900
        assert "activity" in insp_body and "document_references" in insp_body

        # 7. After ALL required production verifications are recorded, Admin APPROVE succeeds; activation still requires trade-only exchange + user consent
        async def _mark_prod_verified():
            from services import crypto_vault
            await db.trading_accounts.update_one(
                {"user_id": uid},
                {"$set": {
                    "email_verified": True,
                    "mobile_verified": True,
                    "digilocker_verified": True,
                    "digilocker_environment": "production",
                    "pan_encrypted": crypto_vault.encrypt_secret("ABCDE1234F"),
                    "pan_verified": True,
                    "liveness_verified": True,
                    "terms_accepted": True,
                }},
            )

        asyncio.run(_mark_prod_verified())
        rev_ok = client.post(f"/api/trading-account/admin/{uid}/review", headers=adm_hdr, json={"decision": "APPROVE"})
        assert rev_ok.status_code == 200, rev_ok.text
        assert rev_ok.json()["account"]["kyc_status"] == "KYC_APPROVED"
        assert rev_ok.json()["account"]["live_trading_eligible"] is True

        # Still locked without user_confirmed & verified trade-only exchange API
        assert client.post("/api/trading-account/activate-live", headers=hdr, json={"user_confirmed": False}).status_code == 400
        assert client.post("/api/trading-account/activate-live", headers=hdr, json={"user_confirmed": True}).status_code == 400

        # Audit logs endpoint returns hash-chained entries
        al = client.get("/api/trading-account/admin/audit-logs", headers=adm_hdr)
        assert al.status_code == 200
        events = {row.get("event_type") for row in al.json()["audit_logs"]}
        assert "ADMIN_BYPASS_BLOCKED" in events
        assert "ADMIN_DOCUMENT_ACCESS_GRANTED" in events
    finally:
        _cleanup(uid, acct_id, wh_id)
