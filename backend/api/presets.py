"""Strategy presets — save, load, edit, duplicate & delete named backtest parameter sets."""
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from services.auth import current_user
from services.backtest import STRATEGIES

router = APIRouter(prefix="/presets", tags=["presets"])

VALID_STRATEGIES = set(STRATEGIES.keys())


def _db():
    from server import db as _database
    return _database


class PresetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    strategy: str = Field(..., description="sma_crossover | ema_crossover | rsi | macd | bollinger_bands | breakout | ai_signal")
    market_type: Optional[str] = "crypto_global"
    exchange: Optional[str] = "auto"
    symbol: Optional[str] = None
    currency: Optional[str] = None
    interval: str = "1h"
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    limit: int = 500
    initial_cash: float = 10000.0
    fee_rate: float = 0.001
    slippage_pct: Optional[float] = 0.05
    position_size_pct: Optional[float] = 100.0
    stop_loss_pct: Optional[float] = 0.0
    take_profit_pct: Optional[float] = 0.0
    risk_per_trade_pct: Optional[float] = 0.0
    max_open_positions: Optional[int] = 1
    fast: Optional[int] = None
    slow: Optional[int] = None
    rsi_period: Optional[int] = None
    oversold: Optional[float] = None
    overbought: Optional[float] = None
    macd_fast: Optional[int] = None
    macd_slow: Optional[int] = None
    macd_signal: Optional[int] = None
    bb_period: Optional[int] = None
    bb_std: Optional[float] = None
    bb_mode: Optional[str] = None
    breakout_lookback: Optional[int] = None
    exit_lookback: Optional[int] = None
    ai_min_score: Optional[int] = None
    ai_exit_score: Optional[int] = None


class PresetUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=60)
    strategy: Optional[str] = None
    market_type: Optional[str] = None
    exchange: Optional[str] = None
    symbol: Optional[str] = None
    currency: Optional[str] = None
    interval: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    limit: Optional[int] = None
    initial_cash: Optional[float] = None
    fee_rate: Optional[float] = None
    slippage_pct: Optional[float] = None
    position_size_pct: Optional[float] = None
    stop_loss_pct: Optional[float] = None
    take_profit_pct: Optional[float] = None
    risk_per_trade_pct: Optional[float] = None
    max_open_positions: Optional[int] = None
    fast: Optional[int] = None
    slow: Optional[int] = None
    rsi_period: Optional[int] = None
    oversold: Optional[float] = None
    overbought: Optional[float] = None
    macd_fast: Optional[int] = None
    macd_slow: Optional[int] = None
    macd_signal: Optional[int] = None
    bb_period: Optional[int] = None
    bb_std: Optional[float] = None
    bb_mode: Optional[str] = None
    breakout_lookback: Optional[int] = None
    exit_lookback: Optional[int] = None
    ai_min_score: Optional[int] = None
    ai_exit_score: Optional[int] = None


_BASE_COLS = {
    "id", "user_id", "name", "strategy", "interval", "limit",
    "initial_cash", "fee_rate", "fast", "slow", "rsi_period", "oversold", "overbought", "created_at",
}

_EXTENDED_KEYS = [
    "market_type", "exchange", "symbol", "currency", "start_date", "end_date",
    "slippage_pct", "position_size_pct", "stop_loss_pct", "take_profit_pct",
    "risk_per_trade_pct", "max_open_positions", "macd_fast", "macd_slow", "macd_signal",
    "bb_period", "bb_std", "bb_mode", "breakout_lookback", "exit_lookback",
    "ai_min_score", "ai_exit_score",
]


def _extract_extended(payload: Dict[str, Any]) -> Dict[str, Any]:
    return {k: payload[k] for k in _EXTENDED_KEYS if payload.get(k) is not None}


