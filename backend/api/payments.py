"""
Subscription plans & real multi-gateway billing API (/api/payments/* + /api/webhook/stripe).

Supports real checkout & cryptographic/API verification via:
  - Stripe Checkout (USD)
  - Razorpay Orders + Checkout (INR)
  - Cashfree PG Orders + Checkout (INR)
"""
import json
from datetime import datetime, timezone
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from services import payment_gateway as pg
from services.auth import current_user, optional_user
from services.plans import PLANS, PAID_PLAN_IDS, public_all, public_plan, get_plan
from services.user_settings_service import render_invoice_html

router = APIRouter(prefix="/payments", tags=["payments"])


def _db():
    from server import db as _database
    return _database


def _now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _handle_gateway_error(exc: Exception):
    if isinstance(exc, pg.PaymentConfigError):
        raise HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, pg.PaymentVerificationError):
        raise HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, pg.PaymentGatewayError):
        raise HTTPException(status_code=502, detail=str(exc))
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=400, detail=str(exc))
    raise HTTPException(status_code=500, detail=f"Payment error: {exc}")


class CheckoutRequest(BaseModel):
    plan_id: str = Field(..., description="pro | elite")
    origin_url: str = Field(..., description="e.g. http://localhost:3000")
    gateway: Literal["stripe", "razorpay", "cashfree"] = Field("stripe", description="Payment gateway")
    customer_phone: Optional[str] = "9999999999"


