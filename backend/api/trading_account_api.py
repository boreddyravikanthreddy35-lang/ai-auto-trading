"""Individual Crypto Trading Account, DigiLocker OAuth 2.0/PKCE KYC & Owner-Admin Compliance API."""
import csv
import io
import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field

import server
from services import digilocker_kyc_service as dl, trading_account_service as tas
from services.admin_auth import log_admin_audit, require_admin, verify_admin_step_up
from services.auth import current_user
from services.notifications import emit_notification

router = APIRouter(prefix="/trading-account", tags=["trading-account"])


class AddressInput(BaseModel):
    line1: str = Field(..., min_length=3, max_length=200)
    city: str = Field(..., min_length=2, max_length=80)
    state: str = Field(..., min_length=2, max_length=80)
    pincode: str = Field(..., min_length=6, max_length=6)


class KycSubmitRequest(BaseModel):
    full_legal_name: str = Field(..., min_length=2, max_length=120)
    date_of_birth: str = Field(..., description="YYYY-MM-DD (18+ required)")
    mobile_number: str = Field(..., min_length=10, max_length=15)
    pan_number: str = Field(..., min_length=10, max_length=10)
    identity_doc_type: str = Field("DIGILOCKER_OAUTH2")
    residential_address: AddressInput
    terms_accepted: bool = Field(False)


class DigiLockerInitiateRequest(BaseModel):
    consent_accepted: bool = Field(False)
    policy_version: str = Field("2026-12", max_length=32)


class PanVerifyRequest(BaseModel):
    pan_number: str = Field(..., min_length=10, max_length=10)


class MobileSaveRequest(BaseModel):
    mobile_number: str = Field(..., min_length=10, max_length=15)


class OtpRequestInput(BaseModel):
    mobile_number: Optional[str] = Field(None, max_length=15)


class OtpVerifyRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=8)


class ActivateLiveRequest(BaseModel):
    user_confirmed: bool = Field(False)


class AdminKycReviewRequest(BaseModel):
    decision: str = Field(..., description="APPROVE | ACTIVATE | REQUEST_ADDITIONAL_INFO | REJECT | SUSPEND")
    reason: str = Field("", max_length=300)


class AdminInspectDocumentsRequest(BaseModel):
    reason: str = Field(..., min_length=10, max_length=300)
    acknowledge_confidentiality: bool = Field(False)
    confirm_text: str = Field("", max_length=32)
    totp_code: str = Field("", max_length=16)


class AdminProviderConfigRequest(BaseModel):
    provider_key: str = Field(..., min_length=2, max_length=64)
    provider_name: str = Field(..., min_length=2, max_length=120)
    environment: str = Field("sandbox", description="sandbox | production")
    enabled: bool = Field(False)
    approval_status: str = Field("PENDING_APPROVAL", description="PENDING_APPROVAL | APPROVED | DISABLED")
    notes: str = Field("", max_length=300)


def _frontend_base() -> str:
    return (os.environ.get("FRONTEND_URL") or "http://localhost:3000").rstrip("/")


@router.get("/summary")
async def get_trading_account_summary(user: Dict[str, Any] = Depends(current_user)):
    return {"status": "ok", **(await tas.build_account_summary(server.db, user))}


@router.get("/providers/status")
async def get_public_provider_status(user: Dict[str, Any] = Depends(current_user)):
    """Strictly non-secret configuration readiness booleans for the authenticated user."""
    return {"status": "ok", "providers": dl.get_provider_readiness(include_env_names=False)}


