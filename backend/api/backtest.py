"""Backtest endpoints — run multi-asset historical simulations, cancel, compare, history & CSV/PDF export."""
import asyncio
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from services import market_data as md
from services.auth import current_user, optional_user
from services.backtest import (
    STRATEGY_METADATA,
    STRATEGIES,
    BacktestCancelledError,
    render_backtest_csv,
    render_backtest_pdf,
    run_backtest_simulation,
)

router = APIRouter(prefix="/backtest", tags=["backtest"])

# Track user-initiated cancellation signals (bounded TTL cleanup)
_CANCELLED_RUNS: Dict[str, float] = {}


def _prune_cancelled() -> None:
    cutoff = time.time() - 900.0
    for k in [k for k, ts in _CANCELLED_RUNS.items() if ts < cutoff]:
        _CANCELLED_RUNS.pop(k, None)


class BacktestRequest(BaseModel):
    run_id: Optional[str] = None
    market_type: str = Field("crypto_global", description="crypto_global | crypto_india | indian_stocks | global_equities")
    exchange: str = Field("auto", description="auto | bybit | binance | kucoin | kraken | coindcx | nse | bse | yahoo")
    symbol: str = Field(..., description="e.g. BTCUSDT, BTCINR, RELIANCE.NS, AAPL")
    interval: str = "1h"
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    limit: int = Field(500, ge=60, le=3000)
    strategy: str = Field("sma_crossover", description="sma_crossover | ema_crossover | rsi | macd | bollinger_bands | breakout | ai_signal")
    initial_cash: float = Field(10000.0, gt=0)
    currency: Optional[str] = None
    fee_rate: Optional[float] = Field(None, ge=0.0, le=0.05)
    fee_pct: Optional[float] = Field(None, ge=0.0, le=5.0)
    slippage_pct: float = Field(0.05, ge=0.0, le=5.0)
    position_size_pct: float = Field(100.0, ge=1.0, le=100.0)
    stop_loss_pct: float = Field(0.0, ge=0.0, le=50.0)
    take_profit_pct: float = Field(0.0, ge=0.0, le=500.0)
    risk_per_trade_pct: float = Field(0.0, ge=0.0, le=25.0)
    max_open_positions: int = Field(1, ge=1, le=15)
    # Strategy-specific optional parameters
    fast: Optional[int] = Field(None, ge=2, le=300)
    slow: Optional[int] = Field(None, ge=4, le=600)
    rsi_period: Optional[int] = Field(None, ge=2, le=100)
    oversold: Optional[float] = Field(None, ge=1.0, le=49.0)
    overbought: Optional[float] = Field(None, ge=51.0, le=99.0)
    macd_fast: Optional[int] = Field(None, ge=2, le=100)
    macd_slow: Optional[int] = Field(None, ge=4, le=250)
    macd_signal: Optional[int] = Field(None, ge=2, le=100)
    bb_period: Optional[int] = Field(None, ge=5, le=200)
    bb_std: Optional[float] = Field(None, ge=0.5, le=5.0)
    bb_mode: Optional[str] = "mean_reversion"
    breakout_lookback: Optional[int] = Field(None, ge=3, le=250)
    exit_lookback: Optional[int] = Field(None, ge=2, le=200)
    ai_min_score: Optional[int] = Field(None, ge=45, le=90)
    ai_exit_score: Optional[int] = Field(None, ge=20, le=55)


class CompareBacktestsRequest(BaseModel):
    run_ids: List[str] = Field(..., min_length=2, max_length=6)


def _db():
    from server import db as _database
    return _database


@router.get("/metadata")
async def backtest_metadata():
    """Return supported markets, exchanges, timeframes, strategy schemas, and AI model availability."""
    meta = md.get_backtest_markets_metadata()
    return {
        **meta,
        "strategies": STRATEGY_METADATA,
        "ai_model_status": {
            "available": True,
            "model_name": "Causal 5-Agent Quant Ensemble",
            "mode": "DETERMINISTIC_CAUSAL",
            "note": "Runs zero-lookahead 5-factor Quant + Trade Intelligence scoring on historical candles without external rate-limit bottlenecks.",
        },
        "virtual_only": True,
    }


@router.post("/cancel/{run_id}")
async def cancel_backtest(run_id: str, user: Optional[Dict[str, Any]] = Depends(optional_user)):
    """Signal cancellation for an in-flight historical backtest run."""
    _prune_cancelled()
    _CANCELLED_RUNS[str(run_id)] = time.time()
    return {"status": "cancel_requested", "run_id": run_id}


