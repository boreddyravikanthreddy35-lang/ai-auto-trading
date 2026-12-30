"""Manual Spot Trading API — /api/spot/*."""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

import server
from services import spot_service
from services.auth import current_user
from services.entitlements import enforce_testnet

router = APIRouter(prefix="/spot", tags=["spot"])


class ManualSpotOrderRequest(BaseModel):
    symbol: str = Field("BTCUSDT", description="e.g. BTCUSDT or BTCINR")
    side: str = Field(..., description="BUY | SELL")
    order_type: str = Field("MARKET", description="MARKET | LIMIT | STOP_LIMIT")
    mode: str = Field("PAPER", description="PAPER | TESTNET | LIVE")
    quantity: Optional[float] = Field(None, gt=0)
    quote_amount: Optional[float] = Field(None, gt=0)
    limit_price: Optional[float] = Field(None, gt=0)
    stop_price: Optional[float] = Field(None, gt=0)
    user_confirmed: bool = Field(False, description="Explicit user confirmation required for LIVE Spot trades")


class SyncOrdersRequest(BaseModel):
    mode: str = Field("PAPER", description="PAPER | TESTNET | LIVE")


@router.get("/dashboard")
async def get_spot_dashboard(
    symbol: str = Query("BTCUSDT"),
    mode: str = Query("PAPER"),
    user: Dict[str, Any] = Depends(current_user),
):
    """Get Manual Spot desk balances, holdings, open orders, history, and readiness."""
    try:
        return await spot_service.get_spot_dashboard(server.db, user["id"], symbol=symbol, mode=mode)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/order")
async def place_spot_order(
    req: ManualSpotOrderRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    """Execute or place a manual Spot MARKET / LIMIT / STOP_LIMIT order."""
    mode_u = str(req.mode or "PAPER").upper()
    if mode_u == "TESTNET":
        await enforce_testnet(server.db, user["id"])
    try:
        res = await spot_service.place_manual_spot_order(
            server.db,
            user["id"],
            symbol=req.symbol,
            side=req.side,
            order_type=req.order_type,
            mode=mode_u,
            quantity=req.quantity,
            quote_amount=req.quote_amount,
            limit_price=req.limit_price,
            stop_price=req.stop_price,
            user_confirmed=req.user_confirmed,
        )
        return {"status": "ok", **res}
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/orders/{order_id}/cancel")
async def cancel_spot_order(
    order_id: str,
    user: Dict[str, Any] = Depends(current_user),
):
    """Cancel an open manual Spot order."""
    try:
        order = await spot_service.cancel_manual_spot_order(server.db, user["id"], order_id)
        return {"status": "ok", "order": order}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/orders/sync")
async def sync_spot_orders(
    req: SyncOrdersRequest = SyncOrdersRequest(),
    user: Dict[str, Any] = Depends(current_user),
):
    """Sync OPEN orders against live price feed (PAPER) or exchange API (TESTNET/LIVE)."""
    try:
        res = await spot_service.sync_open_orders(server.db, user["id"], mode=req.mode)
        return {"status": "ok", **res}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