@router.post("/digilocker/initiate")
async def initiate_digilocker(
    req: DigiLockerInitiateRequest,
    request: Request,
    user: Dict[str, Any] = Depends(current_user),
):
    await tas.get_or_create_trading_account(server.db, user)
    ip = request.client.host if request.client else ""
    ua = request.headers.get("user-agent", "")
    try:
        return await dl.initiate_digilocker_oauth(
            server.db,
            user,
            consent_accepted=req.consent_accepted,
            ip_address=ip,
            user_agent=ua,
            policy_version=req.policy_version,
        )
    except LookupError as e:
        raise HTTPException(
            status_code=503,
            detail=str(e),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/digilocker/callback")
async def digilocker_oauth_callback(
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
    error_description: Optional[str] = Query(None),
):
    """Official OAuth 2.0 callback handler validating single-use state + PKCE server-side."""
    fe = _frontend_base()
    try:
        res = await dl.handle_digilocker_callback(
            server.db,
            code=code,
            state=state,
            error=error,
            error_description=error_description,
        )
        qs = urlencode({
            "tab": "kyc",
            "digilocker": "verified" if res.get("counts_for_production") else "sandbox",
            "refs": str(res.get("document_refs_saved", 0)),
        })
        return RedirectResponse(url=f"{fe}/trading-account?{qs}", status_code=302)
    except (ValueError, LookupError, RuntimeError) as e:
        qs = urlencode({"tab": "kyc", "digilocker": "error", "reason": str(e)[:200]})
        return RedirectResponse(url=f"{fe}/trading-account?{qs}", status_code=302)


@router.post("/pan/verify")
async def verify_pan_endpoint(req: PanVerifyRequest, user: Dict[str, Any] = Depends(current_user)):
    try:
        res = await tas.submit_pan_for_verification(server.db, user, req.pan_number)
        if not res.get("provider_configured"):
            raise HTTPException(status_code=503, detail=res["detail"])
        return res
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/liveness/initiate")
async def initiate_liveness_endpoint(user: Dict[str, Any] = Depends(current_user)):
    allowed, retry = dl.check_rate_limit(f"live_init:{user['id']}", max_hits=5, window_seconds=600)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Too many attempts. Retry in {retry}s.")
    prov = dl.get_provider_readiness()["kyc_provider"]
    if not prov["configured"]:
        raise HTTPException(
            status_code=503,
            detail="Provider Configuration Required: Selfie & Liveness verification requires authorized KYC provider credentials (KYC_PROVIDER_NAME, KYC_PROVIDER_API_KEY).",
        )
    return {
        "status": "provider_pending",
        "provider_configured": True,
        "provider_name": prov["provider_name"],
        "detail": f"Launch the authorized {prov['provider_name']} liveness SDK session; completion posts via signed webhook.",
    }


@router.post("/kyc/submit")
async def submit_kyc_application(req: KycSubmitRequest, user: Dict[str, Any] = Depends(current_user)):
    try:
        acct = await tas.submit_kyc(server.db, user, req.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await emit_notification(
        server.db,
        user_id=user["id"],
        kind="system",
        event_type="KYC_SUBMITTED",
        category="SYSTEM",
        title="[KYC SUBMITTED] Profile Saved (Verification Pending)",
        body=f"Trading Account {acct['trading_account_id']} metadata encrypted. Complete DigiLocker & provider checks.",
        status="INFO",
        dedup_ttl=5.0,
    )
    return {"status": "ok", "account": acct}


@router.post("/mobile/save")
async def save_mobile_number(req: MobileSaveRequest, user: Dict[str, Any] = Depends(current_user)):
    try:
        acct = await tas.save_mobile_number(server.db, user, req.mobile_number)
        return {"status": "ok", "account": acct}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/mobile/request-otp")
async def request_mobile_otp(req: OtpRequestInput = OtpRequestInput(), user: Dict[str, Any] = Depends(current_user)):
    try:
        return await tas.request_mobile_otp(server.db, user, mobile_override=req.mobile_number)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/mobile/verify-otp")
async def verify_mobile_otp(req: OtpVerifyRequest, user: Dict[str, Any] = Depends(current_user)):
    try:
        acct = await tas.verify_mobile_otp(server.db, user, req.code)
        return {"status": "ok", "account": acct}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/consent-history")
async def get_my_consents(user: Dict[str, Any] = Depends(current_user)):
    rows = await server.db.kyc_consent_records.find({"user_id": user["id"]}, {"_id": 0}).sort("consented_at", -1).limit(50).to_list(50)
    return {"status": "ok", "consents": rows}


@router.post("/webhooks/kyc")
async def receive_kyc_webhook(request: Request):
    """Signed inbound webhook receiver with replay deduplication."""
    raw = await request.body()
    sig = request.headers.get("X-KYC-Signature", "")
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")
    try:
        return await dl.process_kyc_webhook(server.db, raw, sig, payload)
    except LookupError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status_code=401, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/activate-live")
async def activate_live_trading(
    req: ActivateLiveRequest = ActivateLiveRequest(),
    user: Dict[str, Any] = Depends(current_user),
):
    """Strictly gates real-money trading activation on full verification + exchange API + user consent."""
    if not req.user_confirmed:
        raise HTTPException(status_code=400, detail="Explicit user authorization confirmation is required before activating live trading.")
    ok, _st, reason = await tas.check_live_trading_allowed(server.db, user["id"])
    if not ok:
        raise HTTPException(status_code=400, detail=reason)
    ex_docs = await server.db.exchange_settings.find({"user_id": user["id"]}, {"_id": 0}).to_list(20)
    trade_only_ok = any(d.get("last_test_status") == "ok" and d.get("withdrawals_enabled") is not True for d in ex_docs)
    if not trade_only_ok:
        raise HTTPException(
            status_code=400,
            detail="Live trading locked: verify trade-only exchange API credentials (with withdrawals disabled) in Settings first.",
        )
    now = datetime.now(tz=timezone.utc).isoformat()
    await server.db.trading_accounts.update_one(
        {"user_id": user["id"]},
        {"$set": {"kyc_status": "ACCOUNT_ACTIVE", "live_trading_activated": True, "live_activated_at": now, "updated_at": now}},
    )
    await dl.record_status_history(server.db, user_id=user["id"], from_status="KYC_APPROVED", to_status="ACCOUNT_ACTIVE", step_key="activation", actor_type="USER", actor_id=user["id"], reason="Live trading explicitly authorized")
    await dl.append_audit_log(server.db, event_type="LIVE_TRADING_ACTIVATED", user_id=user["id"], actor_id=user["id"])
    updated = await tas.get_or_create_trading_account(server.db, user)
    return {"status": "ok", "account": updated}


@router.get("/statement")
async def download_account_statement(
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    user: Dict[str, Any] = Depends(current_user),
):
    db = server.db
    uid = user["id"]
    acct = await tas.get_or_create_trading_account(db, user)
    ltxs = await db.ledger_transactions.find({"user_id": uid}, {"_id": 0}).sort("created_at", -1).to_list(500)
    wds = await db.withdrawals.find({"user_id": uid}, {"_id": 0}).sort("created_at", -1).to_list(200)

    def _in_range(ts: str) -> bool:
        day = str(ts or "")[:10]
        if date_from and day < date_from:
            return False
        if date_to and day > date_to:
            return False
        return True

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["SignalForge Crypto Trading Account Statement"])
    w.writerow(["Trading Account ID", acct["trading_account_id"]])
    w.writerow(["Account Holder", acct["account_holder_name"]])
    w.writerow(["KYC Status", acct["kyc_status"]])
    w.writerow(["Generated At (UTC)", datetime.now(tz=timezone.utc).isoformat()])
    w.writerow([])
    w.writerow(["timestamp", "category", "type", "reference_id", "asset", "amount", "status", "balanced"])
    for t in ltxs:
        if not _in_range(t.get("created_at", "")):
            continue
        m = t.get("metadata") or {}
        amt = m.get("amount") or m.get("quote_amount") or m.get("quote_received") or ""
        w.writerow([t.get("created_at"), "LEDGER", t.get("type"), t.get("reference_id"), m.get("asset") or m.get("symbol") or "USDT", amt, t.get("status"), t.get("balanced", True)])
    for wd in wds:
        if not _in_range(wd.get("created_at", "")):
            continue
        w.writerow([wd.get("created_at"), "WITHDRAWAL", wd.get("network"), wd.get("id"), wd.get("asset"), wd.get("amount"), wd.get("status"), ""])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{acct["trading_account_id"]}_statement.csv"'},
    )


