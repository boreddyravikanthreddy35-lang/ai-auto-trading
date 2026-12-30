"""Institutional Real-Time Notifications REST + Authenticated WebSocket API."""
import asyncio
import csv
import io
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

from services.auth import _check_session_and_version, current_user, decode_token
from services.notifications import notification_hub, serialize_notification

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _db():
    from server import db as _database
    return _database


def _safe_csv(val: Any) -> str:
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        try:
            float(s)
            return s
        except Exception:
            return "'" + s
    return s


@router.get("")
async def list_notifications(
    user: Dict[str, Any] = Depends(current_user),
    limit: int = Query(100, ge=1, le=300),
    only_unread: bool = False,
    category: Optional[str] = Query(None, description="ALL | BUY | SELL | HOLD | WAIT | SKIPPED | EXECUTED | FAILED | PROFIT | LOSS | SYSTEM"),
    search: Optional[str] = Query(None, max_length=80),
    sort: str = Query("newest", description="newest | oldest"),
):
    sort_dir = 1 if str(sort).lower() == "oldest" else -1
    raw_limit = min(300, max(limit, 150))
    all_raw = await _db().notifications.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", sort_dir).limit(raw_limit).to_list(raw_limit)
    unread_count = await _db().notifications.count_documents({"user_id": user["id"], "read": False})

    all_docs = [serialize_notification(d) for d in all_raw]
    category_counts: Dict[str, int] = {"ALL": len(all_docs)}
    for d in all_docs:
        c = str(d.get("category") or "SYSTEM").upper()
        category_counts[c] = category_counts.get(c, 0) + 1

    docs = [d for d in all_docs if not (only_unread and (d.get("is_read") or d.get("read")))]
    cat_up = str(category or "").strip().upper()
    if cat_up and cat_up != "ALL":
        docs = [d for d in docs if str(d.get("category") or "").upper() == cat_up]
    if search and search.strip():
        sq = search.strip().lower()
        docs = [
            d for d in docs
            if sq in str(d.get("symbol") or "").lower()
            or sq in str(d.get("title") or "").lower()
            or sq in str(d.get("message") or "").lower()
            or sq in str(d.get("event_type") or "").lower()
        ]
    return {
        "notifications": docs[:limit],
        "unread_count": int(unread_count),
        "total_count": len(docs),
        "all_count": len(all_docs),
        "category_counts": category_counts,
    }


