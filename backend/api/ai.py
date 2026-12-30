"""AI Signal endpoints — multi-model generation, consensus, history & continuous calibration."""
import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from services import ai_signals as ai
from services import market_data as md
from services import signal_learning as sl
from services.auth import current_user, optional_user
from services.entitlements import enforce_signal_quota
from services.indicators import compute_indicators

router = APIRouter(prefix="/ai", tags=["ai"])


class SignalRequest(BaseModel):
    symbol: str = Field(..., description="e.g. BTCUSDT or BTCINR")
    timeframe: str = "1h"
    model: str = Field(
        "consensus",
        description="consensus | both | gemini | gemini_flash | gemini_next | gemma_quant | quant_ml | claude | openai | deepseek",
    )


def _db():
    from server import db as _database
    return _database


@router.get("/models")
async def list_models():
    """Return live AI model catalog and configuration status (no secret values)."""
    return {
        "status": "ok",
        "models": ai.get_models_catalog(),
        "active_consensus_models": ai.get_active_consensus_models(),
    }


@router.get("/calibration")
async def get_calibration():
    """Return real graded signal accuracy, per-model stats, regime hit rates & adaptive weights."""
    snapshot = await sl.get_calibration_snapshot(_db())
    return {"status": "ok", "calibration": snapshot}


@router.post("/train")
async def train_and_calibrate(user: Dict[str, Any] = Depends(current_user)):
    """Grade matured historical signals against live prices & update adaptive factor weights."""
    snapshot = await sl.grade_and_calibrate(_db(), max_signals=150)
    return {
        "status": "ok",
        "message": (
            f"Graded {snapshot.get('newly_graded', 0)} newly matured signal(s). "
            f"Total verified outcomes: {snapshot.get('total_graded', 0)}."
        ),
        "calibration": snapshot,
    }


