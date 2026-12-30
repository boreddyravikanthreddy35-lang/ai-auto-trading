"""Watchlists + Alerts endpoints."""
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from services import market_data as md
from services.auth import current_user

router = APIRouter(prefix="/watch", tags=["watchlists"])


def _db():
    from server import db as _database
    return _database


class WatchlistCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    symbols: List[str] = Field(default_factory=list)


class WatchlistUpdate(BaseModel):
    name: Optional[str] = None
    symbols: Optional[List[str]] = None


class AlertCreate(BaseModel):
    symbol: str
    condition: str = Field(..., description="above | below | pct_change_up | pct_change_down | volume_above")
    threshold: float
    enabled: bool = True


class AlertUpdate(BaseModel):
    condition: Optional[str] = None
    threshold: Optional[float] = None
    enabled: Optional[bool] = None
    reset_triggered: bool = False


ALLOWED_ALERT_CONDITIONS = {"above", "below", "pct_change_up", "pct_change_down", "volume_above"}


# ── Watchlists ─────────────────────────────────────────────────────────────

def _extract_symbol_base(symbol: str) -> str:
    s = str(symbol or "").strip().upper().replace("/", "").replace("-", "")
    for suffix in ("USDT", "USDC", "INR", "BUSD", "USD"):
        if s.endswith(suffix) and len(s) > len(suffix):
            return s[: -len(suffix)]
    return s