@router.post("/run")
async def run_backtest(req: BacktestRequest, user: Optional[Dict[str, Any]] = Depends(optional_user)):
    """Run virtual chronological backtest simulation on verified historical OHLCV data."""
    _prune_cancelled()
    if req.strategy not in STRATEGIES:
        raise HTTPException(status_code=400, detail=f"strategy must be one of: {list(STRATEGIES.keys())}")
    if req.fast and req.slow and req.fast >= req.slow:
        raise HTTPException(status_code=400, detail="Fast period must be smaller than Slow period")
    if req.oversold and req.overbought and req.oversold >= req.overbought:
        raise HTTPException(status_code=400, detail="Oversold threshold must be lower than Overbought threshold")
    if req.macd_fast and req.macd_slow and req.macd_fast >= req.macd_slow:
        raise HTTPException(status_code=400, detail="MACD Fast period must be smaller than MACD Slow period")

    run_id = str(req.run_id or uuid.uuid4())
    cancel_fn = lambda: run_id in _CANCELLED_RUNS

    eff_fee_rate = (
        float(req.fee_rate)
        if req.fee_rate is not None
        else (float(req.fee_pct) / 100.0 if req.fee_pct is not None else 0.001)
    )
    eff_currency = str(req.currency or ("INR" if req.market_type in {"crypto_india", "indian_stocks"} or str(req.symbol).upper().endswith(("INR", ".NS", ".BO")) else "USD")).upper()

    try:
        df, data_meta = await md.get_historical_ohlcv(
            req.symbol,
            req.interval,
            market_type=req.market_type,
            exchange=req.exchange,
            start_date=req.start_date,
            end_date=req.end_date,
            limit=req.limit,
            cancel_check=cancel_fn,
        )
    except asyncio.CancelledError:
        _CANCELLED_RUNS.pop(run_id, None)
        raise HTTPException(status_code=499, detail="Backtest cancelled by user")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Historical market data unavailable: {e}")

    if df is None or len(df) < 35:
        raise HTTPException(status_code=400, detail=f"Insufficient candles ({0 if df is None else len(df)}) returned for selected range/timeframe (minimum 35 needed).")

    strat_params = {
        "fast": req.fast,
        "slow": req.slow,
        "rsi_period": req.rsi_period,
        "oversold": req.oversold,
        "overbought": req.overbought,
        "macd_fast": req.macd_fast,
        "macd_slow": req.macd_slow,
        "macd_signal": req.macd_signal,
        "bb_period": req.bb_period,
        "bb_std": req.bb_std,
        "bb_mode": req.bb_mode,
        "breakout_lookback": req.breakout_lookback,
        "exit_lookback": req.exit_lookback,
        "ai_min_score": req.ai_min_score,
        "ai_exit_score": req.ai_exit_score,
    }

    try:
        result = run_backtest_simulation(
            df,
            req.strategy,
            symbol=req.symbol.upper(),
            interval=req.interval,
            market_type=req.market_type,
            currency=eff_currency,
            initial_cash=req.initial_cash,
            fee_rate=eff_fee_rate,
            slippage_pct=req.slippage_pct,
            position_size_pct=req.position_size_pct,
            stop_loss_pct=req.stop_loss_pct,
            take_profit_pct=req.take_profit_pct,
            risk_per_trade_pct=req.risk_per_trade_pct,
            max_open_positions=req.max_open_positions,
            params=strat_params,
            cancel_check=cancel_fn,
        )
    except BacktestCancelledError:
        _CANCELLED_RUNS.pop(run_id, None)
        raise HTTPException(status_code=499, detail="Backtest cancelled by user")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        _CANCELLED_RUNS.pop(run_id, None)

    result["data_info"] = data_meta
    result["config"] = {
        "market_type": req.market_type,
        "exchange": req.exchange,
        "symbol": req.symbol.upper(),
        "interval": req.interval,
        "start_date": req.start_date,
        "end_date": req.end_date,
        "currency": eff_currency,
        "initial_cash": req.initial_cash,
        "fee_pct": round(eff_fee_rate * 100.0, 4),
        "slippage_pct": req.slippage_pct,
        "position_size_pct": req.position_size_pct,
        "stop_loss_pct": req.stop_loss_pct,
        "take_profit_pct": req.take_profit_pct,
        "risk_per_trade_pct": req.risk_per_trade_pct,
        "max_open_positions": req.max_open_positions,
    }

    now_iso = datetime.now(tz=timezone.utc).isoformat()
    # Keep top-level columns strictly aligned with Supabase backtest_runs schema; rich metadata sits inside `result` JSONB
    doc = {
        "id": run_id,
        "user_id": user["id"] if user else None,
        "symbol": req.symbol.upper(),
        "interval": req.interval,
        "candle_limit": int(data_meta["data_quality"]["candle_count"]),
        "strategy": req.strategy,
        "initial_cash": req.initial_cash,
        "fee_rate": eff_fee_rate,
        "kline_source": data_meta["data_source"],
        "result": result,
        "created_at": now_iso,
    }
    if user and user.get("id"):
        await _db().backtest_runs.insert_one(dict(doc))

    return {
        "id": doc["id"],
        "saved": bool(user and user.get("id")),
        "symbol": doc["symbol"],
        "interval": doc["interval"],
        "strategy": doc["strategy"],
        "kline_source": doc["kline_source"],
        "result": result,
        "created_at": doc["created_at"],
    }