@router.get("/export")
async def export_notifications_csv(
    category: Optional[str] = Query(None),
    only_unread: bool = False,
    search: Optional[str] = Query(None, max_length=80),
    user: Dict[str, Any] = Depends(current_user),
):
    raw = await _db().notifications.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).limit(300).to_list(300)
    docs = [serialize_notification(d) for d in raw]
    cat_up = str(category or "").strip().upper()
    if only_unread:
        docs = [d for d in docs if not (d.get("is_read") or d.get("read"))]
    if cat_up and cat_up != "ALL":
        docs = [d for d in docs if str(d.get("category") or "").upper() == cat_up]
    if search and search.strip():
        sq = search.strip().lower()
        docs = [
            d for d in docs
            if sq in str(d.get("symbol") or "").lower()
            or sq in str(d.get("title") or "").lower()
            or sq in str(d.get("message") or "").lower()
        ]

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Timestamp (UTC)", "Category", "Event Type", "Symbol", "Title", "Message", "Confidence %", "Setup Quality", "Risk Assessment", "Status", "Order ID", "Read"])
    for n in docs:
        w.writerow([
            _safe_csv(n.get("created_at")),
            _safe_csv(n.get("category")),
            _safe_csv(n.get("event_type")),
            _safe_csv(n.get("symbol")),
            _safe_csv(n.get("title")),
            _safe_csv(n.get("message") or n.get("body")),
            _safe_csv(n.get("confidence")),
            _safe_csv(n.get("setup_quality")),
            _safe_csv(n.get("risk_assessment")),
            _safe_csv(n.get("status")),
            _safe_csv(n.get("order_id")),
            _safe_csv("Yes" if (n.get("is_read") or n.get("read")) else "No"),
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="signalforge-notifications.csv"'},
    )


@router.post("/mark-read")
async def mark_all_read(
    category: Optional[str] = Query(None),
    user: Dict[str, Any] = Depends(current_user),
):
    now = datetime.now(tz=timezone.utc).isoformat()
    cat_up = str(category or "").strip().upper()
    updated_count = 0
    if cat_up and cat_up != "ALL":
        rows = await _db().notifications.find({"user_id": user["id"], "read": False}, {"_id": 0}).limit(300).to_list(300)
        for rdoc in rows:
            ser = serialize_notification(rdoc)
            if str(ser.get("category") or "").upper() == cat_up:
                await _db().notifications.update_one(
                    {"id": rdoc["id"], "user_id": user["id"]},
                    {"$set": {"read": True, "read_at": now}},
                )
                updated_count += 1
    else:
        r = await _db().notifications.update_many(
            {"user_id": user["id"], "read": False},
            {"$set": {"read": True, "read_at": now}},
        )
        updated_count = int(getattr(r, "modified_count", 0))
    unread = await _db().notifications.count_documents({"user_id": user["id"], "read": False})
    await notification_hub.send_user_event(
        user["id"],
        {"type": "unread_update", "unread_count": int(unread)},
    )
    return {"updated": updated_count, "unread_count": int(unread)}


@router.delete("/clear")
async def clear_notifications(
    only_read: bool = False,
    category: Optional[str] = Query(None),
    user: Dict[str, Any] = Depends(current_user),
):
    """Delete ONLY notification history for the current user (never deletes trading records)."""
    cat_up = str(category or "").strip().upper()
    deleted_count = 0
    if only_read or (cat_up and cat_up != "ALL"):
        rows = await _db().notifications.find({"user_id": user["id"]}, {"_id": 0}).limit(300).to_list(300)
        for rdoc in rows:
            if only_read and not (rdoc.get("read") or rdoc.get("is_read")):
                continue
            if cat_up and cat_up != "ALL":
                ser = serialize_notification(rdoc)
                if str(ser.get("category") or "").upper() != cat_up:
                    continue
            await _db().notifications.delete_one({"id": rdoc["id"], "user_id": user["id"]})
            deleted_count += 1
        unread = await _db().notifications.count_documents({"user_id": user["id"], "read": False})
        await notification_hub.send_user_event(
            user["id"],
            {"type": "unread_update", "unread_count": int(unread)},
        )
        return {"status": "ok", "deleted": deleted_count, "unread_count": int(unread)}

    r = await _db().notifications.delete_many({"user_id": user["id"]})
    await notification_hub.send_user_event(
        user["id"],
        {"type": "cleared", "unread_count": 0},
    )
    return {"status": "ok", "deleted": int(getattr(r, "deleted_count", 0)), "unread_count": 0}


@router.post("/{notification_id}/read")
async def mark_read(notification_id: str, user: Dict[str, Any] = Depends(current_user)):
    now = datetime.now(tz=timezone.utc).isoformat()
    await _db().notifications.update_one(
        {"id": notification_id, "user_id": user["id"]},
        {"$set": {"read": True, "read_at": now}},
    )
    unread = await _db().notifications.count_documents({"user_id": user["id"], "read": False})
    await notification_hub.send_user_event(
        user["id"],
        {"type": "unread_update", "unread_count": int(unread), "read_id": notification_id},
    )
    return {"status": "ok", "unread_count": int(unread)}


@router.delete("/{notification_id}")
async def delete_notification(notification_id: str, user: Dict[str, Any] = Depends(current_user)):
    r = await _db().notifications.delete_one({"id": notification_id, "user_id": user["id"]})
    if getattr(r, "deleted_count", 0) == 0:
        raise HTTPException(status_code=404, detail="Notification not found")
    unread = await _db().notifications.count_documents({"user_id": user["id"], "read": False})
    await notification_hub.send_user_event(
        user["id"],
        {"type": "unread_update", "unread_count": int(unread)},
    )
    return {"status": "ok", "unread_count": int(unread)}


@router.websocket("/ws")
async def notifications_ws(websocket: WebSocket, token: Optional[str] = Query(None)):
    """Authenticated persistent WebSocket delivering instant per-user notifications."""
    if not token:
        await websocket.close(code=4401, reason="Missing auth token")
        return
    try:
        payload = decode_token(token)
        await _check_session_and_version(payload)
        user_id = payload.get("sub")
        if not user_id:
            await websocket.close(code=4401, reason="Invalid token subject")
            return
    except Exception:
        await websocket.close(code=4401, reason="Unauthorized")
        return

    await websocket.accept()
    await notification_hub.connect(user_id, websocket)
    try:
        try:
            unread = await _db().notifications.count_documents({"user_id": user_id, "read": False})
        except Exception:
            unread = 0
        await websocket.send_json({"type": "connected", "unread_count": int(unread)})
        while True:
            try:
                msg = await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
                if msg == "ping":
                    await websocket.send_json({"type": "pong"})
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping"})
    except (WebSocketDisconnect, RuntimeError, Exception):
        pass
    finally:
        notification_hub.disconnect(user_id, websocket)
