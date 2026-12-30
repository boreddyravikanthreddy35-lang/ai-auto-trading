"""AI Decisions & Trade Rejection Intelligence API — /api/ai-decisions/*.

Preserves existing `/api/ai-decisions`, `/stats`, `/latest` endpoints while adding:
- POST /api/ai-decisions/evaluate (live rejection explanation engine + real risk context)
- GET  /api/ai-decisions/rejections (persistent filterable rejection history)
- GET  /api/ai-decisions/rejections/analytics (real charts + trends + failed conditions)
- POST /api/ai-decisions/rejections/{rejection_id}/reevaluate (live auto re-evaluation)
- POST /api/ai-decisions/rejections/reevaluate-pending (batch re-evaluate pending)
- GET  /api/ai-decisions/trading-memory (honest real regime performance)
"""
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

import server
from services import ai_signals as ai_sig
from services import market_data as md
from services.auth import current_user, optional_user
from services.indicators import compute_indicators
from services.rejection_service import (
    build_user_risk_context,
    compute_real_trading_memory,
    compute_rejection_analytics,
    log_rejection_event,
    reevaluate_symbol,
)
from services.trade_intelligence import build_full_trade_intelligence

router = APIRouter(prefix="/ai-decisions", tags=["ai-decisions"])


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


class EvaluateRequest(BaseModel):
    symbol: str = Field(..., min_length=3, max_length=24)
    timeframe: str = Field("1h")
    model: str = Field("technical", description="technical | gemini | claude")
    account_balance: Optional[float] = Field(None, ge=0.0)
    max_risk_pct: Optional[float] = Field(None, ge=0.1, le=20.0)
    persist_rejection: bool = True


class ReevalRequest(BaseModel):
    account_balance: Optional[float] = Field(None, ge=0.0)
    max_risk_pct: Optional[float] = Field(None, ge=0.1, le=20.0)


@router.get("")
async def get_ai_decisions(
    user_id: Optional[str] = None,
    limit: int = 50,
    symbol: Optional[str] = None,
    user: Dict[str, Any] = Depends(current_user),
):
    """Get AI decision history strictly for the authenticated user."""
    db = server.db
    uid = user["id"]
    try:
        query: Dict[str, Any] = {"user_id": uid}
        if symbol:
            query["symbol"] = symbol
        decisions = await db.ai_decisions.find(
            query, {"_id": 0}
        ).sort("created_at", -1).limit(limit).to_list(limit)
        return {
            "status": "ok",
            "user_id": uid,
            "decisions": decisions,
            "count": len(decisions),
        }
    except Exception:
        return {"status": "ok", "decisions": [], "count": 0}


@router.get("/stats")
async def get_ai_stats(
    user_id: Optional[str] = None,
    user: Dict[str, Any] = Depends(current_user),
):
    """Statistics on AI decision quality strictly for the authenticated user."""
    db = server.db
    uid = user["id"]
    try:
        decisions = await db.ai_decisions.find(
            {"user_id": uid}, {"_id": 0}
        ).to_list(500)

        total = len(decisions)
        buys = sum(1 for d in decisions if d.get("decision") == "BUY")
        sells = sum(1 for d in decisions if d.get("decision") == "SELL")
        holds = sum(1 for d in decisions if d.get("decision") == "HOLD")
        approved = sum(1 for d in decisions if d.get("risk_verdict") == "APPROVED")
        rejected = sum(1 for d in decisions if d.get("risk_verdict") == "REJECTED")

        approval_rate = round((approved / total * 100), 1) if total > 0 else 0.0
        confs = [float(d.get("confidence", 0)) for d in decisions if d.get("confidence")]
        avg_confidence = round(sum(confs) / len(confs), 1) if confs else 0.0

        return {
            "status": "ok",
            "total_decisions": total,
            "breakdown": {"BUY": buys, "SELL": sells, "HOLD": holds},
            "risk_engine": {
                "approved": approved,
                "rejected": rejected,
                "approval_rate_pct": approval_rate,
            },
            "avg_confidence": avg_confidence,
        }
    except Exception:
        return {"status": "ok", "total_decisions": 0}


@router.get("/latest")
async def get_latest_decisions(
    user_id: Optional[str] = None,
    limit: int = 10,
    user: Dict[str, Any] = Depends(current_user),
):
    """Get the most recent AI decisions strictly for the authenticated user."""
    db = server.db
    try:
        decisions = await db.ai_decisions.find(
            {"user_id": user["id"]}, {"_id": 0}
        ).sort("created_at", -1).limit(limit).to_list(limit)
        return {"status": "ok", "decisions": decisions}
    except Exception:
        return {"status": "ok", "decisions": []}


