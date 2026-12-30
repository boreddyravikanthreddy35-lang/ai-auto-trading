"""SignalForge Super-Admin API (`/api/admin/*`).

Every endpoint strictly enforces `require_admin` on the server (default owner allowlist:
`boreddyravikanthreddy35@gmail.com`). High-risk mutations additionally enforce explicit
`CONFIRM` text + live TOTP 2FA verification (when 2FA is enabled) and record immutable
entries in `admin_audit_logs`. Zero fake stats; zero exposed credentials.
"""
import asyncio
import csv
import io
import json
import os
import time
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from api.auth_routes import CURRENT_POLICY_VERSION
from services import ai_signals, market_data, payment_gateway, plans, reconciliation_service, supabase_db
from services.admin_auth import (
    get_admin_emails,
    is_admin_email,
    log_admin_audit,
    require_admin,
    verify_admin_step_up,
)
from services.notifications import emit_notification

router = APIRouter(prefix="/admin", tags=["admin"])
_START_TIME = time.time()

DEFAULT_PLATFORM_CONFIG: Dict[str, Any] = {
    "id": "global",
    "maintenance_mode": False,
    "registrations_enabled": True,
    "ai_signals_enabled": True,
    "paper_trading_enabled": True,
    "live_trading_enabled": True,
    "spot_trading_enabled": True,
    "default_free_daily_signals": 5,
    "default_ai_model": "gemini_flash",
    "global_max_open_positions": 15,
    "admin_notification_alerts": True,
    "banner_enabled": False,
    "banner_message": "",
    "banner_severity": "info",
    "plan_overrides": {},
    "require_policy_version": CURRENT_POLICY_VERSION,
}

_ADMIN_LIST_CACHE: Dict[Tuple[str, str, Optional[str], int], Tuple[float, List[Dict[str, Any]]]] = {}
_ADMIN_CACHE_TTL_SECS = 5.0


def _clear_admin_cache() -> None:
    _ADMIN_LIST_CACHE.clear()


def _csv_safe(val: Any) -> Any:
    if isinstance(val, str) and val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{val}"
    return val


def _db():
    from server import db as _database
    return _database


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


async def _safe_list(coll_name: str, filt: Optional[Dict[str, Any]] = None, sort_col: Optional[str] = None, limit: int = 500) -> List[Dict[str, Any]]:
    # Always query unsorted and sort in Python so every admin tab hits the exact same
    # authoritative remote/fallback dataset and shares cache entries cleanly.
    key = (coll_name, json.dumps(filt or {}, sort_keys=True, default=str), None, limit)
    now = time.monotonic()
    hit = _ADMIN_LIST_CACHE.get(key)
    if hit and hit[0] > now:
        rows = hit[1]
    else:
        try:
            coll = getattr(_db(), coll_name)
            cur = coll.find(filt or {}, {"_id": 0})
            rows = await cur.limit(max(limit, 1000)).to_list(max(limit, 1000))
            if len(_ADMIN_LIST_CACHE) > 200:
                _ADMIN_LIST_CACHE.clear()
            _ADMIN_LIST_CACHE[key] = (now + _ADMIN_CACHE_TTL_SECS, rows)
        except Exception:
            rows = []
    if sort_col and rows:
        return sorted(rows, key=lambda x: str(x.get(sort_col) or ""), reverse=True)[:limit]
    return rows[:limit]


def _day_key(ts: Optional[str]) -> str:
    if not ts:
        return ""
    return str(ts)[:10]


def _safe_user_summary(u: Dict[str, Any]) -> Dict[str, Any]:
    email = str(u.get("email") or "").lower()
    return {
        "id": u.get("id"),
        "email": email,
        "name": u.get("name") or email.split("@")[0],
        "provider": u.get("provider", "email"),
        "picture": u.get("picture"),
        "two_factor_enabled": bool(u.get("two_factor_enabled", False)),
        "is_admin": is_admin_email(email),
        "role": "super_admin" if is_admin_email(email) else "user",
        "created_at": u.get("created_at"),
    }