# ── Owner-Only Admin KYC, Providers & Audit Logs ──────────────────────────────

@router.get("/admin/kyc-queue")
async def admin_kyc_queue(admin: Dict[str, Any] = Depends(require_admin)):
    db = server.db
    rows = await db.trading_accounts.find({}, {"_id": 0}).sort("updated_at", -1).to_list(500)
    safe = [tas._sanitize_account(r) for r in rows]
    doc_refs_all = await db.kyc_document_references.find({}, {"_id": 0}).to_list(2000)
    audit_all = await db.kyc_audit_logs.find({}, {"_id": 0}).to_list(2000)
    docs_by_user: Dict[str, int] = {}
    activity_by_user: Dict[str, int] = {}
    for dr in doc_refs_all:
        u = str(dr.get("user_id") or "")
        if u:
            docs_by_user[u] = docs_by_user.get(u, 0) + 1
    for al in audit_all:
        u = str(al.get("user_id") or "")
        if u:
            activity_by_user[u] = activity_by_user.get(u, 0) + 1
    for a in safe:
        uid_k = str(a.get("user_id") or "")
        a["documents_count"] = docs_by_user.get(uid_k, 0)
        a["activity_count"] = activity_by_user.get(uid_k, 0)
    total_users = await db.users.count_documents({})
    pending_kyc = sum(1 for a in safe if a["kyc_status"] in ("KYC_PENDING", "VERIFICATION_IN_PROGRESS", "ADDITIONAL_INFO_REQUIRED"))
    verified = sum(1 for a in safe if a["kyc_status"] in ("KYC_APPROVED", "ACCOUNT_ACTIVE"))
    suspended = sum(1 for a in safe if a["kyc_status"] == "ACCOUNT_SUSPENDED")
    deposits_cnt = await db.deposits.count_documents({})
    pending_wds = await db.withdrawals.count_documents({"status": "PENDING_REVIEW"})
    consents_cnt = await db.kyc_consent_records.count_documents({})
    return {
        "status": "ok",
        "counts": {
            "total_registered_users": total_users,
            "total_trading_accounts": len(safe),
            "verified_accounts": verified,
            "pending_kyc": pending_kyc,
            "suspended_accounts": suspended,
            "total_deposits": deposits_cnt,
            "pending_withdrawals": pending_wds,
            "consent_records": consents_cnt,
            "document_references": len(doc_refs_all),
        },
        "accounts": safe,
    }