# ── Advanced Trade Rejection Intelligence Endpoints ───────────────────────────

@router.post("/evaluate")
async def evaluate_trade_rejection_intelligence(
    req: EvaluateRequest,
    user: Optional[Dict[str, Any]] = Depends(optional_user),
):
    """Evaluate a live pair through the full 5-Agent + Trade Rejection Explanation Engine."""
    symbol = req.symbol.strip().upper().replace("/", "")
    tf = req.timeframe if req.timeframe in {"1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"} else "1h"
    model_key = req.model if req.model in {"technical", "gemini", "claude"} else "technical"

    try:
        df, kline_source = await md.get_klines(symbol, tf, 250)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch live market data: {e}")
    if df is None or len(df) < 30:
        raise HTTPException(status_code=400, detail=f"Insufficient candles ({len(df) if df is not None else 0}) for {symbol}")

    indicators = compute_indicators(df)
    base, quote = md.parse_symbol_parts(symbol)
    usd_price = indicators.get("price")
    usd_vol = indicators.get("volume_24h")
    if quote == "INR" and usd_price:
        try:
            fx = await md.get_usdt_inr_rate()
            usd_price = round(float(usd_price) / fx, 6)
            usd_vol = round(float(usd_vol or 0.0) / fx, 2)
        except Exception:
            pass

    coin_meta: Dict[str, Any] = {
        "name": base,
        "symbol": symbol,
        "current_price": usd_price,
        "price_change_percentage_24h": indicators.get("pct_change_24h"),
        "total_volume": usd_vol,
    }

    if model_key in ("gemini", "claude"):
        sig_res = await ai_sig.generate_signal(
            model_key=model_key,
            symbol=symbol,
            coin_meta=coin_meta,
            indicators=indicators,
            timeframe=tf,
            session_id=f"ti-{symbol}-{_now()}",
        )
        if "error" in sig_res or not sig_res.get("signal"):
            sig_res = ai_sig._build_technical_fallback_signal(model_key, symbol, coin_meta, indicators, tf)
    else:
        sig_res = ai_sig._build_technical_fallback_signal("gemini", symbol, coin_meta, indicators, tf)

    signal_dict = sig_res.get("signal") or {}
    db = server.db
    uid = user["id"] if user else None
    risk_ctx = await build_user_risk_context(
        db,
        uid,
        account_balance=req.account_balance,
        max_risk_pct=req.max_risk_pct,
    )

    intel = build_full_trade_intelligence(
        signal_dict,
        indicators,
        coin_meta,
        risk_context=risk_ctx,
        execution_status="NOT SUBMITTED",
        data_source=kline_source,
    )

    rejection_doc = None
    if req.persist_rejection and uid:
        rejection_doc = await log_rejection_event(
            db,
            user_id=uid,
            symbol=symbol,
            timeframe=tf,
            source="trade_intelligence",
            intel=intel,
            direction=signal_dict.get("action"),
            execution_status="NOT SUBMITTED",
        )

    if uid:
        intel["trading_memory"] = await compute_real_trading_memory(db, uid)

    return {
        "status": "ok",
        "symbol": symbol,
        "timeframe": tf,
        "model": sig_res.get("model") or model_key,
        "data_source": kline_source,
        "evaluated_at": intel["rejection_analysis"]["evaluated_at"],
        "rejection_id": rejection_doc["id"] if rejection_doc else None,
        "indicators": indicators,
        "coin_meta": coin_meta,
        "signal": signal_dict,
        "trade_intelligence": intel,
        "risk_context_used": {
            "account_balance": risk_ctx["account_balance"],
            "max_risk_pct": risk_ctx["max_risk_pct"],
            "open_positions": risk_ctx["open_positions"],
            "max_open_positions": risk_ctx["max_open_positions"],
            "min_required_score": risk_ctx["min_required_score"],
            "daily_loss_limit_reached": risk_ctx["daily_loss_limit_reached"],
        },
    }


