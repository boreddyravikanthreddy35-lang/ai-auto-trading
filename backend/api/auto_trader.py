"""AI-Powered Automated Cryptocurrency Trading System API (`/api/auto-trader/*`)."""
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from services.auth import current_user, optional_user
from services import ai_trading_engine as engine
from services.notifications import emit_notification
from services.trading_account_service import check_live_trading_allowed

router = APIRouter(prefix="/auto-trader", tags=["auto_trader"])


def _db():
    from server import db as _database
    return _database


def _resolve_uid(user: Optional[Dict[str, Any]], fallback_user_id: Optional[str] = None) -> str:
    if user and user.get("id"):
        return user["id"]
    if fallback_user_id:
        return fallback_user_id
    return "default_user"


class AllocateRequest(BaseModel):
    user_id: Optional[str] = None
    amount: float = Field(..., gt=0, description="Capital to lock in INR or USDT")
    currency: str = Field("INR", description="INR | USD | USDT")
    mode: Optional[str] = Field(None, description="PAPER | LIVE")
    user_confirmed: bool = Field(
        False,
        description="Explicit user confirmation required to authorize locking wallet capital into AI Trading",
    )


class WithdrawRequest(BaseModel):
    user_id: Optional[str] = None
    target: str = Field("CAPITAL", description="CAPITAL | PROFIT | ALL_AVAILABLE")
    amount: Optional[float] = Field(None, gt=0, description="Amount to withdraw (omit for max available)")
    currency: str = Field("INR", description="INR | USD | USDT")
    mode: Optional[str] = Field(None, description="PAPER | LIVE")


class ConfigUpdateRequest(BaseModel):
    user_id: Optional[str] = None
    execution_mode: Optional[str] = None
    exchange_venue: Optional[str] = None
    selection_mode: Optional[str] = None
    manual_coins: Optional[List[str]] = None
    use_trade_intelligence: Optional[bool] = None
    use_llm_signals: Optional[bool] = None
    ai_bearish_exit_enabled: Optional[bool] = None
    display_currency: Optional[str] = None
    scan_interval_seconds: Optional[int] = None
    stop_loss_pct: Optional[float] = None
    take_profit_pct: Optional[float] = None
    trailing_stop_pct: Optional[float] = None
    min_entry_score: Optional[int] = None
    max_position_pct: Optional[float] = None
    max_open_positions: Optional[int] = None
    pause_exit_monitoring: Optional[bool] = None
    stop_exit_monitoring: Optional[bool] = None


class ControlRequest(BaseModel):
    user_id: Optional[str] = None
    action: str = Field(..., description="START | PAUSE | STOP")
    close_positions: bool = False


class RunCycleRequest(BaseModel):
    user_id: Optional[str] = None


class AnalyzeSymbolRequest(BaseModel):
    user_id: Optional[str] = None
    symbol: str
    trigger_ai_signal: bool = True


class ClosePositionRequest(BaseModel):
    user_id: Optional[str] = None
    symbol: str
    mode: Optional[str] = None


class ResetPaperRequest(BaseModel):
    user_id: Optional[str] = None


@router.get("/dashboard")
async def get_dashboard(
    user_id: Optional[str] = None,
    refresh_scanner: bool = False,
    user: Dict[str, Any] = Depends(current_user),
):
    """Get complete live state strictly for the authenticated user's AI Automated Crypto Trading dashboard."""
    uid = user["id"]
    try:
        return await engine.get_dashboard_state(_db(), uid, refresh_scanner=refresh_scanner)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/allocate")
async def allocate_capital(
    req: AllocateRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    """Allocate and lock a fixed capital budget strictly from verified user wallet/sandbox funds."""
    if not req.user_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Explicit user confirmation is required before locking wallet funds into AI trading.",
        )
    uid = user["id"]
    db = _db()
    target_mode = (req.mode or "").upper()
    if not target_mode:
        cfg = await engine.get_or_create_config(db, uid)
        target_mode = str(cfg.get("execution_mode", "PAPER")).upper()
    if target_mode == "LIVE":
        ok, _st, reason = await check_live_trading_allowed(db, uid)
        if not ok:
            raise HTTPException(status_code=403, detail=reason)
    try:
        res = await engine.allocate_capital(
            db, uid, amount=req.amount, currency=req.currency, mode=target_mode
        )
        await emit_notification(
            db,
            user_id=uid,
            kind="system",
            event_type="CAPITAL_ALLOCATED",
            category="SYSTEM",
            title=f"[CAPITAL ALLOCATED] {req.currency.upper()} {req.amount:,.2f} ({target_mode})",
            body="Explicitly authorized by user from SignalForge wallet/sandbox.",
            status="INFO",
            dedup_ttl=5.0,
        )
        return {"status": "ok", **res}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/withdraw")