@router.get("/admin/providers")
async def admin_get_providers(admin: Dict[str, Any] = Depends(require_admin)):
    configs = await server.db.kyc_provider_configs.find({}, {"_id": 0}).to_list(50)
    return {"status": "ok", "readiness": dl.get_provider_readiness(), "configs": configs}


@router.post("/admin/providers")
async def admin_update_provider(req: AdminProviderConfigRequest, admin: Dict[str, Any] = Depends(require_admin)):
    env = req.environment.strip().lower()
    if env not in ("sandbox", "production"):
        raise HTTPException(status_code=400, detail="environment must be sandbox or production")
    now = datetime.now(tz=timezone.utc).isoformat()
    doc = {
        "provider_key": req.provider_key.strip().lower(),
        "provider_name": req.provider_name.strip(),
        "environment": env,
        "enabled": bool(req.enabled),
        "approval_status": req.approval_status.strip().upper(),
        "notes": req.notes.strip(),
        "updated_by": admin.get("email"),
        "updated_at": now,
    }
    await server.db.kyc_provider_configs.update_one(
        {"provider_key": doc["provider_key"]}, {"$set": doc}, upsert=True
    )
    await dl.append_audit_log(
        server.db,
        event_type="ADMIN_PROVIDER_CONFIG_UPDATED",
        actor_id=admin.get("id"),
        actor_email=admin.get("email"),
        environment=env,
        metadata={"provider_key": doc["provider_key"], "enabled": doc["enabled"], "approval_status": doc["approval_status"]},
    )
    return {"status": "ok", "config": doc}


