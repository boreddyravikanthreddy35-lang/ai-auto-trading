"""Trading & Watchlist Dashboard API — /api/trading-dashboard/*

All endpoints enforce authenticated ownership (`Depends(current_user)`), strict
PAPER/TESTNET/LIVE separation, zero credential exposure, and explicit
confirmation for sensitive LIVE actions.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from services import trading_watchlist_service as svc
from services.auth import current_user

router = APIRouter(prefix="/trading-dashboard", tags=["trading-dashboard"])


def _db():
    from server import db as _database
    return _database


class RiskUpdateRequest(BaseModel):
    mode: str = Field("PAPER", description="PAPER | TESTNET | LIVE")
    stop_loss: Optional[float] = Field(None, gt=0)
    take_profit: Optional[float] = Field(None, gt=0)


class ClosePositionRequest(BaseModel):
    mode: str = Field("PAPER", description="PAPER | TESTNET | LIVE")
    record_source: Optional[str] = None
    user_confirmed: bool = False
    idempotency_key: Optional[str] = None


class CancelOrdersRequest(BaseModel):
    mode: str = Field("PAPER", description="PAPER | TESTNET | LIVE")
    user_confirmed: bool = False


class PauseAIRequest(BaseModel):
    mode: str = Field("PAPER", description="PAPER | TESTNET | LIVE")
    user_confirmed: bool = False


class ReconcileRequest(BaseModel):
    mode: str = Field("PAPER", description="PAPER | TESTNET | LIVE")


@router.get("/overview")
async def trading_overview(
    mode: str = Query("PAPER"),
    exchange: Optional[str] = Query(None),
    account: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    currency: str = Query("USD"),
    user: Dict[str, Any] = Depends(current_user),
):
    return await svc.get_overview(
        _db(),
        user["id"],
        mode=mode,
        exchange=exchange,
        account=account,
        date_from=date_from,
        date_to=date_to,
        currency=currency,
    )


@router.get("/active-trades")
async def active_trades(
    mode: str = Query("PAPER"),
    origin: str = Query("ALL"),
    exchange: Optional[str] = Query(None),
    account: Optional[str] = Query(None),
    currency: str = Query("USD"),
    search: Optional[str] = Query(None),
    user: Dict[str, Any] = Depends(current_user),
):
    return await svc.get_active_trades(
        _db(),
        user["id"],
        mode=mode,
        origin=origin,
        exchange=exchange,
        account=account,
        currency=currency,
        search=search,
    )


@router.patch("/active-trades/{position_id}/risk")
async def edit_position_risk(
    position_id: str,
    req: RiskUpdateRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    try:
        return await svc.update_position_risk(
            _db(),
            user["id"],
            position_id,
            mode=req.mode,
            stop_loss=req.stop_loss,
            take_profit=req.take_profit,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/active-trades/{position_id}/close")
async def close_position(
    position_id: str,
    req: ClosePositionRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    try:
        return await svc.close_active_position(
            _db(),
            user["id"],
            position_id,
            mode=req.mode,
            record_source=req.record_source,
            user_confirmed=req.user_confirmed,
            idempotency_key=req.idempotency_key,
        )
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.get("/transactions")
async def list_transactions(
    mode: str = Query("PAPER"),
    currency: str = Query("USD"),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    symbol: Optional[str] = Query(None),
    exchange: Optional[str] = Query(None),
    account: Optional[str] = Query(None),
    origin: str = Query("ALL"),
    outcome: str = Query("ALL"),
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("created_at"),
    sort_dir: str = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=5, le=100),
    user: Dict[str, Any] = Depends(current_user),
):
    return await svc.get_transactions(
        _db(),
        user["id"],
        mode=mode,
        currency=currency,
        date_from=date_from,
        date_to=date_to,
        symbol=symbol,
        exchange=exchange,
        account=account,
        origin=origin,
        outcome=outcome,
        status=status,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@router.get("/transactions/export")
async def export_transactions(
    format: str = Query("csv"),
    mode: str = Query("PAPER"),
    currency: str = Query("USD"),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    symbol: Optional[str] = Query(None),
    exchange: Optional[str] = Query(None),
    account: Optional[str] = Query(None),
    origin: str = Query("ALL"),
    outcome: str = Query("ALL"),
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    user: Dict[str, Any] = Depends(current_user),
):
    fmt = str(format or "csv").strip().lower()
    if fmt not in {"csv", "pdf"}:
        raise HTTPException(status_code=400, detail="format must be 'csv' or 'pdf'")

    mode_u = svc._norm_mode(mode)
    cur_u = svc._norm_currency(currency)
    rows = await svc._collect_transactions(
        _db(),
        user["id"],
        mode_u,
        cur_u,
        date_from=date_from,
        date_to=date_to,
        symbol=symbol,
        exchange=exchange,
        account=account,
        origin=svc._norm_origin(origin),
        outcome=outcome,
        status=status,
        search=search,
    )

    if fmt == "csv":
        body = svc.render_transactions_csv(rows, mode_u, cur_u)
        return Response(
            content=body,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="signalforge-transactions-{mode_u.lower()}.csv"'
            },
        )
    pdf_bytes = svc.render_transactions_pdf(rows, mode_u, cur_u, user_email=user.get("email", ""))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="signalforge-transactions-{mode_u.lower()}.pdf"'
        },
    )


@router.get("/orders")
async def list_orders(
    mode: str = Query("PAPER"),
    currency: str = Query("USD"),
    status: str = Query("ALL"),
    origin: str = Query("ALL"),
    exchange: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    user: Dict[str, Any] = Depends(current_user),
):
    return await svc.get_orders(
        _db(),
        user["id"],
        mode=mode,
        currency=currency,
        status=status,
        origin=origin,
        exchange=exchange,
        date_from=date_from,
        date_to=date_to,
        search=search,
    )


@router.post("/orders/cancel-open")
async def cancel_open_orders(
    req: CancelOrdersRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    try:
        return await svc.cancel_all_open_orders(
            _db(), user["id"], mode=req.mode, user_confirmed=req.user_confirmed
        )
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.post("/orders/{order_id}/cancel")
async def cancel_single_order(
    order_id: str,
    req: CancelOrdersRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    try:
        return await svc.cancel_order_single(
            _db(), user["id"], order_id, mode=req.mode, user_confirmed=req.user_confirmed
        )
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.post("/ai/pause")
async def pause_ai(
    req: PauseAIRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    try:
        return await svc.pause_ai_trading(
            _db(), user["id"], mode=req.mode, user_confirmed=req.user_confirmed
        )
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/reconcile")
async def reconcile(
    req: ReconcileRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    return await svc.reconcile_user_trading(_db(), user["id"], mode=req.mode)


@router.get("/analytics")
async def performance_analytics(
    mode: str = Query("PAPER"),
    currency: str = Query("USD"),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    exchange: Optional[str] = Query(None),
    account: Optional[str] = Query(None),
    user: Dict[str, Any] = Depends(current_user),
):
    return await svc.get_analytics(
        _db(),
        user["id"],
        mode=mode,
        currency=currency,
        date_from=date_from,
        date_to=date_to,
        exchange=exchange,
        account=account,
    )


@router.get("/safety-alerts")
async def safety_alerts(
    mode: str = Query("PAPER"),
    limit: int = Query(20, ge=5, le=100),
    user: Dict[str, Any] = Depends(current_user),
):
    return await svc.get_safety_alerts(_db(), user["id"], mode=mode, limit=limit)