class VerifyPlanRazorpayRequest(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


class VerifyPlanCashfreeRequest(BaseModel):
    order_id: str


@router.get("/plans")
async def list_plans():
    plans = public_all()
    for p in plans:
        p["price_inr"] = round(float(p["price_monthly"]) * pg.INR_PER_USDT, 2)
    return {"plans": plans, "inr_per_usdt": pg.INR_PER_USDT}


@router.get("/subscription")
async def my_subscription(user: Optional[Dict[str, Any]] = Depends(optional_user)):
    """Return the user's real active subscription from db.subscriptions (defaults to Free)."""
    if not user:
        free_plan = get_plan("free")
        return {
            "plan": public_plan(free_plan),
            "plan_id": "free",
            "expires_at": None,
            "status": "free",
            "usage": {
                "signals_today": 0,
                "signals_limit": free_plan["limits"]["signals_per_day"],
                "active_bots": 0,
                "max_bots": free_plan["limits"]["max_bots"],
                "testnet": free_plan["limits"]["testnet"],
            },
        }

    user_id = user["id"]
    db = _db()
    plan_id = "free"
    expires_at: Optional[str] = None
    sub_status = "free"

    try:
        sub = await db.subscriptions.find_one({"user_id": user_id}, {"_id": 0})
        if sub and sub.get("plan_id") in PAID_PLAN_IDS:
            exp_raw = sub.get("expires_at")
            is_active = True
            if exp_raw:
                try:
                    exp_dt = datetime.fromisoformat(exp_raw.replace("Z", "+00:00"))
                    if exp_dt <= _now():
                        is_active = False
                except Exception:
                    pass
            if is_active:
                plan_id = sub["plan_id"]
                expires_at = exp_raw
                sub_status = "active"
            else:
                sub_status = "expired"
    except Exception:
        pass

    plan = get_plan(plan_id) or get_plan("free")
    today_key = _now().strftime("%Y-%m-%d")
    try:
        signals_today = await db.signal_runs.count_documents({
            "user_id": user_id,
            "created_at": {"$regex": f"^{today_key}"},
        })
        active_bots = await db.bots.count_documents({"user_id": user_id, "active": True})
    except Exception:
        signals_today = 0
        active_bots = 0

    return {
        "plan": public_plan(plan),
        "plan_id": plan["id"],
        "expires_at": expires_at,
        "status": sub_status,
        "usage": {
            "signals_today": signals_today,
            "signals_limit": plan["limits"]["signals_per_day"],
            "active_bots": active_bots,
            "max_bots": plan["limits"]["max_bots"],
            "testnet": plan["limits"]["testnet"],
        },
    }


@router.post("/checkout")
async def create_checkout(
    req: CheckoutRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    if req.plan_id not in PAID_PLAN_IDS:
        raise HTTPException(status_code=400, detail=f"plan_id must be one of {PAID_PLAN_IDS}")

    plan = PLANS[req.plan_id]
    origin = req.origin_url.rstrip("/")
    db = _db()

    try:
        if req.gateway == "razorpay":
            amount_inr = round(float(plan["price_monthly"]) * pg.INR_PER_USDT, 2)
            return await pg.create_razorpay_order(
                db=db,
                user_id=user["id"],
                amount_inr=amount_inr,
                receipt_prefix=f"sub_{plan['id']}",
                purpose="subscription",
                plan_id=plan["id"],
                notes={"plan_name": plan["name"], "user_email": user.get("email", "")},
            )

        if req.gateway == "cashfree":
            amount_inr = round(float(plan["price_monthly"]) * pg.INR_PER_USDT, 2)
            return await pg.create_cashfree_order(
                db=db,
                user_id=user["id"],
                customer_email=user.get("email", ""),
                customer_name=user.get("name", "Trader"),
                customer_phone=req.customer_phone or "9999999999",
                amount_inr=amount_inr,
                return_url=f"{origin}/billing/success?cf_order_id={{order_id}}",
                purpose="subscription",
                plan_id=plan["id"],
            )

        # Default: Stripe Checkout
        return await pg.create_stripe_checkout_session(
            db=db,
            user_id=user["id"],
            user_email=user.get("email", ""),
            amount_usd=float(plan["price_monthly"]),
            product_name=f"SignalForge {plan['name']} Plan (Monthly)",
            success_url=f"{origin}/billing/success?session_id={{CHECKOUT_SESSION_ID}}",
            cancel_url=f"{origin}/billing/cancel",
            purpose="subscription",
            plan_id=plan["id"],
        )
    except Exception as e:
        _handle_gateway_error(e)


@router.post("/razorpay/verify")
async def verify_plan_razorpay(
    req: VerifyPlanRazorpayRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    try:
        res = await pg.process_successful_payment(
            db=_db(),
            user_id=user["id"],
            order_id=req.razorpay_order_id,
            payment_id=req.razorpay_payment_id,
            signature=req.razorpay_signature,
        )
        return {"status": "ok", **res}
    except Exception as e:
        _handle_gateway_error(e)


@router.post("/cashfree/verify")
async def verify_plan_cashfree(
    req: VerifyPlanCashfreeRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    try:
        res = await pg.verify_and_settle_cashfree_order(
            _db(),
            order_id=req.order_id,
            fallback_user_id=user["id"],
        )
        return {"status": "ok", **res}
    except Exception as e:
        _handle_gateway_error(e)


@router.get("/invoice/{session_id}")
async def download_invoice(
    session_id: str,
    user: Dict[str, Any] = Depends(current_user),
):
    """Download an HTML printable invoice for a user-owned payment transaction."""
    db = _db()
    tx = await db.payment_transactions.find_one(
        {"session_id": session_id, "user_id": user["id"]}, {"_id": 0}
    )
    if not tx:
        tx = await db.payment_transactions.find_one(
            {"id": session_id, "user_id": user["id"]}, {"_id": 0}
        )
    if not tx:
        raise HTTPException(status_code=404, detail="Invoice transaction not found")
    u_doc = await db.users.find_one({"id": user["id"]}, {"_id": 0}) or user
    html = render_invoice_html(tx, u_doc)
    return HTMLResponse(
        content=html,
        headers={"Content-Disposition": f'attachment; filename="signalforge-invoice-{session_id[:12]}.html"'},
    )


@router.get("/status/{session_id}")
async def get_status(session_id: str):
    """Verify & return billing session status for Stripe, Cashfree, or Razorpay."""
    db = _db()
    tx = await db.payment_transactions.find_one({"session_id": session_id}, {"_id": 0})
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")

    if tx.get("payment_status") != "paid":
        gateway = ((tx.get("metadata") or {}).get("gateway") or "").upper()
        try:
            if gateway == "CASHFREE" or session_id.startswith("cf_"):
                await pg.verify_and_settle_cashfree_order(db, session_id, fallback_user_id=tx.get("user_id"))
            elif gateway == "STRIPE" or session_id.startswith("cs_"):
                await pg.verify_and_settle_stripe_session(db, session_id, fallback_user_id=tx.get("user_id"))
        except Exception:
            pass
        tx = await db.payment_transactions.find_one({"session_id": session_id}, {"_id": 0}) or tx

    return {
        "session_id": tx["session_id"],
        "status": tx.get("status"),
        "payment_status": tx.get("payment_status"),
        "plan_id": tx.get("plan_id"),
        "gateway": (tx.get("metadata") or {}).get("gateway", "STRIPE"),
    }


@router.get("/history")
async def payment_history(user: Dict[str, Any] = Depends(current_user), limit: int = 30):
    cur = _db().payment_transactions.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).limit(limit)
    return {"transactions": await cur.to_list(limit)}


# ---- Stripe Webhook (/api/webhook/stripe) -----------------------------------

webhook_router = APIRouter(tags=["payments"])


@webhook_router.post("/webhook/stripe")
async def stripe_webhook(request: Request):
    raw_body = await request.body()
    sig = request.headers.get("Stripe-Signature", "")
    if not pg.verify_stripe_webhook_signature(raw_body, sig):
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook signature")

    try:
        event = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Malformed Stripe webhook payload")

    event_type = event.get("type", "")
    sess = (event.get("data") or {}).get("object") or {}
    session_id = sess.get("id")
    if not session_id:
        return {"status": "ignored"}

    if event_type in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        pay_status = sess.get("payment_status")
        if pay_status == "paid":
            meta = sess.get("metadata") or {}
            amount_total = float(sess.get("amount_total") or 0) / 100.0
            await pg.settle_verified_payment(
                _db(),
                session_id=session_id,
                gateway="STRIPE",
                payment_id=str(sess.get("payment_intent") or session_id),
                verified_amount=amount_total if amount_total > 0 else None,
                verified_currency=(sess.get("currency") or "usd").upper(),
                webhook_event=event_type,
                fallback_user_id=meta.get("user_id"),
                fallback_purpose=meta.get("purpose", "wallet_deposit"),
                fallback_plan_id=meta.get("plan_id"),
            )

    return {"status": "ok", "event": event_type}