def _latest_policy_map(acceptances: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for rec in sorted(acceptances, key=lambda x: str(x.get("accepted_at") or ""), reverse=True):
        uid = rec.get("user_id")
        if not uid:
            continue
        if uid not in out:
            out[uid] = rec
        elif rec.get("policy_version") == CURRENT_POLICY_VERSION and out[uid].get("policy_version") != CURRENT_POLICY_VERSION:
            out[uid] = rec
    return out


def _controls_map(controls: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    return {c["user_id"]: c for c in controls if c.get("user_id")}


def _subs_map(subs: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    return {s["user_id"]: s for s in subs if s.get("user_id")}


def _is_sub_active(sub: Optional[Dict[str, Any]]) -> bool:
    if not sub or sub.get("plan_id", "free") == "free":
        return False
    exp = sub.get("expires_at")
    if not exp:
        return True
    try:
        dt = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt > datetime.now(tz=timezone.utc)
    except Exception:
        return True


def _sanitize_tx(tx: Dict[str, Any]) -> Dict[str, Any]:
    meta = tx.get("metadata") if isinstance(tx.get("metadata"), dict) else {}
    currency = str(tx.get("currency") or "INR").upper()
    raw_inr = tx.get("amount_inr")
    if raw_inr is None:
        raw_amount = tx.get("amount")
        if raw_amount is not None:
            raw_inr = float(raw_amount) if currency == "INR" else float(raw_amount) * float(payment_gateway.INR_PER_USDT or 88.0)
        else:
            raw_inr = 0.0
    raw_usdt = tx.get("usdt_credited")
    if raw_usdt is None:
        raw_usdt = meta.get("usdt_credited") or 0.0
    gateway = tx.get("gateway") or meta.get("gateway") or ("stripe" if tx.get("session_id") else "unknown")
    payment_id = tx.get("payment_id") or meta.get("payment_id")
    purpose = tx.get("purpose") or meta.get("purpose") or (f"plan_{tx.get('plan_id')}" if tx.get("plan_id") else "wallet_deposit")
    return {
        "id": tx.get("id"),
        "user_id": tx.get("user_id"),
        "gateway": str(gateway).lower(),
        "gateway_order_id": tx.get("gateway_order_id") or tx.get("session_id"),
        "payment_id": payment_id,
        "receipt": tx.get("receipt"),
        "purpose": purpose,
        "plan_id": tx.get("plan_id"),
        "amount": float(tx.get("amount") if tx.get("amount") is not None else raw_inr),
        "amount_inr": round(float(raw_inr or 0.0), 2),
        "usdt_credited": round(float(raw_usdt or 0.0), 4),
        "currency": currency,
        "status": tx.get("status") or tx.get("payment_status") or "unknown",
        "refund_review_status": tx.get("refund_review_status") or None,
        "refund_review_note": tx.get("refund_review_note") or None,
        "created_at": tx.get("created_at"),
        "updated_at": tx.get("updated_at"),
    }


def _ai_models_status() -> List[Dict[str, Any]]:
    now = time.time()
    gemini_key = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    anthropic_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    emergent_key = bool(os.environ.get("EMERGENT_LLM_KEY"))
    cooldowns = getattr(ai_signals, "_LLM_COOLDOWNS", {}) or {}
    return [
        {
            "id": "gemini",
            "name": "Gemini 2.5 Pro",
            "provider": "Google GenAI",
            "configured": gemini_key or emergent_key,
            "cooling_down": bool(cooldowns.get("gemini", 0) > now),
            "cooldown_seconds": max(0, int(cooldowns.get("gemini", 0) - now)),
            "status": (
                "degraded" if cooldowns.get("gemini", 0) > now
                else ("online" if (gemini_key or emergent_key) else "not_configured")
            ),
        },
        {
            "id": "claude",
            "name": "Claude Sonnet 4.5",
            "provider": "Anthropic",
            "configured": anthropic_key or emergent_key,
            "cooling_down": bool(cooldowns.get("claude", 0) > now),
            "cooldown_seconds": max(0, int(cooldowns.get("claude", 0) - now)),
            "status": (
                "degraded" if cooldowns.get("claude", 0) > now
                else ("online" if (anthropic_key or emergent_key) else "not_configured")
            ),
        },
        {
            "id": "quant_engine",
            "name": "SignalForge Quant & 5-Agent Fallback",
            "provider": "Internal Deterministic Engine",
            "configured": True,
            "cooling_down": False,
            "cooldown_seconds": 0,
            "status": "online",
        },
    ]


def _market_sources_status() -> List[Dict[str, Any]]:
    now = time.time()
    failed = getattr(market_data, "_FAILED_SOURCES", set()) or set()
    cooldowns = getattr(market_data, "_SOURCE_COOLDOWNS", {}) or {}
    names = ["binance", "bybit", "kraken", "kucoin", "coindcx", "coingecko", "fear_greed"]
    out = []
    for n in names:
        exp = float(cooldowns.get(n, 0.0) or 0.0)
        rem = max(0, int(exp - now)) if exp > now else 0
        if n in failed:
            st = "offline"
        elif rem > 0:
            st = "cooldown"
        else:
            st = "healthy"
        out.append({"source": n, "status": st, "cooldown_seconds": rem})
    return out


# ── 1. Overview ───────────────────────────────────────────────────────────────

@router.get("/overview")
async def admin_overview(admin: Dict[str, Any] = Depends(require_admin)):
    (
        users, sessions, subs, txs, deposits, bots, ai_cfgs,
        signal_runs, ai_decisions, acceptances, inquiries, audits,
    ) = await asyncio.gather(
        _safe_list("users", limit=1000),
        _safe_list("user_sessions", sort_col="created_at", limit=500),
        _safe_list("subscriptions", limit=1000),
        _safe_list("payment_transactions", sort_col="created_at", limit=500),
        _safe_list("deposits", sort_col="created_at", limit=300),
        _safe_list("bots", limit=300),
        _safe_list("ai_trader_configs", limit=300),
        _safe_list("signal_runs", sort_col="created_at", limit=300),
        _safe_list("ai_decisions", sort_col="created_at", limit=300),
        _safe_list("policy_acceptances", sort_col="accepted_at", limit=1000),
        _safe_list("support_inquiries", sort_col="created_at", limit=300),
        _safe_list("admin_audit_logs", sort_col="created_at", limit=300),
    )

    now = datetime.now(tz=timezone.utc)
    since_7d = (now - timedelta(days=7)).isoformat()
    since_24h = (now - timedelta(hours=24)).isoformat()

    valid_user_ids = {u.get("id") for u in users if u.get("id")}
    active_user_ids = {
        s.get("user_id") for s in sessions
        if s.get("user_id") in valid_user_ids
        and not s.get("revoked")
        and str(s.get("last_seen_at") or s.get("created_at") or "") >= since_7d
    }
    sub_map = _subs_map(subs)
    active_subs = [sub_map[uid] for uid in valid_user_ids if _is_sub_active(sub_map.get(uid))]
    plan_counts = Counter(s.get("plan_id", "free") for s in active_subs)
    free_subscribers = max(0, len(valid_user_ids) - len(active_subs))

    clean_txs = [_sanitize_tx(t) for t in txs]
    paid_txs = [t for t in clean_txs if str(t.get("status") or "").lower() in ("paid", "captured", "settled", "completed", "success")]
    failed_txs = [t for t in clean_txs if str(t.get("status") or "").lower() in ("failed", "error", "cancelled")]
    pending_txs = [t for t in clean_txs if str(t.get("status") or "").lower() in ("created", "pending", "initiated")]
    revenue_inr = sum(float(t.get("amount_inr") or 0.0) for t in paid_txs)
    revenue_usdt = sum(float(t.get("usdt_credited") or 0.0) for t in paid_txs)

    active_ai_traders = sum(1 for c in ai_cfgs if str(c.get("status") or "").upper() == "ACTIVE")
    active_bots = sum(1 for b in bots if str(b.get("status") or "").lower() in ("active", "running"))
    signals_24h = sum(1 for r in signal_runs if str(r.get("created_at") or "") >= since_24h)
    rejected_decisions = sum(1 for d in ai_decisions if d.get("risk_rejection_reason"))

    pol_map = _latest_policy_map(acceptances)
    accepted_current = sum(
        1 for u in users
        if pol_map.get(u.get("id"), {}).get("policy_version") == CURRENT_POLICY_VERSION
        and pol_map.get(u.get("id"), {}).get("terms_accepted")
        and pol_map.get(u.get("id"), {}).get("privacy_accepted")
    )
    denied_admin_events = sum(1 for a in audits if a.get("status") == "denied")
    open_inquiries = sum(1 for q in inquiries if str(q.get("status") or "received") != "resolved")

    gw_status = payment_gateway.get_gateway_status().get("gateways", {})
    sources = _market_sources_status()
    degraded_sources = sum(1 for s in sources if s["status"] != "healthy")
    models = _ai_models_status()
    ai_online = sum(1 for m in models if m["status"] == "online")

    # Daily activity buckets (last 7 days UTC) from real records
    days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]
    sig_by_day = Counter(_day_key(r.get("created_at")) for r in signal_runs)
    tx_by_day = Counter(_day_key(t.get("created_at")) for t in txs)
    usr_by_day = Counter(_day_key(u.get("created_at")) for u in users)
    activity_series = [
        {
            "date": d[5:],
            "signals": sig_by_day.get(d, 0),
            "payments": tx_by_day.get(d, 0),
            "signups": usr_by_day.get(d, 0),
        }
        for d in days
    ]

    return {
        "metrics": {
            "total_users": len(users),
            "active_users_7d": len(active_user_ids),
            "total_subscriptions": len(active_subs),
            "free_subscribers": free_subscribers,
            "pro_subscribers": plan_counts.get("pro", 0),
            "elite_subscribers": plan_counts.get("elite", 0),
            "revenue_inr_verified": round(revenue_inr, 2),
            "revenue_usdt_credited": round(revenue_usdt, 2),
            "active_bots": active_bots,
            "active_ai_traders": active_ai_traders,
            "total_signal_runs": len(signal_runs),
            "signals_24h": signals_24h,
            "ai_decisions_logged": len(ai_decisions),
            "risk_rejections": rejected_decisions,
            "payments_total": len(txs),
            "payments_paid": len(paid_txs),
            "payments_pending": len(pending_txs),
            "payments_failed": len(failed_txs),
            "deposits_total": len(deposits),
            "policies_accepted_current": accepted_current,
            "policy_version": CURRENT_POLICY_VERSION,
            "open_inquiries": open_inquiries,
            "denied_admin_attempts": denied_admin_events,
        },
        "system_health": {
            "status": "healthy" if degraded_sources == 0 and ai_online >= 1 else "degraded",
            "uptime_seconds": int(time.time() - _START_TIME),
            "market_sources_degraded": degraded_sources,
            "ai_models_online": ai_online,
            "gateways": {
                k: {"configured": bool(v.get("configured")), "mode": v.get("mode")}
                for k, v in gw_status.items()
            },
        },
        "activity_series": activity_series,
        "generated_at": _now_iso(),
    }


# ── 2. User Management ────────────────────────────────────────────────────────

@router.get("/users")
async def admin_list_users(
    search: str = Query("", max_length=120),
    status_filter: str = Query("all"),
    admin: Dict[str, Any] = Depends(require_admin),
):
    users, ctrl_rows, sub_rows, acc_rows, sessions = await asyncio.gather(
        _safe_list("users", sort_col="created_at", limit=1000),
        _safe_list("user_account_controls", limit=1000),
        _safe_list("subscriptions", limit=1000),
        _safe_list("policy_acceptances", sort_col="accepted_at", limit=1000),
        _safe_list("user_sessions", limit=500),
    )
    controls = _controls_map(ctrl_rows)
    subs = _subs_map(sub_rows)
    pol_map = _latest_policy_map(acc_rows)
    sess_counts = Counter(s.get("user_id") for s in sessions if not s.get("revoked"))

    q = search.strip().lower()
    rows = []
    for u in users:
        base = _safe_user_summary(u)
        uid = base["id"]
        ctrl = controls.get(uid) or {}
        sub = subs.get(uid) or {}
        pol = pol_map.get(uid) or {}
        suspended = bool(ctrl.get("is_suspended")) and not base["is_admin"]
        plan_id = sub.get("plan_id", "free") if _is_sub_active(sub) else "free"
        pol_ok = bool(
            pol.get("policy_version") == CURRENT_POLICY_VERSION
            and pol.get("terms_accepted")
            and pol.get("privacy_accepted")
        )
        row = {
            **base,
            "is_suspended": suspended,
            "suspension_reason": ctrl.get("reason") if suspended else None,
            "plan_id": plan_id,
            "subscription_expires_at": sub.get("expires_at"),
            "policies_accepted": pol_ok,
            "policy_version": pol.get("policy_version"),
            "policy_accepted_at": pol.get("accepted_at"),
            "active_sessions": sess_counts.get(uid, 0),
        }
        if q and q not in row["email"] and q not in str(row["name"]).lower() and q not in str(uid).lower():
            continue
        if status_filter == "active" and suspended:
            continue
        if status_filter == "suspended" and not suspended:
            continue
        if status_filter == "pro" and plan_id != "pro":
            continue
        if status_filter == "elite" and plan_id != "elite":
            continue
        if status_filter == "policy_accepted" and not pol_ok:
            continue
        if status_filter == "policy_pending" and pol_ok:
            continue
        rows.append(row)

    return {"users": rows, "total": len(rows), "policy_version": CURRENT_POLICY_VERSION}


@router.get("/users/{user_id}")
async def admin_user_detail(user_id: str, admin: Dict[str, Any] = Depends(require_admin)):
    doc = await _db().users.find_one({"id": user_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    ctrl = await _db().user_account_controls.find_one({"user_id": user_id}, {"_id": 0}) or {}
    sub = await _db().subscriptions.find_one({"user_id": user_id}, {"_id": 0}) or {"plan_id": "free"}
    policies = await _safe_list("policy_acceptances", {"user_id": user_id}, sort_col="accepted_at", limit=20)
    sessions = await _safe_list("user_sessions", {"user_id": user_id}, sort_col="created_at", limit=20)
    wallets = await _safe_list("wallet_balances", {"user_id": user_id}, limit=50)
    txs = await _safe_list("payment_transactions", {"user_id": user_id}, sort_col="created_at", limit=20)
    ai_cfg = await _db().ai_trader_configs.find_one({"user_id": user_id}, {"_id": 0})
    audits = await _safe_list("admin_audit_logs", {"target_id": user_id}, sort_col="created_at", limit=30)

    return {
        "user": _safe_user_summary(doc),
        "control": {
            "is_suspended": bool(ctrl.get("is_suspended")) and not is_admin_email(doc.get("email")),
            "reason": ctrl.get("reason"),
            "updated_at": ctrl.get("updated_at"),
            "updated_by": ctrl.get("updated_by"),
        },
        "subscription": sub,
        "policy_history": policies,
        "active_sessions": [s for s in sessions if not s.get("revoked")],
        "wallet_balances": wallets,
        "transactions": [_sanitize_tx(t) for t in txs],
        "ai_trader_status": ai_cfg.get("status") if ai_cfg else None,
        "audit_history": audits,
    }


class UserStatusRequest(BaseModel):
    suspend: bool
    reason: str = Field(..., min_length=3, max_length=300)
    confirm_text: str = ""
    totp_code: str = ""


@router.post("/users/{user_id}/status")
async def admin_update_user_status(
    user_id: str,
    req: UserStatusRequest,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    target = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if is_admin_email(target.get("email")) and req.suspend:
        raise HTTPException(status_code=400, detail="Cannot suspend the authorized Super Admin account.")

    await verify_admin_step_up(db, admin, req.confirm_text, req.totp_code)

    now = _now_iso()
    await db.user_account_controls.update_one(
        {"user_id": user_id},
        {"$set": {
            "user_id": user_id,
            "is_suspended": bool(req.suspend),
            "reason": req.reason.strip(),
            "updated_at": now,
            "updated_by": admin["email"],
        }},
        upsert=True,
    )
    if req.suspend:
        new_tv = int(target.get("token_version", 0)) + 1
        try:
            await db.users.update_one({"id": user_id}, {"$set": {"token_version": new_tv}})
            await db.user_sessions.update_many({"user_id": user_id}, {"$set": {"revoked": True}})
        except Exception:
            pass

    action = "user_suspended" if req.suspend else "user_reactivated"
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action=action,
        target_type="user",
        target_id=user_id,
        reason=req.reason.strip(),
        metadata={"target_email": target.get("email")},
        request=request,
    )
    return {"status": "ok", "user_id": user_id, "is_suspended": bool(req.suspend), "updated_at": now}


class AdminUserEditRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    live_trading_override: Optional[Literal["default", "allow", "deny"]] = None
    paper_cash_set: Optional[float] = Field(None, ge=0.0, le=10_000_000.0)
    reason: str = Field("Owner updated user profile/controls", min_length=3, max_length=300)
    confirm_text: str = ""
    totp_code: str = ""


@router.patch("/users/{user_id}")
async def admin_edit_user(
    user_id: str,
    req: AdminUserEditRequest,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    target = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    await verify_admin_step_up(db, admin, req.confirm_text, req.totp_code)

    changes: Dict[str, Any] = {}
    if req.name is not None:
        clean_name = req.name.strip()
        if not clean_name:
            raise HTTPException(status_code=400, detail="Name cannot be empty")
        await db.users.update_one({"id": user_id}, {"$set": {"name": clean_name}})
        changes["name"] = clean_name

    if req.live_trading_override is not None:
        await db.user_account_controls.update_one(
            {"user_id": user_id},
            {"$set": {
                "user_id": user_id,
                "live_trading_override": req.live_trading_override,
                "updated_at": _now_iso(),
                "updated_by": admin["email"],
            }},
            upsert=True,
        )
        changes["live_trading_override"] = req.live_trading_override

    if req.paper_cash_set is not None:
        # Strictly adjusts SIMULATED Paper Sandbox cash only — never real wallets or ledgers.
        new_cash = round(float(req.paper_cash_set), 2)
        await db.portfolios.update_one(
            {"user_id": user_id},
            {"$set": {"user_id": user_id, "cash": new_cash, "updated_at": _now_iso()}},
            upsert=True,
        )
        changes["paper_cash_set"] = new_cash

    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="user_updated_by_owner",
        target_type="user",
        target_id=user_id,
        reason=req.reason.strip(),
        metadata={"target_email": target.get("email"), "changes": changes},
        request=request,
    )
    return {"status": "ok", "user_id": user_id, "changes": changes}


class AdminReasonStepUp(BaseModel):
    reason: str = Field(..., min_length=3, max_length=300)
    confirm_text: str = ""
    totp_code: str = ""


@router.post("/users/{user_id}/revoke-sessions")
async def admin_revoke_user_sessions(
    user_id: str,
    req: AdminReasonStepUp,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    target = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    await verify_admin_step_up(db, admin, req.confirm_text, req.totp_code)

    new_tv = int(target.get("token_version", 0)) + 1
    await db.users.update_one({"id": user_id}, {"$set": {"token_version": new_tv}})
    await db.user_sessions.update_many({"user_id": user_id}, {"$set": {"revoked": True}})
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="user_sessions_revoked",
        target_type="user",
        target_id=user_id,
        reason=req.reason.strip(),
        metadata={"target_email": target.get("email"), "token_version": new_tv},
        request=request,
    )
    return {"status": "ok", "user_id": user_id, "token_version": new_tv}


@router.delete("/users/{user_id}")
async def admin_delete_user(
    user_id: str,
    request: Request,
    confirm_text: str = Query(""),
    totp_code: str = Query(""),
    reason: str = Query("Owner deleted account"),
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    target = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if is_admin_email(target.get("email")):
        raise HTTPException(status_code=400, detail="Cannot delete the authorized Super Admin owner account.")
    await verify_admin_step_up(db, admin, confirm_text, totp_code)

    for coll in (
        "exchange_settings", "exchange_api_keys", "user_settings", "user_account_controls",
        "user_sessions", "login_activity", "watchlists", "alerts", "subscriptions",
        "bots", "notifications", "ai_trader_configs", "ai_trader_positions",
        "ai_trader_vaults", "policy_acceptances", "portfolios",
    ):
        try:
            await getattr(db, coll).delete_many({"user_id": user_id})
        except Exception:
            pass
    await db.users.delete_one({"id": user_id})
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="user_deleted_by_owner",
        target_type="user",
        target_id=user_id,
        reason=reason.strip()[:300],
        metadata={"deleted_email": target.get("email")},
        request=request,
    )
    return {"status": "ok", "deleted_user_id": user_id}


# ── 3. Terms & Privacy Policies Acceptance Viewer ─────────────────────────────

@router.get("/policies")
async def admin_list_policy_acceptances(
    search: str = Query("", max_length=120),
    status_filter: str = Query("all"),
    admin: Dict[str, Any] = Depends(require_admin),
):
    users, acceptances = await asyncio.gather(
        _safe_list("users", sort_col="created_at", limit=1000),
        _safe_list("policy_acceptances", sort_col="accepted_at", limit=2000),
    )
    pol_map = _latest_policy_map(acceptances)

    q = search.strip().lower()
    records = []
    accepted_count = 0
    for u in users:
        uid = u.get("id")
        email = str(u.get("email") or "").lower()
        name = u.get("name") or email.split("@")[0]
        rec = pol_map.get(uid)
        ok = bool(
            rec
            and rec.get("policy_version") == CURRENT_POLICY_VERSION
            and rec.get("terms_accepted")
            and rec.get("privacy_accepted")
        )
        if ok:
            accepted_count += 1
        item = {
            "user_id": uid,
            "name": name,
            "email": email,
            "provider": u.get("provider", "email"),
            "status": "accepted" if ok else "pending",
            "policy_version": rec.get("policy_version") if rec else None,
            "required_version": CURRENT_POLICY_VERSION,
            "terms_accepted": bool(rec.get("terms_accepted")) if rec else False,
            "privacy_accepted": bool(rec.get("privacy_accepted")) if rec else False,
            "security_accepted": bool(rec.get("security_accepted")) if rec else False,
            "risk_acknowledged": bool(rec.get("risk_acknowledged")) if rec else False,
            "no_liability_acknowledged": bool(rec.get("no_liability_acknowledged")) if rec else False,
            "accepted_at": rec.get("accepted_at") if rec else None,
            "source": rec.get("source") if rec else None,
            "ip": rec.get("ip") if rec else None,
            "user_agent": rec.get("user_agent") if rec else None,
        }
        if q and q not in email and q not in name.lower():
            continue
        if status_filter == "accepted" and not ok:
            continue
        if status_filter == "pending" and ok:
            continue
        records.append(item)

    return {
        "policy_version": CURRENT_POLICY_VERSION,
        "summary": {
            "total_users": len(users),
            "accepted": accepted_count,
            "pending": max(0, len(users) - accepted_count),
            "compliance_pct": round((accepted_count / len(users)) * 100, 1) if users else 0.0,
            "audit_records_total": len(acceptances),
        },
        "records": records,
    }


@router.get("/policies/export-csv")
async def admin_export_policies_csv(
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    data = await admin_list_policy_acceptances(search="", status_filter="all", admin=admin)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "user_id", "name", "email", "status", "policy_version",
        "terms_accepted", "privacy_accepted", "security_accepted",
        "risk_acknowledged", "no_liability_acknowledged",
        "accepted_at", "source", "ip",
    ])
    for r in data["records"]:
        w.writerow([
            r["user_id"], r["name"], r["email"], r["status"], r["policy_version"] or "",
            r["terms_accepted"], r["privacy_accepted"], r["security_accepted"],
            r["risk_acknowledged"], r["no_liability_acknowledged"],
            r["accepted_at"] or "", r["source"] or "", r["ip"] or "",
        ])
    await log_admin_audit(
        _db(),
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="policies_csv_exported",
        target_type="policy_acceptances",
        target_id=CURRENT_POLICY_VERSION,
        reason="Exported user policy acceptance audit CSV.",
        metadata={"row_count": len(data["records"])},
        request=request,
    )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="signalforge-policy-acceptances-{CURRENT_POLICY_VERSION}.csv"'},
    )


# ── 4. AI Signal Management ───────────────────────────────────────────────────

@router.get("/signals")
async def admin_signals(admin: Dict[str, Any] = Depends(require_admin)):
    runs, decisions = await asyncio.gather(
        _safe_list("signal_runs", sort_col="created_at", limit=150),
        _safe_list("ai_decisions", sort_col="created_at", limit=200),
    )
    by_model = Counter(str(r.get("model") or "unknown") for r in runs)
    by_symbol = Counter(str(r.get("symbol") or "unknown") for r in runs)
    reject_reasons = Counter(
        str(d.get("risk_rejection_reason")) for d in decisions if d.get("risk_rejection_reason")
    )
    history = [
        {
            "id": r.get("id"),
            "user_id": r.get("user_id"),
            "symbol": r.get("symbol"),
            "timeframe": r.get("timeframe"),
            "model": r.get("model"),
            "kline_source": r.get("kline_source"),
            "created_at": r.get("created_at"),
        }
        for r in runs[:100]
    ]
    recent_errors = [
        {
            "id": d.get("id"),
            "decision": d.get("decision"),
            "strategy": d.get("strategy"),
            "reason": d.get("risk_rejection_reason"),
            "model_version": d.get("model_version"),
            "created_at": d.get("created_at"),
        }
        for d in decisions
        if d.get("risk_rejection_reason")
    ][:40]

    return {
        "models": _ai_models_status(),
        "stats": {
            "total_signal_runs": len(runs),
            "by_model": dict(by_model),
            "top_symbols": [{"symbol": k, "count": v} for k, v in by_symbol.most_common(8)],
            "total_decisions_sampled": len(decisions),
            "risk_rejections_sampled": sum(reject_reasons.values()),
            "top_rejection_reasons": [{"reason": k, "count": v} for k, v in reject_reasons.most_common(6)],
        },
        "history": history,
        "errors": recent_errors,
    }


# ── 5. Trading Bot Monitoring ─────────────────────────────────────────────────

@router.get("/bots")
async def admin_bots(admin: Dict[str, Any] = Depends(require_admin)):
    bots, bot_runs, ai_cfgs, vaults, orders, user_rows = await asyncio.gather(
        _safe_list("bots", sort_col="created_at", limit=200),
        _safe_list("bot_runs", sort_col="created_at", limit=150),
        _safe_list("ai_trader_configs", limit=200),
        _safe_list("ai_trader_vaults", limit=200),
        _safe_list("ai_trader_orders", sort_col="created_at", limit=200),
        _safe_list("users", limit=1000),
    )
    users = {u.get("id"): u.get("email") for u in user_rows}

    vault_by_user: Dict[str, List[Dict[str, Any]]] = {}
    for v in vaults:
        vault_by_user.setdefault(v.get("user_id", ""), []).append(v)

    order_err_by_user = Counter(
        o.get("user_id") for o in orders if o.get("error") or str(o.get("status") or "").lower() in ("failed", "rejected", "error")
    )

    traders = []
    alerts = []
    for c in ai_cfgs:
        uid = c.get("user_id")
        err_count = order_err_by_user.get(uid, 0)
        uv = vault_by_user.get(uid, [])
        total_alloc = sum(float(v.get("allocated_capital_usdt") or 0.0) for v in uv)
        total_pnl = sum(float(v.get("realized_pnl_usdt") or 0.0) for v in uv)
        is_orphaned = uid not in users
        raw_status = str(c.get("status") or "STOPPED").upper()
        row = {
            "user_id": uid,
            "email": users.get(uid) or f"Orphaned ({str(uid)[:8]})",
            "is_orphaned": is_orphaned,
            "status": raw_status,
            "execution_mode": str(c.get("execution_mode") or "PAPER").upper(),
            "selection_mode": str(c.get("selection_mode") or "MANUAL").upper(),
            "display_currency": str(c.get("display_currency") or "INR").upper(),
            "allocated_usdt": round(total_alloc, 4),
            "realized_pnl_usdt": round(total_pnl, 4),
            "failed_orders": err_count,
            "last_cycle_at": c.get("last_cycle_at"),
            "last_cycle_summary": c.get("last_cycle_summary"),
        }
        traders.append(row)
        if err_count >= 2 or raw_status == "ERROR":
            alerts.append({
                "severity": "warning",
                "user_id": uid,
                "email": row["email"],
                "message": f"{err_count} failed/rejected AI Trader order(s) detected.",
            })

    failed_orders = [
        {
            "id": o.get("id"),
            "user_id": o.get("user_id"),
            "symbol": o.get("symbol"),
            "side": o.get("side"),
            "mode": o.get("mode"),
            "status": o.get("status"),
            "error": o.get("error"),
            "created_at": o.get("created_at"),
        }
        for o in orders
        if o.get("error") or str(o.get("status") or "").lower() in ("failed", "rejected", "error")
    ][:50]

    return {
        "ai_traders": traders,
        "scheduled_bots": bots,
        "recent_bot_runs": [
            {
                "id": br.get("id"),
                "bot_id": br.get("bot_id"),
                "user_id": br.get("user_id"),
                "symbol": br.get("symbol"),
                "model": br.get("model"),
                "status": br.get("status"),
                "created_at": br.get("created_at"),
            }
            for br in bot_runs[:60]
        ],
        "failed_orders": failed_orders,
        "alerts": alerts,
    }


class ForceStopBotRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=300)
    confirm_text: str = ""
    totp_code: str = ""


@router.post("/bots/{user_id}/stop")
async def admin_force_stop_bot(
    user_id: str,
    req: ForceStopBotRequest,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    cfg = await db.ai_trader_configs.find_one({"user_id": user_id}, {"_id": 0})
    if not cfg:
        raise HTTPException(status_code=404, detail="AI Auto Trader configuration not found for user")
    await verify_admin_step_up(db, admin, req.confirm_text, req.totp_code)
    now = _now_iso()
    await db.ai_trader_configs.update_one(
        {"user_id": user_id},
        {"$set": {"status": "PAUSED", "updated_at": now, "admin_paused_by": admin["email"]}},
    )
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="ai_trader_force_paused",
        target_type="ai_trader_config",
        target_id=user_id,
        reason=req.reason.strip(),
        request=request,
    )
    return {"status": "ok", "user_id": user_id, "new_status": "PAUSED"}


class BotControlRequest(BaseModel):
    action: Literal["PAUSE", "RESUME", "STOP", "DELETE"]
    reason: str = Field(..., min_length=3, max_length=300)
    confirm_text: str = ""
    totp_code: str = ""


@router.post("/bots/{user_id}/control")
async def admin_control_ai_trader(
    user_id: str,
    req: BotControlRequest,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    cfg = await db.ai_trader_configs.find_one({"user_id": user_id}, {"_id": 0})
    if not cfg:
        raise HTTPException(status_code=404, detail="AI Auto Trader configuration not found for user")
    await verify_admin_step_up(db, admin, req.confirm_text, req.totp_code)
    now = _now_iso()
    if req.action == "DELETE":
        await db.ai_trader_configs.delete_one({"user_id": user_id})
        new_status = "DELETED"
    else:
        status_map = {"PAUSE": "PAUSED", "RESUME": "ACTIVE", "STOP": "STOPPED"}
        new_status = status_map[req.action]
        await db.ai_trader_configs.update_one(
            {"user_id": user_id},
            {"$set": {"status": new_status, "updated_at": now, "admin_controlled_by": admin["email"]}},
        )
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action=f"ai_trader_{req.action.lower()}",
        target_type="ai_trader_config",
        target_id=user_id,
        reason=req.reason.strip(),
        metadata={"new_status": new_status},
        request=request,
    )
    return {"status": "ok", "user_id": user_id, "new_status": new_status}


@router.post("/bots/pause-all")
async def admin_pause_all_bots(
    req: ForceStopBotRequest,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    """Global Owner Kill Switch: pauses all ACTIVE AI Auto Traders and active scheduled bots."""
    db = _db()
    await verify_admin_step_up(db, admin, req.confirm_text, req.totp_code)
    now = _now_iso()
    cfgs = await _safe_list("ai_trader_configs", limit=500)
    paused_ai = 0
    for c in cfgs:
        if str(c.get("status") or "").upper() == "ACTIVE":
            await db.ai_trader_configs.update_one(
                {"user_id": c["user_id"]},
                {"$set": {"status": "PAUSED", "updated_at": now, "admin_paused_by": admin["email"]}},
            )
            paused_ai += 1
    sbots = await _safe_list("bots", limit=500)
    paused_sched = 0
    for b in sbots:
        if str(b.get("status") or "").lower() in ("active", "running") or b.get("enabled") is True:
            await db.bots.update_one(
                {"id": b["id"]},
                {"$set": {"status": "paused", "enabled": False, "updated_at": now}},
            )
            paused_sched += 1
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="global_pause_all_bots",
        target_type="platform",
        target_id="all_bots",
        reason=req.reason.strip(),
        metadata={"paused_ai_traders": paused_ai, "paused_scheduled_bots": paused_sched},
        request=request,
    )
    return {"status": "ok", "paused_ai_traders": paused_ai, "paused_scheduled_bots": paused_sched}


@router.post("/bots/scheduled/{bot_id}/toggle")
async def admin_toggle_scheduled_bot(
    bot_id: str,
    req: ForceStopBotRequest,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    bot = await db.bots.find_one({"id": bot_id}, {"_id": 0})
    if not bot:
        raise HTTPException(status_code=404, detail="Scheduled bot not found")
    cur_active = str(bot.get("status") or "").lower() in ("active", "running") or bool(bot.get("enabled"))
    new_enabled = not cur_active
    new_status = "active" if new_enabled else "paused"
    await db.bots.update_one(
        {"id": bot_id},
        {"$set": {"enabled": new_enabled, "status": new_status, "updated_at": _now_iso()}},
    )
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="scheduled_bot_toggled",
        target_type="bot",
        target_id=bot_id,
        reason=req.reason.strip(),
        metadata={"new_status": new_status, "owner_id": bot.get("user_id")},
        request=request,
    )
    return {"status": "ok", "bot_id": bot_id, "enabled": new_enabled, "new_status": new_status}


@router.delete("/bots/scheduled/{bot_id}")
async def admin_delete_scheduled_bot(
    bot_id: str,
    request: Request,
    confirm_text: str = Query(""),
    totp_code: str = Query(""),
    reason: str = Query("Owner deleted scheduled bot"),
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    bot = await db.bots.find_one({"id": bot_id}, {"_id": 0})
    if not bot:
        raise HTTPException(status_code=404, detail="Scheduled bot not found")
    await verify_admin_step_up(db, admin, confirm_text, totp_code)
    await db.bots.delete_one({"id": bot_id})
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="scheduled_bot_deleted",
        target_type="bot",
        target_id=bot_id,
        reason=reason.strip()[:300],
        request=request,
    )
    return {"status": "ok", "deleted_bot_id": bot_id}


# ── 6. Payment Management ─────────────────────────────────────────────────────

@router.get("/payments")
async def admin_payments(
    gateway_filter: str = Query("all"),
    status_filter: str = Query("all"),
    admin: Dict[str, Any] = Depends(require_admin),
):
    raw_txs, deposits, user_rows = await asyncio.gather(
        _safe_list("payment_transactions", sort_col="created_at", limit=500),
        _safe_list("deposits", sort_col="created_at", limit=200),
        _safe_list("users", limit=1000),
    )
    users = {u.get("id"): u.get("email") for u in user_rows}
    gw_raw = payment_gateway.get_gateway_status()

    txs = []
    totals = {"paid_inr": 0.0, "paid_usdt": 0.0, "paid_count": 0, "failed_count": 0, "pending_count": 0, "refund_flagged": 0}
    for t in raw_txs:
        clean = _sanitize_tx(t)
        clean["user_email"] = users.get(clean["user_id"], "unknown")
        st = str(clean["status"]).lower()
        if st in ("paid", "captured", "settled", "completed", "success"):
            totals["paid_count"] += 1
            totals["paid_inr"] += clean["amount_inr"]
            totals["paid_usdt"] += clean["usdt_credited"]
        elif st in ("failed", "error", "cancelled"):
            totals["failed_count"] += 1
        elif st in ("created", "pending", "initiated"):
            totals["pending_count"] += 1
        if clean.get("refund_review_status"):
            totals["refund_flagged"] += 1

        if gateway_filter != "all" and str(clean["gateway"] or "").lower() != gateway_filter.lower():
            continue
        if status_filter != "all" and st != status_filter.lower():
            continue
        txs.append(clean)

    safe_gateways = {}
    for k, v in (gw_raw.get("gateways") or {}).items():
        safe_gateways[k] = {
            "configured": bool(v.get("configured")),
            "mode": v.get("mode") or ("configured" if v.get("configured") else "unconfigured"),
            "currency": v.get("currency") or "",
        }

    totals["paid_inr"] = round(totals["paid_inr"], 2)
    totals["paid_usdt"] = round(totals["paid_usdt"], 2)

    return {
        "gateways": safe_gateways,
        "inr_per_usdt": gw_raw.get("inr_per_usdt", 88.0),
        "totals": totals,
        "transactions": txs,
        "deposits": deposits,
    }


class RefundReviewRequest(BaseModel):
    review_status: Literal["pending_review", "approved_manual", "rejected", "refunded_manual"]
    note: str = Field(..., min_length=3, max_length=400)
    confirm_text: str = ""
    totp_code: str = ""


@router.post("/payments/{tx_id}/refund-review")
async def admin_refund_review(
    tx_id: str,
    req: RefundReviewRequest,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    tx = await db.payment_transactions.find_one({"id": tx_id}, {"_id": 0})
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")
    tx_st = str(tx.get("status") or tx.get("payment_status") or "").lower()
    if req.review_status == "refunded_manual" and tx_st not in ("paid", "captured", "settled", "completed", "success"):
        raise HTTPException(status_code=400, detail="Only paid/captured transactions can be marked refunded.")
    await verify_admin_step_up(db, admin, req.confirm_text, req.totp_code)
    now = _now_iso()
    clean = _sanitize_tx(tx)
    await db.payment_transactions.update_one(
        {"id": tx_id},
        {"$set": {
            "refund_review_status": req.review_status,
            "refund_review_note": req.note.strip(),
            "updated_at": now,
        }},
    )
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="payment_refund_review_updated",
        target_type="payment_transaction",
        target_id=tx_id,
        reason=req.note.strip(),
        metadata={"review_status": req.review_status, "gateway": clean.get("gateway"), "amount_inr": clean.get("amount_inr")},
        request=request,
    )
    return {
        "status": "ok",
        "tx_id": tx_id,
        "refund_review_status": req.review_status,
        "note": "Manual review recorded. Gateway payout/refund settlement must still be executed inside the provider dashboard.",
    }


# ── 7. Subscription Management ────────────────────────────────────────────────

@router.get("/subscriptions")
async def admin_subscriptions(admin: Dict[str, Any] = Depends(require_admin)):
    subs, user_rows = await asyncio.gather(
        _safe_list("subscriptions", sort_col="updated_at", limit=1000),
        _safe_list("users", limit=1000),
    )
    users = {u.get("id"): u for u in user_rows if u.get("id")}
    sub_map = _subs_map(subs)
    catalog = plans.public_all()
    counts = Counter()
    rows = []
    for uid, u in users.items():
        s = sub_map.get(uid)
        pid = s.get("plan_id", "free") if s else "free"
        active = _is_sub_active(s)
        effective_pid = pid if active else "free"
        counts[effective_pid] += 1
        rows.append({
            "user_id": uid,
            "email": u.get("email", "unknown"),
            "name": u.get("name") or "—",
            "plan_id": effective_pid,
            "is_active": active,
            "activated_at": s.get("activated_at") if s else None,
            "expires_at": s.get("expires_at") if s else None,
            "updated_at": s.get("updated_at") if s else u.get("created_at"),
        })
    rows.sort(key=lambda r: (0 if r["is_active"] else 1, str(r.get("updated_at") or "")), reverse=False)
    return {
        "plans": [{**p, "active_users": counts.get(p["id"], 0)} for p in catalog],
        "plan_overrides": plans.get_runtime_overrides(),
        "subscriptions": rows,
        "total_users": len(users),
        "free_users_count": counts.get("free", 0),
        "estimated_mrr_usd": round(
            sum(counts.get(p["id"], 0) * float(p["price_monthly"]) for p in catalog), 2
        ),
    }


class OverridePlanRequest(BaseModel):
    plan_id: Literal["free", "pro", "elite"]
    days: int = Field(30, ge=1, le=365)
    reason: str = Field(..., min_length=3, max_length=300)
    confirm_text: str = ""
    totp_code: str = ""


@router.post("/subscriptions/{user_id}/override")
async def admin_override_subscription(
    user_id: str,
    req: OverridePlanRequest,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    target = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    await verify_admin_step_up(db, admin, req.confirm_text, req.totp_code)
    now = datetime.now(tz=timezone.utc)
    expires_at = None if req.plan_id == "free" else (now + timedelta(days=req.days)).isoformat()
    await db.subscriptions.update_one(
        {"user_id": user_id},
        {"$set": {
            "user_id": user_id,
            "plan_id": req.plan_id,
            "activated_at": now.isoformat(),
            "expires_at": expires_at,
            "updated_at": now.isoformat(),
            "updated_by_admin": admin["email"],
        }},
        upsert=True,
    )
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="subscription_overridden",
        target_type="subscription",
        target_id=user_id,
        reason=req.reason.strip(),
        metadata={"plan_id": req.plan_id, "days": req.days, "target_email": target.get("email")},
        request=request,
    )
    return {"status": "ok", "user_id": user_id, "plan_id": req.plan_id, "expires_at": expires_at}


# ── 8. Support Inquiries ──────────────────────────────────────────────────────

@router.get("/inquiries")
async def admin_inquiries(admin: Dict[str, Any] = Depends(require_admin)):
    rows = await _safe_list("support_inquiries", sort_col="created_at", limit=200)
    return {"inquiries": rows}


class InquiryStatusRequest(BaseModel):
    status: Literal["received", "in_progress", "resolved"]


@router.post("/inquiries/{ticket_id}/status")
async def admin_update_inquiry(
    ticket_id: str,
    req: InquiryStatusRequest,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    existing = await db.support_inquiries.find_one({"ticket_id": ticket_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Ticket not found")
    await db.support_inquiries.update_one(
        {"ticket_id": ticket_id},
        {"$set": {"status": req.status, "updated_at": _now_iso()}},
    )
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="support_ticket_updated",
        target_type="support_inquiry",
        target_id=ticket_id,
        reason=f"Marked ticket {req.status}",
        request=request,
    )
    return {"status": "ok", "ticket_id": ticket_id, "new_status": req.status}


# ── 9. Security & Audit Logs ──────────────────────────────────────────────────

@router.get("/audit-logs")
async def admin_audit_logs(
    status_filter: str = Query("all"),
    search: str = Query("", max_length=120),
    admin: Dict[str, Any] = Depends(require_admin),
):
    logs, logins = await asyncio.gather(
        _safe_list("admin_audit_logs", sort_col="created_at", limit=300),
        _safe_list("login_activity", sort_col="created_at", limit=100),
    )
    q = search.strip().lower()
    filtered = []
    denied_count = 0
    for l in logs:
        if l.get("status") == "denied":
            denied_count += 1
        if status_filter != "all" and str(l.get("status") or "").lower() != status_filter.lower():
            continue
        if q and q not in str(l.get("action") or "").lower() and q not in str(l.get("actor_email") or "").lower() and q not in str(l.get("reason") or "").lower():
            continue
        filtered.append(l)

    return {
        "logs": filtered,
        "denied_attempts_total": denied_count,
        "recent_logins": logins,
    }


# ── 10. System Monitoring ─────────────────────────────────────────────────────

@router.get("/system")
async def admin_system(admin: Dict[str, Any] = Depends(require_admin)):
    from services import supabase_db
    sources = _market_sources_status()
    models = _ai_models_status()
    gw_raw = payment_gateway.get_gateway_status().get("gateways", {})
    missing_tables = sorted(list(getattr(supabase_db, "_MISSING_REMOTE_TABLES", set()) or set()))
    alerts = []
    for s in sources:
        if s["status"] != "healthy":
            alerts.append({"severity": "warning", "component": f"Market Feed ({s['source']})", "message": f"Status: {s['status']} ({s['cooldown_seconds']}s cooldown remaining)."})
    for m in models:
        if m["status"] == "degraded":
            alerts.append({"severity": "warning", "component": m["name"], "message": f"Cooling down ({m['cooldown_seconds']}s). Quant fallback remains active."})
        elif m["status"] == "not_configured":
            alerts.append({"severity": "info", "component": m["name"], "message": "API key not set in backend environment."})
    if missing_tables:
        alerts.append({"severity": "info", "component": "Database Adapter", "message": f"{len(missing_tables)} table(s) currently using local backup fallback pending Supabase migration."})

    return {
        "status": "degraded" if any(a["severity"] == "warning" for a in alerts) else "healthy",
        "uptime_seconds": int(time.time() - _START_TIME),
        "database_mode": "supabase_with_fallback" if os.environ.get("USE_SUPABASE", "false").lower() == "true" else "mongodb",
        "fallback_tables": missing_tables,
        "market_sources": sources,
        "ai_models": models,
        "gateways": {k: {"configured": bool(v.get("configured")), "mode": v.get("mode")} for k, v in gw_raw.items()},
        "alerts": alerts,
        "checked_at": _now_iso(),
    }


# ── 11. Admin Settings ────────────────────────────────────────────────────────

@router.get("/settings")
async def admin_get_settings(admin: Dict[str, Any] = Depends(require_admin)):
    doc = await _db().platform_config.find_one({"id": "global"}, {"_id": 0}) or {}
    cfg = {**DEFAULT_PLATFORM_CONFIG, **doc}
    admin_user_doc = await _db().users.find_one({"id": admin["id"]}, {"_id": 0}) or {}
    return {
        "config": cfg,
        "authorized_admins": sorted(list(get_admin_emails())),
        "current_admin": {
            "email": admin["email"],
            "role": "super_admin",
            "two_factor_enabled": bool(admin_user_doc.get("two_factor_enabled", False)),
        },
        "policy_version": CURRENT_POLICY_VERSION,
    }


class PlatformConfigPatch(BaseModel):
    maintenance_mode: Optional[bool] = None
    registrations_enabled: Optional[bool] = None
    ai_signals_enabled: Optional[bool] = None
    paper_trading_enabled: Optional[bool] = None
    live_trading_enabled: Optional[bool] = None
    spot_trading_enabled: Optional[bool] = None
    default_free_daily_signals: Optional[int] = Field(None, ge=1, le=500)
    default_ai_model: Optional[str] = Field(None, max_length=60)
    global_max_open_positions: Optional[int] = Field(None, ge=1, le=50)
    admin_notification_alerts: Optional[bool] = None
    banner_enabled: Optional[bool] = None
    banner_message: Optional[str] = Field(None, max_length=300)
    banner_severity: Optional[Literal["info", "warning", "critical"]] = None
    plan_overrides: Optional[Dict[str, Any]] = None
    reason: str = Field("Updated platform configuration", min_length=3, max_length=300)
    confirm_text: str = ""
    totp_code: str = ""


@router.patch("/settings")
async def admin_update_settings(
    req: PlatformConfigPatch,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    await verify_admin_step_up(db, admin, req.confirm_text, req.totp_code)
    existing = await db.platform_config.find_one({"id": "global"}, {"_id": 0}) or {}
    updated = {**DEFAULT_PLATFORM_CONFIG, **existing}
    for field in (
        "maintenance_mode", "registrations_enabled", "ai_signals_enabled",
        "paper_trading_enabled", "live_trading_enabled", "spot_trading_enabled",
        "default_free_daily_signals", "default_ai_model", "global_max_open_positions",
        "admin_notification_alerts", "banner_enabled", "banner_message", "banner_severity",
    ):
        val = getattr(req, field)
        if val is not None:
            updated[field] = val
    if req.plan_overrides is not None:
        plans.set_runtime_overrides(req.plan_overrides)
        updated["plan_overrides"] = plans.get_runtime_overrides()
    updated["updated_at"] = _now_iso()
    updated["updated_by"] = admin["email"]
    await db.platform_config.update_one({"id": "global"}, {"$set": updated}, upsert=True)
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="platform_config_updated",
        target_type="platform_config",
        target_id="global",
        reason=req.reason.strip(),
        metadata={
            k: updated.get(k)
            for k in (
                "maintenance_mode", "registrations_enabled", "live_trading_enabled",
                "ai_signals_enabled", "spot_trading_enabled", "banner_enabled",
            )
        },
        request=request,
    )
    return {"status": "ok", "config": updated, "plans": plans.public_all()}


# ── 12. Owner Broadcast, Cache Clear, Reconciliation & CSV Exports ────────────

class BroadcastRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=120)
    message: str = Field(..., min_length=3, max_length=600)
    target: str = Field("all", description="'all' or specific user_id")
    severity: Literal["INFO", "WARNING", "CRITICAL"] = "INFO"


@router.post("/broadcast")
async def admin_broadcast_notification(
    req: BroadcastRequest,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    db = _db()
    if req.target == "all":
        targets = await _safe_list("users", limit=1000)
        uids = [u["id"] for u in targets if u.get("id")]
    else:
        u = await db.users.find_one({"id": req.target}, {"_id": 0})
        if not u:
            raise HTTPException(status_code=404, detail="Target user not found")
        uids = [req.target]

    sent = 0
    for uid in uids:
        try:
            doc = await emit_notification(
                db,
                user_id=uid,
                kind="system",
                title=f"[ADMIN] {req.title.strip()}",
                body=req.message.strip(),
                category="SYSTEM",
                event_type="ADMIN_BROADCAST",
                status=req.severity,
                dedup_ttl=5.0,
            )
            if doc:
                sent += 1
        except Exception:
            pass
    _clear_admin_cache()
    await log_admin_audit(
        db,
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="admin_broadcast_sent",
        target_type="notifications",
        target_id=req.target,
        reason=req.title.strip(),
        metadata={"recipients": sent, "severity": req.severity},
        request=request,
    )
    return {"status": "ok", "sent_count": sent}


@router.post("/system/clear-cache")
async def admin_clear_system_cache(
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    _clear_admin_cache()
    supabase_db.invalidate_table_cache(None)
    cleared_market = 0
    cleared_ai = 0
    try:
        mcache = getattr(market_data, "_CACHE", None)
        if mcache and hasattr(mcache, "_store"):
            cleared_market = len(mcache._store)
            mcache._store.clear()
        mcd = getattr(market_data, "_SOURCE_COOLDOWNS", None)
        if isinstance(mcd, dict):
            mcd.clear()
    except Exception:
        pass
    try:
        acd = getattr(ai_signals, "_LLM_COOLDOWNS", None)
        if isinstance(acd, dict):
            cleared_ai = len(acd)
            acd.clear()
    except Exception:
        pass
    await log_admin_audit(
        _db(),
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="system_cache_cleared",
        target_type="system",
        target_id="caches",
        reason="Owner cleared DB, admin, market, and AI cooldown caches.",
        metadata={"market_entries_cleared": cleared_market, "ai_cooldowns_cleared": cleared_ai},
        request=request,
    )
    return {
        "status": "ok",
        "market_entries_cleared": cleared_market,
        "ai_cooldowns_cleared": cleared_ai,
        "cleared_at": _now_iso(),
    }


@router.post("/system/reconcile")
async def admin_run_reconciliation(
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    res = await reconciliation_service.run_reconciliation(_db())
    _clear_admin_cache()
    await log_admin_audit(
        _db(),
        actor_id=admin["id"],
        actor_email=admin["email"],
        action="system_reconciliation_executed",
        target_type="reconciliation",
        target_id=str(res.get("id") or "manual"),
        reason="Owner executed platform-wide reconciliation audit.",
        metadata={"status": res.get("status"), "breaks_found": res.get("breaks_found", 0)},
        request=request,
    )
    return {"status": "ok", "reconciliation": res}


@router.get("/export/{kind}")
async def admin_export_csv(
    kind: Literal["users", "payments", "subscriptions", "audit-logs"],
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin),
):
    buf = io.StringIO()
    w = csv.writer(buf)
    if kind == "users":
        data = await admin_list_users(search="", status_filter="all", admin=admin)
        w.writerow(["id", "name", "email", "role", "provider", "plan_id", "is_suspended", "policies_accepted", "two_factor_enabled", "active_sessions", "created_at"])
        for u in data["users"]:
            w.writerow([_csv_safe(x) for x in [
                u["id"], u["name"], u["email"], u["role"], u["provider"], u["plan_id"],
                u["is_suspended"], u["policies_accepted"], u["two_factor_enabled"], u["active_sessions"], u["created_at"] or "",
            ]])
    elif kind == "payments":
        data = await admin_payments(gateway_filter="all", status_filter="all", admin=admin)
        w.writerow(["id", "user_email", "gateway", "purpose", "status", "amount", "currency", "amount_inr", "usdt_credited", "payment_id", "refund_review_status", "created_at"])
        for t in data["transactions"]:
            w.writerow([_csv_safe(x) for x in [
                t["id"], t["user_email"], t["gateway"], t["purpose"], t["status"], t["amount"],
                t["currency"], t["amount_inr"], t["usdt_credited"], t["payment_id"] or "",
                t["refund_review_status"] or "", t["created_at"] or "",
            ]])
    elif kind == "subscriptions":
        data = await admin_subscriptions(admin=admin)
        w.writerow(["user_id", "name", "email", "plan_id", "is_active", "activated_at", "expires_at", "updated_at"])
        for s in data["subscriptions"]:
            w.writerow([_csv_safe(x) for x in [
                s["user_id"], s["name"], s["email"], s["plan_id"], s["is_active"],
                s["activated_at"] or "", s["expires_at"] or "", s["updated_at"] or "",
            ]])
    else:
        data = await admin_audit_logs(status_filter="all", search="", admin=admin)
        w.writerow(["id", "created_at", "actor_email", "action", "status", "target_type", "target_id", "reason", "ip"])
        for l in data["logs"]:
            w.writerow([_csv_safe(x) for x in [
                l.get("id", ""), l.get("created_at", ""), l.get("actor_email", ""), l.get("action", ""),
                l.get("status", ""), l.get("target_type", ""), l.get("target_id", ""),
                l.get("reason", ""), l.get("ip", ""),
            ]])

    await log_admin_audit(
        _db(),
        actor_id=admin["id"],
        actor_email=admin["email"],
        action=f"admin_csv_exported_{kind}",
        target_type="export",
        target_id=kind,
        reason=f"Owner exported {kind} CSV.",
        request=request,
    )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="signalforge-{kind}.csv"'},
    )