def _merge_extended(doc: Dict[str, Any], ext_doc: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    merged = dict(doc)
    cfg = (ext_doc or {}).get("config") or {}
    for k, v in cfg.items():
        if v is not None and merged.get(k) is None:
            merged[k] = v
    return merged


@router.get("")
async def list_presets(user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    docs = await db.strategy_presets.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).to_list(200)
    ext_rows = await db.strategy_preset_configs.find({"user_id": user["id"]}, {"_id": 0}).to_list(200)
    ext_map = {r.get("id"): r for r in ext_rows if r.get("id")}
    return {"presets": [_merge_extended(d, ext_map.get(d.get("id"))) for d in docs]}


@router.post("")
async def create_preset(req: PresetCreate, user: Dict[str, Any] = Depends(current_user)):
    if req.strategy not in VALID_STRATEGIES:
        raise HTTPException(status_code=400, detail=f"invalid strategy; expected one of {sorted(VALID_STRATEGIES)}")
    db = _db()
    pid = str(uuid.uuid4())
    now_iso = datetime.now(tz=timezone.utc).isoformat()
    base_doc = {
        "id": pid,
        "user_id": user["id"],
        "name": req.name.strip(),
        "strategy": req.strategy,
        "interval": req.interval,
        "limit": req.limit,
        "initial_cash": req.initial_cash,
        "fee_rate": req.fee_rate,
        "fast": req.fast,
        "slow": req.slow,
        "rsi_period": req.rsi_period,
        "oversold": req.oversold,
        "overbought": req.overbought,
        "created_at": now_iso,
    }
    await db.strategy_presets.insert_one(dict(base_doc))
    ext = _extract_extended(req.model_dump())
    if ext:
        await db.strategy_preset_configs.update_one(
            {"id": pid, "user_id": user["id"]},
            {"$set": {"id": pid, "user_id": user["id"], "config": ext, "updated_at": now_iso}},
            upsert=True,
        )
    return _merge_extended(base_doc, {"config": ext})


@router.patch("/{preset_id}")
async def update_preset(preset_id: str, req: PresetUpdate, user: Dict[str, Any] = Depends(current_user)):
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")
    if "strategy" in updates and updates["strategy"] not in VALID_STRATEGIES:
        raise HTTPException(status_code=400, detail="invalid strategy")

    db = _db()
    existing = await db.strategy_presets.find_one({"id": preset_id, "user_id": user["id"]}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Preset not found")

    base_updates = {k: v for k, v in updates.items() if k in _BASE_COLS}
    if base_updates:
        await db.strategy_presets.update_one(
            {"id": preset_id, "user_id": user["id"]}, {"$set": base_updates}
        )
    ext_updates = _extract_extended(updates)
    if ext_updates:
        cur_ext = await db.strategy_preset_configs.find_one({"id": preset_id, "user_id": user["id"]}, {"_id": 0})
        merged_cfg = {**((cur_ext or {}).get("config") or {}), **ext_updates}
        await db.strategy_preset_configs.update_one(
            {"id": preset_id, "user_id": user["id"]},
            {"$set": {"id": preset_id, "user_id": user["id"], "config": merged_cfg, "updated_at": datetime.now(tz=timezone.utc).isoformat()}},
            upsert=True,
        )
    updated_base = await db.strategy_presets.find_one({"id": preset_id, "user_id": user["id"]}, {"_id": 0})
    updated_ext = await db.strategy_preset_configs.find_one({"id": preset_id, "user_id": user["id"]}, {"_id": 0})
    return _merge_extended(updated_base, updated_ext)


@router.post("/{preset_id}/duplicate")
async def duplicate_preset(preset_id: str, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    orig = await db.strategy_presets.find_one({"id": preset_id, "user_id": user["id"]}, {"_id": 0})
    if not orig:
        raise HTTPException(status_code=404, detail="Preset not found")
    orig_ext = await db.strategy_preset_configs.find_one({"id": preset_id, "user_id": user["id"]}, {"_id": 0})

    new_id = str(uuid.uuid4())
    now_iso = datetime.now(tz=timezone.utc).isoformat()
    copy_name = f"Copy of {orig.get('name', 'Preset')}"[:60]
    new_base = {**orig, "id": new_id, "name": copy_name, "created_at": now_iso}
    await db.strategy_presets.insert_one(dict(new_base))
    if orig_ext and orig_ext.get("config"):
        await db.strategy_preset_configs.insert_one({
            "id": new_id,
            "user_id": user["id"],
            "config": dict(orig_ext["config"]),
            "updated_at": now_iso,
        })
    return _merge_extended(new_base, orig_ext)


@router.delete("/{preset_id}")
async def delete_preset(preset_id: str, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    r = await db.strategy_presets.delete_one({"id": preset_id, "user_id": user["id"]})
    if r.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Preset not found")
    await db.strategy_preset_configs.delete_many({"id": preset_id, "user_id": user["id"]})
    return {"status": "ok"}