async def withdraw_funds(
    req: WithdrawRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    """Withdraw available uninvested capital and/or separated profit balance."""
    uid = user["id"]
    try:
        res = await engine.withdraw_from_vault(
            _db(), uid, target=req.target, amount=req.amount, currency=req.currency, mode=req.mode
        )
        return {"status": "ok", **res}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/config")
async def save_config(
    req: ConfigUpdateRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    """Update coin selection mode, strategy parameters, and execution mode."""
    uid = user["id"]
    db = _db()
    if req.execution_mode and req.execution_mode.upper() == "LIVE":
        ok, _st, reason = await check_live_trading_allowed(db, uid)
        if not ok:
            raise HTTPException(status_code=403, detail=reason)
    try:
        cfg = await engine.update_config(db, uid, req.model_dump(exclude={"user_id"}))
        return {"status": "ok", "config": cfg}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/control")
async def control(
    req: ControlRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    """Start, Pause, or Stop the automated AI trading engine."""
    uid = user["id"]
    db = _db()
    if str(req.action or "").upper() == "START":
        cfg = await engine.get_or_create_config(db, uid)
        if str(cfg.get("execution_mode", "PAPER")).upper() == "LIVE":
            ok, _st, reason = await check_live_trading_allowed(db, uid)
            if not ok:
                raise HTTPException(status_code=403, detail=reason)
    try:
        res = await engine.control_trader(
            db, uid, action=req.action, close_positions=req.close_positions
        )
        return {"ok": True, **res}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/run-cycle")
async def run_cycle(
    req: RunCycleRequest = RunCycleRequest(),
    user: Dict[str, Any] = Depends(current_user),
):
    """Immediately execute one full market analysis + SL/TP monitor + trade cycle."""
    uid = user["id"]
    db = _db()
    cfg = await engine.get_or_create_config(db, uid)
    if str(cfg.get("execution_mode", "PAPER")).upper() == "LIVE":
        ok, _st, reason = await check_live_trading_allowed(db, uid)
        if not ok:
            raise HTTPException(status_code=403, detail=reason)
    try:
        return await engine.run_trading_cycle(db, uid, manual_trigger=True)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/refresh-scanner")
async def refresh_scanner(
    req: RunCycleRequest = RunCycleRequest(),
    user: Dict[str, Any] = Depends(current_user),
):
    """Refresh live market & Trade AI Intelligence scanner rankings without trading."""
    uid = user["id"]
    try:
        state = await engine.get_dashboard_state(_db(), uid, refresh_scanner=True)
        return {"status": "ok", "scanner": state["scanner"], "selected_coins": state["selected_coins"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/analyze-symbol")
async def analyze_symbol(
    req: AnalyzeSymbolRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    """Run deep quantitative + Trade AI Intelligence signal evaluation for a single coin."""
    uid = user["id"]
    try:
        db = _db()
        cfg = await engine.get_or_create_config(db, uid)
        eval_cfg = {**cfg, "use_trade_intelligence": True, "use_llm_signals": req.trigger_ai_signal}
        res = await engine.evaluate_coin_opportunity(db, uid, req.symbol, eval_cfg)
        return {"status": "ok", "analysis": res}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/close-position")
async def close_position(
    req: ClosePositionRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    """Close a specific open AI position immediately."""
    uid = user["id"]
    try:
        res = await engine.close_position_manual(_db(), uid, req.symbol, mode=req.mode)
        return {"status": "ok", "result": res}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/reset-paper")
async def reset_paper(
    req: ResetPaperRequest = ResetPaperRequest(),
    user: Dict[str, Any] = Depends(current_user),
):
    """Reset only the current user's PAPER AI Trading Sandbox vault and orders."""
    uid = user["id"]
    try:
        return await engine.reset_paper_sandbox(_db(), uid)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/worker-status")
async def worker_status():
    """Return 24/7 independent background engine heartbeat and cloud persistence status."""
    try:
        status = await engine.get_worker_status(_db())
        return {"status": "ok", **status}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
