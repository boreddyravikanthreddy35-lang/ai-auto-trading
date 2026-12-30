"""Institutional-grade in-app Notification Service + Authenticated WebSocket Hub.

Preserves backward compatibility with legacy `make_notification(user_id, kind, title, body, payload)`
while providing structured fields (`event_type`, `category`, `symbol`, `message`, `confidence`,
`setup_quality`, `order_id`, `risk_assessment`, `status`, `is_read`, `created_at`), 60-second
deduplication, and instant per-user WebSocket push delivery.
"""
import asyncio
import logging
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger(__name__)

# Valid filter categories exposed to the Notification Center
CATEGORIES = {"BUY", "SELL", "HOLD", "WAIT", "SKIPPED", "EXECUTED", "FAILED", "PROFIT", "LOSS", "SYSTEM"}

# Short in-memory dedup window to prevent identical duplicate bursts
_DEDUP_CACHE: Dict[str, float] = {}
_DEDUP_TTL_SECONDS = 60.0

_SYMBOL_RE = re.compile(r"\b([A-Z0-9]{2,12}(?:USDT|INR|BTC|ETH))\b")
_CONF_RE = re.compile(r"confidence\s+([0-9]*\.?[0-9]+)", re.I)
_SCORE_RE = re.compile(r"score[:\s]+([0-9]{1,3})\s*/\s*100", re.I)


def _prune_dedup() -> None:
    now = time.time()
    if len(_DEDUP_CACHE) > 2000:
        expired = [k for k, exp in _DEDUP_CACHE.items() if exp <= now]
        for k in expired:
            _DEDUP_CACHE.pop(k, None)


def _norm_pct(val: Optional[float]) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
    except Exception:
        return None
    if f <= 1.0 and f >= 0.0:
        return round(f * 100.0, 2)
    return round(f, 2)


