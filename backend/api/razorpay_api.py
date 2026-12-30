"""
Unified Real Payment Gateway API - /api/payment/*
Supports Razorpay (INR), Cashfree (INR), Stripe (USD), and INR Payouts.
"""
import json
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import server
from services import payment_gateway as pg
from services.auth import current_user

router = APIRouter(prefix="/payment", tags=["payment-gateway"])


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


class CreateRazorpayOrderRequest(BaseModel):
    amount_inr: float = Field(..., ge=10, description="Amount in INR (min ₹10)")
    receipt_prefix: Optional[str] = "dep"
    notes: Optional[Dict[str, Any]] = None


class VerifyRazorpayPaymentRequest(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str
    amount_inr: Optional[float] = None


class CreateCashfreeOrderRequest(BaseModel):
    amount_inr: float = Field(..., ge=10, description="Amount in INR (min ₹10)")
    customer_phone: Optional[str] = "9999999999"
    return_url: Optional[str] = None


class VerifyCashfreeOrderRequest(BaseModel):
    order_id: str


class CreateStripeDepositRequest(BaseModel):
    amount_usd: float = Field(..., ge=1, description="Amount in USD (min $1)")
    origin_url: str = Field(..., description="Frontend origin e.g. http://localhost:3000")


class PayoutRequest(BaseModel):
    amount_inr: float = Field(..., ge=100, description="Amount in INR to withdraw (min ₹100)")
    payout_mode: str = Field("UPI", description="UPI or BANK")
    payout_address: str = Field(..., description="e.g. user@okhdfcbank or 1234567890 (HDFC0001234)")
    account_holder_name: Optional[str] = ""


@router.get("/config")
async def get_payment_config():
    """Returns public gateway configuration status and exchange rate (no secrets)."""
    status = pg.get_gateway_status()
    rzp = status["gateways"]["razorpay"]
    return {
        "gateway": "RAZORPAY" if rzp["configured"] else (
            "CASHFREE" if status["gateways"]["cashfree"]["configured"] else (
                "STRIPE" if status["gateways"]["stripe"]["configured"] else "NONE"
            )
        ),
        "configured_by": "platform_administrator",
        "ai_payment_control": "disabled",
        "key_id": rzp["key_id"],
        "currency": "INR",
        "inr_per_usdt": status["inr_per_usdt"],
        "gateways": status["gateways"],
    }


@router.get("/transactions")
async def list_payment_transactions(
    user: Dict[str, Any] = Depends(current_user),
    limit: int = 30,
):
    """Return user's real payment gateway transaction records."""
    rows = await server.db.payment_transactions.find(
        {"user_id": user["id"]}, {"_id": 0}
    ).sort("created_at", -1).limit(limit).to_list(limit)

    normalized = []
    for r in rows:
        meta = r.get("metadata") or {}
        normalized.append({
            "id": r.get("id"),
            "session_id": r.get("session_id"),
            "gateway": meta.get("gateway", "STRIPE"),
            "purpose": meta.get("purpose", "wallet_deposit"),
            "plan_id": r.get("plan_id"),
            "amount": r.get("amount"),
            "currency": (r.get("currency") or "inr").upper(),
            "status": r.get("status"),
            "payment_status": r.get("payment_status"),
            "payment_id": meta.get("payment_id"),
            "usdt_credited": meta.get("usdt_credited"),
            "created_at": r.get("created_at"),
            "updated_at": r.get("updated_at"),
        })
    return {"status": "ok", "transactions": normalized}


# ── Razorpay ─────────────────────────────────────────────────────────────────

@router.post("/razorpay/create-order")
async def create_order(
    req: CreateRazorpayOrderRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    try:
        order_res = await pg.create_razorpay_order(
            db=server.db,
            user_id=user["id"],
            amount_inr=req.amount_inr,
            receipt_prefix=req.receipt_prefix or "dep",
            purpose="wallet_deposit",
            notes=req.notes,
        )
        return {"status": "ok", **order_res}
    except Exception as e:
        _handle_gateway_error(e)


@router.post("/razorpay/verify-payment")
async def verify_payment(
    req: VerifyRazorpayPaymentRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    try:
        result = await pg.process_successful_payment(
            db=server.db,
            user_id=user["id"],
            order_id=req.razorpay_order_id,
            payment_id=req.razorpay_payment_id,
            signature=req.razorpay_signature,
            amount_inr=req.amount_inr,
        )
        return {"status": "ok", **result}
    except Exception as e:
        _handle_gateway_error(e)


@router.post("/webhook/razorpay")
async def razorpay_webhook(request: Request):
    raw_body = await request.body()
    sig = request.headers.get("X-Razorpay-Signature", "")
    if not pg.verify_razorpay_webhook_signature(raw_body, sig):
        raise HTTPException(status_code=400, detail="Invalid Razorpay webhook signature")

    try:
        body = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Malformed webhook JSON")

    event = body.get("event")
    payload = body.get("payload", {})
    payment_entity = payload.get("payment", {}).get("entity", {})

    if event in ("payment.captured", "order.paid"):
        order_id = payment_entity.get("order_id")
        payment_id = payment_entity.get("id")
        amount_inr = float(payment_entity.get("amount", 0)) / 100.0
        notes = payment_entity.get("notes") or {}
        if order_id and payment_id:
            await pg.settle_verified_payment(
                server.db,
                session_id=order_id,
                gateway="RAZORPAY",
                payment_id=payment_id,
                verified_amount=amount_inr if amount_inr > 0 else None,
                verified_currency="INR",
                webhook_event=event,
                fallback_user_id=notes.get("user_id"),
                fallback_purpose=notes.get("purpose", "wallet_deposit"),
                fallback_plan_id=notes.get("plan_id"),
            )

    return {"status": "ok", "event": event}


# ── Cashfree ─────────────────────────────────────────────────────────────────

@router.post("/cashfree/create-order")
async def create_cashfree_order(
    req: CreateCashfreeOrderRequest,
    request: Request,
    user: Dict[str, Any] = Depends(current_user),
):
    origin = str(request.headers.get("origin") or request.base_url).rstrip("/")
    return_url = req.return_url or f"{origin}/wallet?cf_order_id={{order_id}}"
    try:
        res = await pg.create_cashfree_order(
            server.db,
            user_id=user["id"],
            customer_email=user.get("email", ""),
            customer_name=user.get("name", "Trader"),
            customer_phone=req.customer_phone or "9999999999",
            amount_inr=req.amount_inr,
            return_url=return_url,
            purpose="wallet_deposit",
        )
        return {"status": "ok", **res}
    except Exception as e:
        _handle_gateway_error(e)


@router.post("/cashfree/verify")
async def verify_cashfree_payment(
    req: VerifyCashfreeOrderRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    try:
        res = await pg.verify_and_settle_cashfree_order(
            server.db,
            order_id=req.order_id,
            fallback_user_id=user["id"],
        )
        return {"status": "ok", **res}
    except Exception as e:
        _handle_gateway_error(e)


@router.post("/webhook/cashfree")
async def cashfree_webhook(request: Request):
    raw_body = await request.body()
    ts = request.headers.get("x-webhook-timestamp", "")
    sig = request.headers.get("x-webhook-signature", "")
    if not pg.verify_cashfree_webhook_signature(raw_body, ts, sig):
        raise HTTPException(status_code=400, detail="Invalid Cashfree webhook signature")

    try:
        body = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Malformed webhook JSON")

    event_type = body.get("type", "")
    data = body.get("data") or {}
    order = data.get("order") or {}
    payment = data.get("payment") or {}
    order_id = order.get("order_id")
    if order_id and (
        event_type == "PAYMENT_SUCCESS_WEBHOOK"
        or (payment.get("payment_status") or "").upper() == "SUCCESS"
    ):
        tags = order.get("order_tags") or {}
        await pg.settle_verified_payment(
            server.db,
            session_id=order_id,
            gateway="CASHFREE",
            payment_id=str(payment.get("cf_payment_id") or order_id),
            verified_amount=float(order.get("order_amount") or payment.get("payment_amount") or 0) or None,
            verified_currency=order.get("order_currency", "INR"),
            webhook_event=event_type,
            fallback_user_id=tags.get("user_id"),
            fallback_purpose=tags.get("purpose", "wallet_deposit"),
            fallback_plan_id=tags.get("plan_id"),
        )
    return {"status": "ok", "event": event_type}


# ── Stripe (USD Wallet Deposit) ──────────────────────────────────────────────

@router.post("/stripe/create-checkout")
async def create_stripe_deposit(
    req: CreateStripeDepositRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    origin = req.origin_url.rstrip("/")
    success_url = f"{origin}/wallet?stripe_session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = f"{origin}/wallet?stripe_cancelled=1"
    try:
        res = await pg.create_stripe_checkout_session(
            server.db,
            user_id=user["id"],
            user_email=user.get("email", ""),
            amount_usd=req.amount_usd,
            product_name=f"SignalForge Wallet Deposit (${req.amount_usd:.2f} USDT)",
            success_url=success_url,
            cancel_url=cancel_url,
            purpose="wallet_deposit",
        )
        return {"status": "ok", **res}
    except Exception as e:
        _handle_gateway_error(e)


@router.get("/stripe/verify-session/{session_id}")
async def verify_stripe_deposit(
    session_id: str,
    user: Dict[str, Any] = Depends(current_user),
):
    try:
        res = await pg.verify_and_settle_stripe_session(
            server.db,
            session_id=session_id,
            fallback_user_id=user["id"],
        )
        return {"status": "ok", **res}
    except Exception as e:
        _handle_gateway_error(e)


# ── Payout / Withdrawal ──────────────────────────────────────────────────────

@router.post("/payout/request")
async def request_payout(
    req: PayoutRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    try:
        result = await pg.request_payout_withdrawal(
            db=server.db,
            user_id=user["id"],
            amount_inr=req.amount_inr,
            payout_mode=req.payout_mode,
            payout_address=req.payout_address,
            account_holder_name=req.account_holder_name or "",
        )
        return {"status": "ok", **result}
    except Exception as e:
        _handle_gateway_error(e)
