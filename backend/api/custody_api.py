"""Custody & On-Chain Deposit API — /api/custody/* (Authenticated & Custody-Safe)."""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import server
from services import custody_service
from services.admin_auth import require_admin
from services.auth import current_user

router = APIRouter(prefix="/custody", tags=["custody"])


class SimulateBlockchainDepositRequest(BaseModel):
    user_id: Optional[str] = None
    asset: str = "USDT"
    network: str = "TRC20"
    amount: float
    tx_hash: Optional[str] = None
    from_address: Optional[str] = None


@router.get("/status")
async def get_custody_status(user: Dict[str, Any] = Depends(current_user)):
    """Return honest custody provider & confirmation-requirement configuration."""
    return {"status": "ok", **custody_service.get_custody_provider_status()}


@router.get("/deposit-address")
async def get_deposit_address(
    asset: str = "BTC",
    network: str = "BTC",
    user: Dict[str, Any] = Depends(current_user),
):
    """Retrieve a real custody-backed deposit address (503 until custody provider is configured)."""
    ok, res = await custody_service.get_deposit_address_checked(server.db, user["id"], asset, network)
    if not ok:
        raise HTTPException(status_code=int(res.get("status_code", 503)), detail=res.get("error"))
    return {"status": "ok", "address_info": res}


@router.post("/deposit/simulate-blockchain")
async def simulate_blockchain_deposit(_req: SimulateBlockchainDepositRequest):
    """Simulated blockchain deposits are disabled in real payment mode."""
    raise HTTPException(
        status_code=410,
        detail="Simulated blockchain deposits are disabled. Fund your wallet via an approved payment or custody provider.",
    )


@router.get("/overview")
async def get_custody_overview(_admin: Dict[str, Any] = Depends(require_admin)):
    """Owner-only real ledger liability overview (no fabricated vault balances)."""
    overview = await custody_service.get_custody_overview(server.db)
    return {"status": "ok", **overview}