async def _build_sparklines(symbols: List[str]) -> Dict[str, List[float]]:
    """Fetch genuine historical mini-series from CoinGecko markets cache or short klines (never fabricated)."""
    out: Dict[str, List[float]] = {}
    if not symbols:
        return out
    try:
        cg_rows = await md.coingecko_markets(vs_currency="usd", per_page=250)
        cg_by_base: Dict[str, List[float]] = {}
        for row in (cg_rows or []):
            base = str(row.get("symbol") or "").strip().upper()
            pts = (row.get("sparkline_in_7d") or {}).get("price") or []
            if base and isinstance(pts, list) and len(pts) >= 2 and base not in cg_by_base:
                # Downsample to 28 clean points
                step = max(1, len(pts) // 28)
                sampled = [round(float(v), 8) for v in pts[::step] if v is not None]
                if len(sampled) >= 2:
                    cg_by_base[base] = sampled[-28:]
        for sym in symbols:
            base = _extract_symbol_base(sym)
            if base in cg_by_base:
                out[sym] = cg_by_base[base]
    except Exception:
        pass

    # For up to 8 missing symbols (e.g. smaller/INR pairs), pull real 1h close series
    missing = [s for s in symbols if s not in out][:8]
    if missing:
        import asyncio

        async def _fetch_k(sym: str):
            try:
                df, _ = await asyncio.wait_for(md.get_klines(sym, "1h", 24, ttl=60.0), timeout=4.0)
                if df is not None and not df.empty and len(df) >= 2:
                    return sym, [round(float(v), 8) for v in df["close"].tolist()[-24:]]
            except Exception:
                return sym, []
            return sym, []

        results = await asyncio.gather(*[_fetch_k(s) for s in missing], return_exceptions=True)
        for res in results:
            if isinstance(res, tuple) and res[1]:
                out[res[0]] = res[1]
    return out


@router.get("/lists")
async def list_watchlists(
    include_sparklines: bool = True,
    user: Dict[str, Any] = Depends(current_user),
):
    now_iso = datetime.now(tz=timezone.utc).isoformat()
    cursor = _db().watchlists.find({"user_id": user["id"]}, {"_id": 0})
    docs = await cursor.to_list(200)

    # Alert counts per symbol strictly scoped to user
    alerts = await _db().alerts.find({"user_id": user["id"]}, {"_id": 0}).to_list(500)
    active_alert_counts: Dict[str, int] = {}
    triggered_alert_counts: Dict[str, int] = {}
    for a in alerts:
        sym = str(a.get("symbol") or "").upper()
        if not sym:
            continue
        if a.get("triggered"):
            triggered_alert_counts[sym] = triggered_alert_counts.get(sym, 0) + 1
        elif a.get("enabled", True) is not False:
            active_alert_counts[sym] = active_alert_counts.get(sym, 0) + 1

    # Enrich with genuine live market prices, 24h volume, high/low, sparklines & connection status
    all_syms = sorted({str(s).upper() for w in docs for s in (w.get("symbols") or []) if s})
    prices: Dict[str, Dict[str, Any]] = {}
    feed_source = ""
    feed_error: Optional[str] = None
    if all_syms:
        try:
            tickers, feed_source = await md.ticker_24hr(all_syms)
            for t in (tickers or []):
                sym = str(t.get("symbol") or "").upper()
                if not sym:
                    continue
                last_p = float(t.get("lastPrice") or 0.0)
                if last_p <= 0:
                    continue
                prices[sym] = {
                    "price": last_p,
                    "change_pct": float(t.get("priceChangePercent") or 0.0),
                    "volume": float(t.get("quoteVolume") or t.get("volume") or 0.0),
                    "base_volume": float(t.get("volume") or 0.0),
                    "high_24h": float(t.get("highPrice")) if t.get("highPrice") not in (None, "") else None,
                    "low_24h": float(t.get("lowPrice")) if t.get("lowPrice") not in (None, "") else None,
                    "source": t.get("source") or feed_source or "market_feed",
                    "last_updated": now_iso,
                    "stale": False,
                }
        except Exception as e:
            feed_error = str(e)

    sparklines: Dict[str, List[float]] = {}
    if all_syms and include_sparklines:
        sparklines = await _build_sparklines(all_syms)

    for w in docs:
        w["symbols"] = [str(s).upper() for s in (w.get("symbols") or []) if s]
        live_map: Dict[str, Any] = {}
        for s in w["symbols"]:
            entry = prices.get(s)
            if entry:
                live_map[s] = {
                    **entry,
                    "sparkline": sparklines.get(s, []),
                    "alert_count": active_alert_counts.get(s, 0),
                    "triggered_alert_count": triggered_alert_counts.get(s, 0),
                }
            else:
                live_map[s] = {
                    "price": None,
                    "change_pct": None,
                    "volume": None,
                    "high_24h": None,
                    "low_24h": None,
                    "sparkline": sparklines.get(s, []),
                    "alert_count": active_alert_counts.get(s, 0),
                    "triggered_alert_count": triggered_alert_counts.get(s, 0),
                    "source": feed_source or None,
                    "last_updated": now_iso,
                    "stale": True,
                }
        w["live"] = live_map

    if not all_syms:
        market_status = {
            "connected": True,
            "status": "CONNECTED",
            "source": "standby",
            "last_updated": now_iso,
            "error": None,
        }
    elif len(prices) == len(all_syms) and not feed_error:
        market_status = {
            "connected": True,
            "status": "CONNECTED",
            "source": feed_source or "live_feed",
            "last_updated": now_iso,
            "error": None,
        }
    elif prices:
        market_status = {
            "connected": True,
            "status": "DEGRADED",
            "source": feed_source or "live_feed",
            "last_updated": now_iso,
            "error": feed_error or f"Live prices available for {len(prices)}/{len(all_syms)} tracked symbols.",
        }
    else:
        market_status = {
            "connected": False,
            "status": "DISCONNECTED",
            "source": feed_source or "unavailable",
            "last_updated": now_iso,
            "error": feed_error or "Unable to fetch live market tickers right now.",
        }

    return {
        "watchlists": docs,
        "market_status": market_status,
        "alert_counts": active_alert_counts,
        "triggered_alert_counts": triggered_alert_counts,
        "total_alerts": len(alerts),
    }


@router.post("/lists")
async def create_watchlist(req: WatchlistCreate, user: Dict[str, Any] = Depends(current_user)):
    clean_name = req.name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Watchlist name cannot be empty")
    clean_syms = list(dict.fromkeys(str(s).strip().upper() for s in req.symbols if str(s).strip()))
    doc = {
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "name": clean_name,
        "symbols": clean_syms,
        "created_at": datetime.now(tz=timezone.utc).isoformat(),
    }
    await _db().watchlists.insert_one(dict(doc))
    return doc


@router.patch("/lists/{watchlist_id}")
async def update_watchlist(watchlist_id: str, req: WatchlistUpdate, user: Dict[str, Any] = Depends(current_user)):
    update: Dict[str, Any] = {}
    if req.name is not None:
        clean_name = req.name.strip()
        if not clean_name:
            raise HTTPException(status_code=400, detail="Watchlist name cannot be empty")
        update["name"] = clean_name
    if req.symbols is not None:
        update["symbols"] = list(dict.fromkeys(str(s).strip().upper() for s in req.symbols if str(s).strip()))
    if not update:
        raise HTTPException(status_code=400, detail="No fields to update")
    r = await _db().watchlists.update_one(
        {"id": watchlist_id, "user_id": user["id"]},
        {"$set": update},
    )
    if r.matched_count == 0:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    doc = await _db().watchlists.find_one({"id": watchlist_id, "user_id": user["id"]}, {"_id": 0})
    return doc


@router.delete("/lists/{watchlist_id}")
async def delete_watchlist(watchlist_id: str, user: Dict[str, Any] = Depends(current_user)):
    r = await _db().watchlists.delete_one({"id": watchlist_id, "user_id": user["id"]})
    if r.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Watchlist not found")
    return {"status": "ok"}


# ── Alerts ─────────────────────────────────────────────────────────────────

@router.get("/alerts")
async def list_alerts(
    include_live: bool = True,
    user: Dict[str, Any] = Depends(current_user),
):
    now_iso = datetime.now(tz=timezone.utc).isoformat()
    cursor = _db().alerts.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1)
    docs = await cursor.to_list(200)

    live_map: Dict[str, Dict[str, Any]] = {}
    feed_source = ""
    if include_live and docs:
        symbols = sorted({str(a.get("symbol") or "").upper() for a in docs if a.get("symbol")})
        if symbols:
            try:
                tickers, feed_source = await md.ticker_24hr(symbols)
                for t in (tickers or []):
                    sym = str(t.get("symbol") or "").upper()
                    px = float(t.get("lastPrice") or 0.0)
                    if sym and px > 0:
                        live_map[sym] = {
                            "price": px,
                            "change_pct": float(t.get("priceChangePercent") or 0.0),
                            "volume": float(t.get("quoteVolume") or t.get("volume") or 0.0),
                        }
            except Exception:
                pass

    enriched: List[Dict[str, Any]] = []
    for a in docs:
        sym = str(a.get("symbol") or "").upper()
        lm = live_map.get(sym)
        thr = float(a.get("threshold") or 0.0)
        cond = str(a.get("condition") or "above")
        dist_pct: Optional[float] = None
        if lm:
            if cond in {"above", "below"} and lm["price"] > 0:
                dist_pct = round(((thr - lm["price"]) / lm["price"]) * 100.0, 2)
            elif cond in {"pct_change_up", "pct_change_down"}:
                target_pct = abs(thr) if cond == "pct_change_up" else -abs(thr)
                dist_pct = round(target_pct - lm["change_pct"], 2)
            elif cond == "volume_above" and lm["volume"] > 0:
                dist_pct = round(((thr - lm["volume"]) / lm["volume"]) * 100.0, 2)
        enriched.append({
            **a,
            "symbol": sym,
            "enabled": a.get("enabled", True) is not False,
            "current_price": lm["price"] if lm else None,
            "change_pct": lm["change_pct"] if lm else None,
            "volume": lm["volume"] if lm else None,
            "distance_pct": dist_pct,
            "price_stale": include_live and not bool(lm),
        })

    return {
        "alerts": enriched,
        "summary": {
            "total": len(enriched),
            "active": sum(1 for a in enriched if not a.get("triggered") and a.get("enabled")),
            "paused": sum(1 for a in enriched if not a.get("triggered") and not a.get("enabled")),
            "triggered": sum(1 for a in enriched if a.get("triggered")),
        },
        "market_source": feed_source or ("standby" if not docs else "unavailable"),
        "last_updated": now_iso,
    }


