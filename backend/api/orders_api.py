"""Orders API - /api/orders/*

Order lifecycle management endpoints enforcing authenticated ownership.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
import server
from services import order_service
from services.auth import current_user

router = APIRouter(prefix="/orders", tags=["orders"])


@router.get("")
async def get_orders(
    user_id: Optional[str] = None,
    limit: int = Query(50, ge=1, le=500),
    status: Optional[str] = None,
    symbol: Optional[str] = None,
    user: Dict[str, Any] = Depends(current_user),
):
    """Get order history strictly for the authenticated user."""
    db = server.db
    uid = user["id"]
    try:
        query: Dict[str, Any] = {"user_id": uid}
        if status and status.upper() != "ALL":
            query["status"] = status.upper()
        if symbol and symbol.strip():
            query["symbol"] = symbol.strip().upper()
        orders = await db.orders.find(
            query, {"_id": 0}
        ).sort("created_at", -1).limit(limit).to_list(limit)
        return {"status": "ok", "orders": orders, "count": len(orders)}
    except Exception:
        return {"status": "ok", "orders": [], "count": 0}


@router.get("/{order_id}/events")
async def get_order_events(
    order_id: str,
    user: Dict[str, Any] = Depends(current_user),
):
    """Get the full lifecycle event trail for an order owned by the authenticated user."""
    db = server.db
    try:
        order = await db.orders.find_one({"id": order_id, "user_id": user["id"]}, {"_id": 0})
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")
        events = await order_service.get_order_events(db, order_id)
        return {
            "status": "ok",
            "order": order,
            "lifecycle": events,
            "event_count": len(events),
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{order_id}/cancel")
async def cancel_order_endpoint(
    order_id: str,
    user: Dict[str, Any] = Depends(current_user),
):
    db = server.db
    order = await db.orders.find_one({"id": order_id, "user_id": user["id"]}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if str(order.get("status") or "").upper() in ("FILLED", "CANCELLED", "REJECTED", "EXPIRED"):
        raise HTTPException(status_code=400, detail=f"Cannot cancel finalized order ({order.get('status')})")
    updated = await order_service.cancel_order(db, order, reason="Cancelled via Orders API")
    return {"status": "ok", "order": updated}


@router.get("/open")
async def get_open_orders(
    user_id: Optional[str] = None,
    user: Dict[str, Any] = Depends(current_user),
):
    """Get all open orders strictly for the authenticated user."""
    db = server.db
    uid = user["id"]
    try:
        orders = await db.orders.find(
            {"user_id": uid, "status": "OPEN"}, {"_id": 0}
        ).to_list(100)
        return {"status": "ok", "orders": orders}
    except Exception:
        return {"status": "ok", "orders": []}
