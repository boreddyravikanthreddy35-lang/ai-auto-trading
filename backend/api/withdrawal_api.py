"""Withdrawals API — /api/withdrawals/* (Authenticated & Custody-Safe)."""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

import server
from services import withdrawal_service
from services.auth import current_user

router = APIRouter(prefix="/withdrawals", tags=["withdrawals"])


class WithdrawalRequest(BaseModel):
    asset: str = Field("USDT", max_length=16)
    amount: float = Field(..., gt=0)
    destination_address: str = Field(..., min_length=10, max_length=128)
    network: str = Field("TRC20", max_length=16)
    idempotency_key: Optional[str] = None
    totp_code: Optional[str] = Field(None, max_length=12)


@router.post("/request")
async def create_withdrawal(
    req: WithdrawalRequest,
    user: Dict[str, Any] = Depends(current_user),
    idempotency_key: Optional[str] = Header(None),
):
    """Request a crypto withdrawal (authenticated user only; MFA/allowlist/rate-limit guarded; reserves funds at PENDING_REVIEW)."""
    key = req.idempotency_key or idempotency_key or ""
    success, result = await withdrawal_service.request_withdrawal(
        db=server.db,
        user_id=user["id"],
        asset=req.asset,
        amount=req.amount,
        destination_address=req.destination_address,
        network=req.network,
        idempotency_key=key,
        totp_code=req.totp_code,
    )
    if not success:
        err_msg = result.get("error") if isinstance(result, dict) else str(result)
        code = 429 if "rate limit" in str(err_msg).lower() else 400
        raise HTTPException(status_code=code, detail=err_msg)
    return {"status": "ok", "result": result}


@router.get("/{withdrawal_id}")
async def get_withdrawal(withdrawal_id: str, user: Dict[str, Any] = Depends(current_user)):
    """Get withdrawal lifecycle stages (owner-only)."""
    details = await withdrawal_service.get_withdrawal_details(server.db, withdrawal_id)
    if not details or details.get("user_id") != user["id"]:
        raise HTTPException(status_code=404, detail="Withdrawal not found")
    return {"status": "ok", "withdrawal": details}