@router.post("/alerts")
async def create_alert(req: AlertCreate, user: Dict[str, Any] = Depends(current_user)):
    if req.condition not in ALLOWED_ALERT_CONDITIONS:
        raise HTTPException(
            status_code=400,
            detail=f"condition must be one of {sorted(ALLOWED_ALERT_CONDITIONS)}",
        )
    doc = {
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "symbol": req.symbol.strip().upper(),
        "condition": req.condition,
        "threshold": float(req.threshold),
        "enabled": bool(req.enabled),
        "triggered": False,
        "triggered_at": None,
        "created_at": datetime.now(tz=timezone.utc).isoformat(),
    }
    await _db().alerts.insert_one(dict(doc))
    return doc


@router.patch("/alerts/{alert_id}")
async def update_alert(alert_id: str, req: AlertUpdate, user: Dict[str, Any] = Depends(current_user)):
    updates: Dict[str, Any] = {}
    if req.condition is not None:
        if req.condition not in ALLOWED_ALERT_CONDITIONS:
            raise HTTPException(status_code=400, detail=f"Invalid condition: {req.condition}")
        updates["condition"] = req.condition
    if req.threshold is not None:
        updates["threshold"] = float(req.threshold)
    if req.enabled is not None:
        updates["enabled"] = bool(req.enabled)
    if req.reset_triggered:
        updates["triggered"] = False
        updates["triggered_at"] = None
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")
    r = await _db().alerts.update_one(
        {"id": alert_id, "user_id": user["id"]},
        {"$set": updates},
    )
    if r.matched_count == 0:
        raise HTTPException(status_code=404, detail="Alert not found")
    return await _db().alerts.find_one({"id": alert_id, "user_id": user["id"]}, {"_id": 0})