def _infer_legacy_fields(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Derive structured institutional fields cleanly for older persisted notification rows."""
    title = str(doc.get("title") or "")
    body = str(doc.get("message") or doc.get("body") or "")
    kind = str(doc.get("kind") or "system").lower()
    payload = doc.get("payload") if isinstance(doc.get("payload"), dict) else {}

    symbol = doc.get("symbol") or payload.get("symbol")
    if not symbol:
        m = _SYMBOL_RE.search(f"{title} {body}")
        if m:
            symbol = m.group(1)

    confidence = doc.get("confidence")
    if confidence is None and payload.get("confidence") is not None:
        confidence = _norm_pct(payload.get("confidence"))
    if confidence is None:
        m = _CONF_RE.search(f"{title} {body}")
        if m:
            confidence = _norm_pct(float(m.group(1)))

    setup_quality = doc.get("setup_quality")
    if setup_quality is None and payload.get("setup_quality") is not None:
        setup_quality = int(round(float(payload["setup_quality"])))
    if setup_quality is None:
        m = _SCORE_RE.search(body)
        if m:
            setup_quality = int(m.group(1))

    event_type = doc.get("event_type") or payload.get("event_type")
    category = doc.get("category") or payload.get("category")
    status = doc.get("status") or payload.get("status")
    combined = f"{title} {body}".upper()

    if not event_type or not category:
        if kind == "bot_skip" or "SKIPPED" in combined:
            category = "SKIPPED"
            if "BUY" in title.upper():
                event_type = "SKIPPED_BUY"
            elif "SELL" in title.upper():
                event_type = "SKIPPED_SELL"
            elif "HOLD" in title.upper():
                event_type = "SKIPPED_HOLD"
            else:
                event_type = "SKIPPED_TRADE"
            status = status or "SKIPPED"
        elif kind == "bot_trade":
            category = "EXECUTED"
            event_type = "ORDER_FILLED"
            status = status or "SUCCESS"
        elif kind == "alert":
            category = "SYSTEM"
            event_type = "PRICE_ALERT"
            status = status or "ALERT"
        elif "PROFIT" in combined or "TAKE-PROFIT" in combined or "TAKE PROFIT" in combined:
            category = "PROFIT"
            event_type = "TAKE_PROFIT" if "TAKE" in combined else "PROFIT_ALERT"
            status = status or "SUCCESS"
        elif "LOSS" in combined or "STOP-LOSS" in combined or "STOP LOSS" in combined:
            category = "LOSS"
            event_type = "STOP_LOSS" if "STOP" in combined else "LOSS_ALERT"
            status = status or "ALERT"
        elif "FAILED" in combined or "ERROR" in combined or "REJECTED" in combined:
            category = "FAILED"
            event_type = "ORDER_FAILED" if "ORDER" in combined else "SYSTEM_ERROR"
            status = status or "FAILED"
        else:
            category = "SYSTEM"
            event_type = "SYSTEM_INFO"
            status = status or "INFO"

    is_read = bool(doc.get("is_read", doc.get("read", False)))
    return {
        "id": doc.get("id"),
        "user_id": doc.get("user_id"),
        "event_type": event_type,
        "category": category,
        "kind": kind,
        "symbol": symbol,
        "title": title,
        "message": body,
        "body": body,
        "confidence": confidence,
        "setup_quality": setup_quality,
        "order_id": doc.get("order_id") or payload.get("order_id") or payload.get("trade_id"),
        "risk_assessment": doc.get("risk_assessment") or payload.get("risk_assessment"),
        "status": status or "INFO",
        "is_read": is_read,
        "read": is_read,
        "read_at": doc.get("read_at"),
        "payload": payload,
        "created_at": doc.get("created_at"),
    }


def serialize_notification(doc: Dict[str, Any]) -> Dict[str, Any]:
    return _infer_legacy_fields(doc)


def make_notification(
    user_id: str,
    kind: str,
    title: str,
    body: str,
    payload: Optional[Dict[str, Any]] = None,
    *,
    event_type: Optional[str] = None,
    category: Optional[str] = None,
    symbol: Optional[str] = None,
    confidence: Optional[float] = None,
    setup_quality: Optional[int] = None,
    order_id: Optional[str] = None,
    risk_assessment: Optional[str] = None,
    status: Optional[str] = None,
) -> Dict[str, Any]:
    base = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "kind": kind,
        "event_type": event_type,
        "category": category,
        "symbol": str(symbol).upper() if symbol else None,
        "title": title,
        "message": body,
        "body": body,
        "confidence": _norm_pct(confidence),
        "setup_quality": int(round(setup_quality)) if setup_quality is not None else None,
        "order_id": str(order_id) if order_id else None,
        "risk_assessment": risk_assessment,
        "status": status,
        "payload": payload or {},
        "is_read": False,
        "read": False,
        "created_at": datetime.now(tz=timezone.utc).isoformat(),
    }
    return _infer_legacy_fields(base)


class NotificationHub:
    """In-memory per-user WebSocket connection registry for instant notification push."""

    def __init__(self) -> None:
        self._conns: Dict[str, Set[Any]] = {}

    async def connect(self, user_id: str, ws: Any) -> None:
        self._conns.setdefault(user_id, set()).add(ws)

    def disconnect(self, user_id: str, ws: Any) -> None:
        bucket = self._conns.get(user_id)
        if not bucket:
            return
        bucket.discard(ws)
        if not bucket:
            self._conns.pop(user_id, None)

    async def send_user_event(self, user_id: str, payload: Dict[str, Any]) -> int:
        conns = list(self._conns.get(user_id) or ())
        if not conns:
            return 0
        dead: List[Any] = []
        sent = 0
        for ws in conns:
            try:
                await ws.send_json(payload)
                sent += 1
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(user_id, ws)
        return sent


notification_hub = NotificationHub()


async def emit_notification(
    db,
    *,
    user_id: str,
    kind: str,
    title: str,
    body: str,
    payload: Optional[Dict[str, Any]] = None,
    event_type: Optional[str] = None,
    category: Optional[str] = None,
    symbol: Optional[str] = None,
    confidence: Optional[float] = None,
    setup_quality: Optional[int] = None,
    order_id: Optional[str] = None,
    risk_assessment: Optional[str] = None,
    status: Optional[str] = None,
    dedup_key: Optional[str] = None,
    dedup_ttl: float = _DEDUP_TTL_SECONDS,
) -> Optional[Dict[str, Any]]:
    """Deduplicate, persist to `db.notifications`, and push live over WebSocket."""
    if not user_id:
        return None
    _prune_dedup()
    key = dedup_key or f"{user_id}:{event_type or kind}:{symbol or ''}:{order_id or ''}:{title}"
    now = time.time()
    if dedup_ttl > 0 and _DEDUP_CACHE.get(key, 0.0) > now:
        return None
    _DEDUP_CACHE[key] = now + dedup_ttl

    doc = make_notification(
        user_id=user_id,
        kind=kind,
        title=title,
        body=body,
        payload=payload,
        event_type=event_type,
        category=category,
        symbol=symbol,
        confidence=confidence,
        setup_quality=setup_quality,
        order_id=order_id,
        risk_assessment=risk_assessment,
        status=status,
    )
    try:
        # Persist strictly Supabase-compatible columns while packing structured metadata in `payload`
        rich_payload = dict(doc.get("payload") or {})
        rich_payload.update({
            "event_type": doc.get("event_type"),
            "category": doc.get("category"),
            "symbol": doc.get("symbol"),
            "confidence": doc.get("confidence"),
            "setup_quality": doc.get("setup_quality"),
            "order_id": doc.get("order_id"),
            "risk_assessment": doc.get("risk_assessment"),
            "status": doc.get("status"),
        })
        db_row = {
            "id": doc["id"],
            "user_id": doc["user_id"],
            "kind": doc.get("kind") or "system",
            "title": doc.get("title") or "",
            "body": doc.get("message") or doc.get("body") or "",
            "payload": rich_payload,
            "read": False,
            "read_at": None,
            "created_at": doc["created_at"],
        }
        await db.notifications.insert_one(db_row)
    except Exception as e:
        logger.warning("Failed to persist notification for %s: %s", user_id, e)

    try:
        unread = await db.notifications.count_documents({"user_id": user_id, "read": False})
    except Exception:
        unread = 1

    try:
        await notification_hub.send_user_event(
            user_id,
            {"type": "notification", "notification": doc, "unread_count": int(unread)},
        )
    except Exception as e:
        logger.debug("WS push skipped for %s: %s", user_id, e)
    return doc