@router.get("/admin/audit-logs")
async def admin_get_kyc_audit_logs(admin: Dict[str, Any] = Depends(require_admin)):
    logs = await server.db.kyc_audit_logs.find({}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(100)
    reviews = await server.db.kyc_compliance_reviews.find({}, {"_id": 0}).sort("created_at", -1).limit(50).to_list(50)
    consents = await server.db.kyc_consent_records.find({}, {"_id": 0}).sort("consented_at", -1).limit(50).to_list(50)
    return {"status": "ok", "audit_logs": logs, "reviews": reviews, "consents": consents}


def _mask_uri(uri: str) -> str:
    clean = str(uri or "").strip()
    if len(clean) <= 16:
        return "••••" if clean else "—"
    return f"{clean[:6]}••••{clean[-6:]}"


def _mask_ip(ip: str) -> str:
    clean = str(ip or "").strip()
    if not clean:
        return "—"
    if "." in clean:
        parts = clean.split(".")
        if len(parts) == 4:
            return f"{parts[0]}.{parts[1]}.•.•"
    return f"{clean[:6]}•••"


def _mask_address(addr: Any) -> Optional[Dict[str, str]]:
    if not isinstance(addr, dict):
        return None
    line1 = str(addr.get("line1") or "").strip()
    masked_line = (f"{line1[:4]}••••" if len(line1) > 4 else "••••") if line1 else "—"
    return {
        "line1_masked": masked_line,
        "city": str(addr.get("city") or "—"),
        "state": str(addr.get("state") or "—"),
        "pincode": str(addr.get("pincode") or "—"),
    }


@router.post("/admin/{target_user_id}/documents/inspect")
async def admin_inspect_user_documents_and_activity(
    target_user_id: str,
    req: AdminInspectDocumentsRequest,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    """Step-up & reason-gated compliance inspection of masked document metadata & user activity."""
    db = server.db
    allowed, retry = dl.check_rate_limit(f"adm_doc_view:{admin['id']}", max_hits=30, window_seconds=600)
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Too many document inspection requests. Retry in {retry}s.")
    reason = str(req.reason or "").strip()
    if len(reason) < 10:
        raise HTTPException(status_code=400, detail="A compliance review reason of at least 10 characters is required to view documents.")
    if not req.acknowledge_confidentiality:
        raise HTTPException(status_code=400, detail="Acknowledge confidentiality & audit logging before accessing user document metadata.")
    await verify_admin_step_up(db, admin, req.confirm_text, req.totp_code)

    doc = await db.trading_accounts.find_one({"user_id": target_user_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Trading account not found")
    acct = tas._sanitize_account(doc)
    dob = str(acct.get("date_of_birth") or "")
    if len(dob) >= 4:
        acct["date_of_birth_masked"] = f"{dob[:4]}-••-••"
    else:
        acct["date_of_birth_masked"] = None
    acct.pop("date_of_birth", None)
    acct["residential_address_masked"] = _mask_address(acct.pop("residential_address", None))

    user_doc = await db.users.find_one({"id": target_user_id}, {"_id": 0})
    doc_refs_raw = await db.kyc_document_references.find({"user_id": target_user_id}, {"_id": 0}).sort("verified_at", -1).limit(50).to_list(50)
    doc_refs = [
        {
            "id": d.get("id"),
            "provider": d.get("provider"),
            "environment": d.get("environment"),
            "doc_type": d.get("doc_type"),
            "doc_name": d.get("doc_name"),
            "issuer": d.get("issuer"),
            "doc_uri_masked": _mask_uri(d.get("doc_uri") or ""),
            "issue_date": d.get("issue_date"),
            "verified_at": d.get("verified_at"),
        }
        for d in doc_refs_raw
    ]

    vreqs_raw = await db.kyc_verification_requests.find({"user_id": target_user_id}, {"_id": 0}).sort("created_at", -1).limit(30).to_list(30)
    vreqs = [
        {
            "id": r.get("id"),
            "provider": r.get("provider"),
            "environment": r.get("environment"),
            "step_key": r.get("step_key"),
            "status": r.get("status"),
            "failure_reason": r.get("failure_reason") or "",
            "created_at": r.get("created_at"),
            "expires_at": r.get("expires_at"),
        }
        for r in vreqs_raw
    ]

    consents_raw = await db.kyc_consent_records.find({"user_id": target_user_id}, {"_id": 0}).sort("consented_at", -1).limit(30).to_list(30)
    consents = [
        {
            "id": c.get("id"),
            "provider": c.get("provider"),
            "scope": c.get("scope"),
            "policy_version": c.get("policy_version"),
            "consented_at": c.get("consented_at"),
            "ip_masked": _mask_ip(c.get("ip_address") or ""),
        }
        for c in consents_raw
    ]

    status_history = await db.kyc_status_history.find({"user_id": target_user_id}, {"_id": 0}).sort("created_at", -1).limit(40).to_list(40)
    reviews = await db.kyc_compliance_reviews.find({"user_id": target_user_id}, {"_id": 0}).sort("created_at", -1).limit(30).to_list(30)
    kyc_audits = await db.kyc_audit_logs.find({"user_id": target_user_id}, {"_id": 0}).sort("created_at", -1).limit(50).to_list(50)
    acct_id = acct.get("trading_account_id") or target_user_id
    admin_actions = await db.admin_audit_logs.find({"target_id": acct_id}, {"_id": 0}).sort("created_at", -1).limit(30).to_list(30)

    ex_raw = await db.exchange_settings.find({"user_id": target_user_id}, {"_id": 0}).to_list(20)
    exchange_connectors = [
        {
            "exchange": e.get("exchange"),
            "environment": e.get("environment") or "live",
            "last_test_status": e.get("last_test_status") or "untested",
            "withdrawals_enabled": bool(e.get("withdrawals_enabled")),
            "updated_at": e.get("updated_at"),
        }
        for e in ex_raw
    ]

    notifs_raw = await db.notifications.find({"user_id": target_user_id}, {"_id": 0}).sort("created_at", -1).limit(15).to_list(15)
    notifications = [
        {
            "id": n.get("id"),
            "title": n.get("title"),
            "kind": n.get("kind"),
            "created_at": n.get("created_at"),
        }
        for n in notifs_raw
    ]

    deposits_cnt = await db.deposits.count_documents({"user_id": target_user_id})
    withdrawals_cnt = await db.withdrawals.count_documents({"user_id": target_user_id})
    positions_cnt = await db.positions.count_documents({"user_id": target_user_id})
    orders_cnt = await db.spot_orders.count_documents({"user_id": target_user_id})

    now = datetime.now(tz=timezone.utc).isoformat()
    await dl.append_audit_log(
        db,
        event_type="ADMIN_DOCUMENT_ACCESS_GRANTED",
        user_id=target_user_id,
        actor_id=admin.get("id"),
        actor_email=admin.get("email"),
        metadata={"trading_account_id": acct_id, "reason": reason, "docs_returned": len(doc_refs)},
    )
    await log_admin_audit(
        db,
        actor_id=admin.get("id"),
        actor_email=admin.get("email"),
        action="KYC_DOCUMENTS_INSPECTED",
        target_type="trading_account",
        target_id=acct_id,
        reason=reason,
        metadata={"target_user_id": target_user_id, "docs_returned": len(doc_refs)},
        request=request,
    )

    return {
        "status": "ok",
        "account": acct,
        "user_meta": {
            "email": (user_doc or {}).get("email") or acct.get("email") or "—",
            "created_at": (user_doc or {}).get("created_at") or acct.get("created_at"),
            "is_suspended": bool((user_doc or {}).get("is_suspended")) or acct.get("kyc_status") == "ACCOUNT_SUSPENDED",
        },
        "access_grant": {
            "granted_at": now,
            "granted_to": admin.get("email"),
            "reason": reason,
            "ttl_seconds": 900,
            "policy_notice": "Access is logged in the tamper-evident audit trail. Do not screenshot, copy, or redistribute masked compliance data.",
        },
        "document_storage_notice": (
            "SignalForge stores only provider-verified document metadata references (masked URI, issuer, type, timestamp). "
            "Raw 12-digit Aadhaar numbers, DigiLocker passwords, Aadhaar OTPs, and unencrypted identity PDFs are never collected or stored."
        ),
        "document_references": doc_refs,
        "verification_requests": vreqs,
        "consent_records": consents,
        "status_history": status_history,
        "compliance_reviews": reviews,
        "activity": {
            "audit_logs": [
                {
                    "id": l.get("id"),
                    "event_type": l.get("event_type"),
                    "actor_email": l.get("actor_email") or l.get("actor_id") or "SYSTEM",
                    "environment": l.get("environment"),
                    "created_at": l.get("created_at"),
                    "entry_hash_prefix": str(l.get("entry_hash") or "")[:12],
                }
                for l in kyc_audits
            ],
            "admin_actions": [
                {
                    "id": a.get("id"),
                    "action": a.get("action"),
                    "actor_email": a.get("actor_email"),
                    "reason": a.get("reason") or "",
                    "status": a.get("status"),
                    "created_at": a.get("created_at"),
                }
                for a in admin_actions
            ],
            "exchange_connectors": exchange_connectors,
            "notifications": notifications,
            "summary_counts": {
                "deposits": deposits_cnt,
                "withdrawals": withdrawals_cnt,
                "positions": positions_cnt,
                "spot_orders": orders_cnt,
            },
        },
    }


@router.post("/admin/{target_user_id}/review")
async def admin_review_kyc(
    target_user_id: str,
    req: AdminKycReviewRequest,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    """Owner/compliance review — STRICTLY PREVENTS bypassing missing mandatory identity/provider checks."""
    db = server.db
    doc = await db.trading_accounts.find_one({"user_id": target_user_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Trading account not found")

    dec = req.decision.strip().upper()
    mapping = {
        "APPROVE": "KYC_APPROVED",
        "ACTIVATE": "ACCOUNT_ACTIVE",
        "REQUEST_ADDITIONAL_INFO": "ADDITIONAL_INFO_REQUIRED",
        "REJECT": "KYC_REJECTED",
        "SUSPEND": "ACCOUNT_SUSPENDED",
    }
    if dec not in mapping:
        raise HTTPException(status_code=400, detail="decision must be APPROVE, ACTIVATE, REQUEST_ADDITIONAL_INFO, REJECT, or SUSPEND")

    missing: List[str] = []
    if dec in ("APPROVE", "ACTIVATE"):
        ex_docs = await db.exchange_settings.find({"user_id": target_user_id}, {"_id": 0}).to_list(20)
        ex_cnt = sum(1 for d in ex_docs if d.get("last_test_status") == "ok" and d.get("withdrawals_enabled") is not True) if dec == "ACTIVATE" else None
        missing = tas.get_missing_compliance_requirements(doc, exchange_verified_count=ex_cnt)
        if missing:
            await dl.append_audit_log(
                db,
                event_type="ADMIN_BYPASS_BLOCKED",
                user_id=target_user_id,
                actor_id=admin.get("id"),
                actor_email=admin.get("email"),
                metadata={"decision": dec, "missing_requirements": missing},
            )
            raise HTTPException(
                status_code=400,
                detail=f"Cannot {dec}: required provider/regulatory verification incomplete ({'; '.join(missing[:3])}). Administrators cannot bypass mandatory verification checks.",
            )

    new_status = mapping[dec]
    now = datetime.now(tz=timezone.utc).isoformat()
    await db.trading_accounts.update_one(
        {"user_id": target_user_id},
        {"$set": {
            "kyc_status": new_status,
            "rejection_reason": req.reason.strip() if dec in ("REJECT", "SUSPEND", "REQUEST_ADDITIONAL_INFO") else "",
            "reviewed_by": admin.get("email"),
            "reviewed_at": now,
            "updated_at": now,
        }},
    )
    await db.kyc_compliance_reviews.insert_one({
        "id": f"rev-{target_user_id[:6]}-{int(datetime.now(tz=timezone.utc).timestamp())}",
        "user_id": target_user_id,
        "trading_account_id": doc.get("trading_account_id"),
        "reviewer_id": admin.get("id"),
        "reviewer_email": admin.get("email"),
        "decision": dec,
        "reason": req.reason.strip(),
        "missing_requirements": missing,
        "created_at": now,
    })
    await dl.record_status_history(db, user_id=target_user_id, from_status=doc.get("kyc_status"), to_status=new_status, step_key="compliance", actor_type="ADMIN", actor_id=admin.get("id"), reason=req.reason)
    await dl.append_audit_log(db, event_type=f"ADMIN_KYC_{dec}", user_id=target_user_id, actor_id=admin.get("id"), actor_email=admin.get("email"), metadata={"new_status": new_status, "reason": req.reason.strip()})
    await log_admin_audit(
        db,
        actor_id=admin.get("id"),
        actor_email=admin.get("email"),
        action=f"KYC_{dec}",
        target_type="trading_account",
        target_id=doc.get("trading_account_id") or target_user_id,
        reason=req.reason,
        metadata={"target_user_id": target_user_id, "new_status": new_status},
        request=request,
    )
    await emit_notification(
        db,
        user_id=target_user_id,
        kind="system",
        event_type=f"KYC_{dec}",
        category="FAILED" if dec in ("REJECT", "SUSPEND") else "SYSTEM",
        title=f"[KYC UPDATE] Account {new_status.replace('_', ' ')}",
        body=req.reason or f"Your trading account {doc.get('trading_account_id')} status is now {new_status}.",
        status="RISK ALERT" if dec in ("REJECT", "SUSPEND") else "INFO",
    )
    updated = await db.trading_accounts.find_one({"user_id": target_user_id}, {"_id": 0})
    return {"status": "ok", "account": tas._sanitize_account(updated)}