@router.get("/history")
async def history(user: Dict[str, Any] = Depends(current_user), limit: int = Query(30, ge=1, le=100)):
    cursor = _db().backtest_runs.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).limit(limit)
    docs = await cursor.to_list(limit)
    # Trim heavy candle/curve arrays in history listing while retaining full metrics & config for quick load
    summaries = []
    for d in docs:
        res = d.get("result") or {}
        summaries.append({
            "id": d.get("id"),
            "symbol": d.get("symbol"),
            "interval": d.get("interval"),
            "candle_limit": d.get("candle_limit"),
            "strategy": d.get("strategy"),
            "strategy_label": res.get("strategy"),
            "initial_cash": d.get("initial_cash"),
            "fee_rate": d.get("fee_rate"),
            "kline_source": d.get("kline_source"),
            "created_at": d.get("created_at"),
            "metrics": res.get("metrics") or {},
            "config": res.get("config") or {},
            "data_info": res.get("data_info") or {},
        })
    return {"backtests": summaries}


@router.get("/runs/{run_id}")
async def get_run_detail(run_id: str, user: Dict[str, Any] = Depends(current_user)):
    doc = await _db().backtest_runs.find_one({"id": run_id, "user_id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Backtest run not found")
    return doc


@router.post("/compare")
async def compare_runs(req: CompareBacktestsRequest, user: Dict[str, Any] = Depends(current_user)):
    """Compare 2 to 6 saved backtest runs owned by the authenticated user."""
    runs: List[Dict[str, Any]] = []
    for rid in req.run_ids:
        doc = await _db().backtest_runs.find_one({"id": rid, "user_id": user["id"]}, {"_id": 0})
        if not doc:
            raise HTTPException(status_code=404, detail=f"Backtest run '{rid}' not found")
        res = doc.get("result") or {}
        m = res.get("metrics") or {}
        eq = res.get("equity_curve") or []
        init = float(m.get("initial_cash") or doc.get("initial_cash") or 1.0)
        # Normalized return % curve for apples-to-apples comparison across different currencies
        norm_curve = [
            {"idx": idx, "time": pt["time"], "return_pct": round(((float(pt["equity"]) - init) / init) * 100.0, 2)}
            for idx, pt in enumerate(eq[:: max(1, len(eq) // 80 or 1)])
        ] if eq else []
        runs.append({
            "id": doc["id"],
            "symbol": doc["symbol"],
            "interval": doc["interval"],
            "strategy": res.get("strategy") or doc["strategy"],
            "created_at": doc["created_at"],
            "kline_source": doc.get("kline_source"),
            "metrics": m,
            "normalized_curve": norm_curve,
        })
    return {"runs": runs}


@router.get("/runs/{run_id}/export")
async def export_run(
    run_id: str,
    format: str = Query("csv", pattern="^(csv|pdf)$"),
    user: Dict[str, Any] = Depends(current_user),
):
    doc = await _db().backtest_runs.find_one({"id": run_id, "user_id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Backtest run not found")

    safe_sym = "".join(ch for ch in str(doc.get("symbol", "backtest")) if ch.isalnum() or ch in ("_", "-"))
    if format == "pdf":
        pdf_bytes = render_backtest_pdf(doc)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="signalforge_backtest_{safe_sym}_{run_id[:8]}.pdf"'},
        )
    csv_text = render_backtest_csv(doc)
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="signalforge_backtest_{safe_sym}_{run_id[:8]}.csv"'},
    )


@router.delete("/runs/{run_id}")
async def delete_run(run_id: str, user: Dict[str, Any] = Depends(current_user)):
    r = await _db().backtest_runs.delete_one({"id": run_id, "user_id": user["id"]})
    if r.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Backtest run not found")
    return {"status": "ok"}