@router.post("/signal")
async def generate_signal(req: SignalRequest, user: Optional[Dict[str, Any]] = Depends(optional_user)):
    valid_models = set(ai.MODEL_MAP.keys()) | {"both", "consensus"}
    if req.model not in valid_models:
        raise HTTPException(
            status_code=400,
            detail=f"model must be one of: {', '.join(sorted(valid_models))}",
        )

    if user:
        await enforce_signal_quota(_db(), user["id"])

    # 1) Fetch live candles + compute indicators in the pair's NATIVE quote currency
    try:
        df, kline_source = await md.get_klines(req.symbol, req.timeframe, 250)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch klines: {e}")
    if df is None or len(df) < 30:
        raise HTTPException(status_code=400, detail="Not enough candles to compute indicators")

    indicators = compute_indicators(df)
    base, quote = md.parse_symbol_parts(req.symbol)
    native_price = float(indicators.get("price") or indicators.get("close") or 0.0)
    native_vol = float(indicators.get("volume_24h") or 0.0)

    # 2) Build coin_meta STRICTLY preserving native quote currency (NEVER overwrite INR price with USD!)
    cg_id = md.SYMBOL_TO_COINGECKO.get(f"{base}USDT") or md.SYMBOL_TO_COINGECKO.get(req.symbol)
    usd_price = native_price
    if quote == "INR" and native_price > 0:
        try:
            fx = await md.get_usdt_inr_rate()
            usd_price = round(native_price / fx, 6)
        except Exception:
            usd_price = round(native_price / 88.0, 6)

    coin_meta: Dict[str, Any] = {
        "name": base,
        "symbol": req.symbol,
        "quote_currency": quote,
        "market_cap_rank": None,
        "current_price": native_price,  # ALWAYS native quote currency (INR for *INR, USDT for *USDT)
        "current_price_usd": usd_price,
        "price_change_percentage_24h": indicators.get("pct_change_24h"),
        "total_volume": native_vol,
    }
    if cg_id:
        try:
            all_markets = await md.coingecko_markets(per_page=100)
            match = next((m for m in all_markets if m["id"] == cg_id), None)
            if match:
                coin_meta["name"] = match.get("name", coin_meta["name"])
                coin_meta["market_cap_rank"] = match.get("market_cap_rank")
                coin_meta["current_price_usd"] = match.get("current_price") or usd_price
                if coin_meta["price_change_percentage_24h"] is None:
                    coin_meta["price_change_percentage_24h"] = match.get("price_change_percentage_24h")
                # Only use CoinGecko price/volume on USDT pairs when live close is absent
                if quote != "INR" and native_price <= 0:
                    coin_meta["current_price"] = match.get("current_price")
                    coin_meta["total_volume"] = match.get("total_volume")
        except Exception:
            pass

    # 3) Run Walk-Forward Quant ML calibration + load real historical calibration + 5-Agent preview
    db = _db()
    adaptive_weights = await sl.load_adaptive_weights(db)
    ml_result = sl.fit_walk_forward_model(df, indicators, horizon=5, learned_weights=adaptive_weights)
    cal_snapshot = await sl.get_calibration_snapshot(db)

    ti_preview = ai._build_technical_fallback_signal(
        "quant_ml", req.symbol, coin_meta, indicators, req.timeframe,
        ml_result=ml_result, adaptive_weights=adaptive_weights, model_mode="CALIBRATED_QUANT_ML",
    ).get("trade_intelligence")
    learning_ctx = sl.build_learning_context_text(cal_snapshot, ml_result, ti_preview)

    # 4) Execute model(s) in parallel
    session_base = f"signal-{req.symbol}-{uuid.uuid4().hex[:8]}"
    if req.model == "both":
        models = ["claude", "gemini"]
    elif req.model == "consensus":
        models = ai.get_active_consensus_models()
    else:
        models = [req.model]

    tasks = [
        ai.generate_signal(
            model_key=m,
            symbol=req.symbol,
            coin_meta=coin_meta,
            indicators=indicators,
            timeframe=req.timeframe,
            session_id=f"{session_base}-{m}",
            ml_result=ml_result,
            learning_context=learning_ctx,
            adaptive_weights=adaptive_weights,
        )
        for m in models
    ]
    results: List[Dict[str, Any]] = list(await asyncio.gather(*tasks))
    consensus_summary = ai.build_consensus_summary(results) if len(results) > 1 else None

    # 5) Persist to DB
    doc = {
        "id": str(uuid.uuid4()),
        "user_id": user["id"] if user else None,
        "symbol": req.symbol,
        "timeframe": req.timeframe,
        "model": req.model,
        "kline_source": kline_source,
        "indicators": indicators,
        "coin_meta": coin_meta,
        "ml_calibration": ml_result,
        "consensus_summary": consensus_summary,
        "results": results,
        "created_at": datetime.now(tz=timezone.utc).isoformat(),
    }
    await db.signal_runs.insert_one(dict(doc))

    # 6) Non-blocking background grading of matured past signals for this symbol
    try:
        asyncio.create_task(
            sl.grade_and_calibrate(
                db,
                symbols_filter=[req.symbol],
                max_signals=40,
                price_lookup={req.symbol.upper(): native_price} if native_price > 0 else None,
            )
        )
    except Exception:
        pass

    return {
        "id": doc["id"],
        "symbol": req.symbol,
        "timeframe": req.timeframe,
        "model": req.model,
        "indicators": indicators,
        "coin_meta": coin_meta,
        "ml_calibration": ml_result,
        "consensus_summary": consensus_summary,
        "calibration": cal_snapshot,
        "results": results,
        "created_at": doc["created_at"],
    }


@router.get("/history")
async def list_signals(user: Dict[str, Any] = Depends(current_user), limit: int = 50):
    user_id = user["id"]
    cursor = _db().signal_runs.find({"user_id": user_id}, {"_id": 0}).sort("created_at", -1).limit(limit)
    docs = await cursor.to_list(limit)
    return {"signals": docs}


@router.get("/history/anonymous")
async def list_anonymous_signals(limit: int = 20):
    """Recent anonymous signals strictly untied to any authenticated user account."""
    cursor = _db().signal_runs.find({"user_id": None}, {"_id": 0}).sort("created_at", -1).limit(limit)
    docs = await cursor.to_list(limit)
    return {"signals": docs}