@router.get("/rejections")
async def list_rejections(
    user: Dict[str, Any] = Depends(current_user),
    symbol: Optional[str] = Query(None, max_length=24),
    decision: Optional[str] = Query(None, description="REJECTED | WAIT"),
    severity: Optional[str] = Query(None, description="CRITICAL | HIGH | MEDIUM | LOW"),
    category: Optional[str] = Query(None, description="TECHNICAL | MARKET | STRATEGY | RISK"),
    search: Optional[str] = Query(None, max_length=64),
    limit: int = Query(100, ge=1, le=300),
):
    """List persisted Trade Rejection Intelligence records for the authenticated user."""
    db = server.db
    q: Dict[str, Any] = {"user_id": user["id"]}
    if symbol and symbol.strip():
        q["symbol"] = symbol.strip().upper()
    rows = await db.trade_rejections.find(q, {"_id": 0}).sort("created_at", -1).limit(300).to_list(300)

    if decision and decision.strip().upper() not in ("ALL", ""):
        du = decision.strip().upper()
        rows = [r for r in rows if str(r.get("final_decision") or "").upper() == du]
    if severity and severity.strip().upper() not in ("ALL", ""):
        su = severity.strip().upper()
        rows = [r for r in rows if str(r.get("rejection_severity") or "").upper() == su]
    if category and category.strip().upper() not in ("ALL", ""):
        cu = category.strip().upper()
        rows = [
            r for r in rows
            if any(str(fc.get("category") or "").upper() == cu for fc in (r.get("failed_conditions") or []))
        ]
    if search and search.strip():
        sq = search.strip().lower()
        rows = [
            r for r in rows
            if sq in str(r.get("symbol") or "").lower()
            or sq in str(r.get("primary_rejection_reason") or "").lower()
            or sq in str(r.get("primary_rejection_code") or "").lower()
            or sq in str(r.get("market_regime") or "").lower()
        ]
    return {"rejections": rows[:limit], "total_count": len(rows)}


@router.get("/rejections/analytics")
async def get_rejection_analytics(
    user: Dict[str, Any] = Depends(current_user),
    days: int = Query(30, ge=1, le=365),
    symbol: Optional[str] = Query(None, max_length=24),
):
    """Return real rejection frequency, reason breakdown, pair distribution, and daily/weekly trends."""
    data = await compute_rejection_analytics(server.db, user["id"], days=days, symbol=symbol)
    return {"status": "ok", **data}


@router.post("/rejections/{rejection_id}/reevaluate")
async def reevaluate_rejection_by_id(
    rejection_id: str,
    req: Optional[ReevalRequest] = None,
    user: Dict[str, Any] = Depends(current_user),
):
    """Re-evaluate a persisted rejected opportunity against fresh live market data (no auto-execution)."""
    doc = await server.db.trade_rejections.find_one({"id": rejection_id, "user_id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Rejection record not found")
    try:
        res = await reevaluate_symbol(
            server.db,
            user_id=user["id"],
            symbol=doc["symbol"],
            timeframe=doc.get("timeframe") or "1h",
            prior_rejection_id=rejection_id,
            account_balance=req.account_balance if req else None,
            max_risk_pct=req.max_risk_pct if req else None,
            notify_if_eligible=True,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Re-evaluation failed: {e}")
    return {"status": "ok", **res}


@router.post("/rejections/reevaluate-pending")
async def reevaluate_pending_batch(user: Dict[str, Any] = Depends(current_user)):
    """Re-evaluate up to 5 latest PENDING rejected setups for the current user."""
    rows = await server.db.trade_rejections.find(
        {"user_id": user["id"], "reevaluation_status": "PENDING"}, {"_id": 0}
    ).sort("created_at", -1).limit(20).to_list(20)
    seen = set()
    results = []
    for r in rows:
        sym = r.get("symbol")
        if not sym or sym in seen:
            continue
        seen.add(sym)
        if len(results) >= 5:
            break
        try:
            out = await reevaluate_symbol(
                server.db,
                user_id=user["id"],
                symbol=sym,
                timeframe=r.get("timeframe") or "1h",
                prior_rejection_id=r.get("id"),
                notify_if_eligible=True,
            )
            results.append({
                "rejection_id": r.get("id"),
                "symbol": sym,
                "became_eligible": out["became_eligible"],
                "reevaluation_status": out["reevaluation_status"],
                "final_decision": out["reevaluation_summary"]["final_decision"],
                "trade_quality_score": out["reevaluation_summary"]["trade_quality_score"],
            })
        except Exception as e:
            results.append({"rejection_id": r.get("id"), "symbol": sym, "error": str(e)})
    return {"status": "ok", "checked": len(results), "results": results, "auto_executed": False}


@router.get("/trading-memory")
async def get_trading_memory(user: Dict[str, Any] = Depends(current_user)):
    """Real regime trading memory computed strictly from user trades, decisions & rejections."""
    mem = await compute_real_trading_memory(server.db, user["id"])
    return {"status": "ok", **mem}