@router.delete("/alerts/{alert_id}")
async def delete_alert(alert_id: str, user: Dict[str, Any] = Depends(current_user)):
    r = await _db().alerts.delete_one({"id": alert_id, "user_id": user["id"]})
    if r.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Alert not found")
    return {"status": "ok"}


@router.post("/alerts/check")
async def check_alerts(user: Dict[str, Any] = Depends(current_user)):
    """Evaluate all active alerts against current prices; mark triggered as needed."""
    alerts = await _db().alerts.find({"user_id": user["id"], "triggered": False}, {"_id": 0}).to_list(500)
    if not alerts:
        return {"triggered": [], "checked": 0}

    symbols = list({a["symbol"] for a in alerts})
    stats: Dict[str, Dict[str, float]] = {}
    try:
        tickers, _src = await md.ticker_24hr(symbols)
        for t in tickers:
            stats[t["symbol"]] = {
                "price": float(t["lastPrice"]),
                "pct": float(t.get("priceChangePercent") or 0),
                "vol": float(t.get("quoteVolume") or 0),
            }
    except Exception:
        for s in symbols:
            try:
                df, _ = await md.get_klines(s, "1m", 3)
                if not df.empty:
                    stats[s] = {"price": float(df.iloc[-1]["close"]), "pct": 0.0, "vol": float(df.iloc[-1]["volume"])}
            except Exception:
                continue

    triggered: List[Dict[str, Any]] = []
    for a in alerts:
        if a.get("enabled") is False:
            continue
        st = stats.get(a["symbol"])
        if not st:
            continue
        p, pct, vol = st["price"], st["pct"], st["vol"]
        cond = a["condition"]
        thr = float(a["threshold"])
        hit = (
            (cond == "above" and p >= thr)
            or (cond == "below" and p <= thr)
            or (cond == "pct_change_up" and pct >= thr)
            or (cond == "pct_change_down" and pct <= -abs(thr))
            or (cond == "volume_above" and vol >= thr)
        )
        if hit:
            now = datetime.now(tz=timezone.utc).isoformat()
            await _db().alerts.update_one(
                {"id": a["id"]},
                {"$set": {"triggered": True, "triggered_at": now, "triggered_price": p}},
            )
            triggered.append({**a, "triggered": True, "triggered_at": now, "triggered_price": p})
    return {"triggered": triggered, "checked": len(alerts)}
