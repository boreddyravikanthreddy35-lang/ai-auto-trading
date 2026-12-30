"""Background scheduler for auto-trading bots and alert checks.

Uses APScheduler AsyncIOScheduler.
Each bot has an interval_minutes; a job is registered per bot when the app starts.
On create/pause/delete, we sync the scheduler.
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from services import market_data as md
from services.notifications import emit_notification
from services.bot_runner import run_bot_once

logger = logging.getLogger(__name__)

_scheduler: Optional[AsyncIOScheduler] = None
_db = None
_WORKER_STATE: Dict[str, Any] = {
    "worker_id": f"worker-{datetime.now(tz=timezone.utc).strftime('%Y%m%d%H%M%S')}",
    "worker_mode": "combined",
    "started_at": None,
    "cycles_completed": 0,
    "active_traders_count": 0,
    "paused_monitored_count": 0,
    "active_bots_count": 0,
    "last_error": None,
}


async def _record_heartbeat_safe():
    if _db is None:
        return
    try:
        from services.ai_trading_engine import record_worker_heartbeat
        await record_worker_heartbeat(
            _db,
            worker_mode=_WORKER_STATE.get("worker_mode", "combined"),
            worker_id=_WORKER_STATE.get("worker_id", "primary"),
            cycles_completed=int(_WORKER_STATE.get("cycles_completed", 0)),
            active_traders_count=int(_WORKER_STATE.get("active_traders_count", 0)),
            paused_monitored_count=int(_WORKER_STATE.get("paused_monitored_count", 0)),
            active_bots_count=int(_WORKER_STATE.get("active_bots_count", 0)),
            interval_seconds=60,
            started_at=_WORKER_STATE.get("started_at"),
            last_error=_WORKER_STATE.get("last_error"),
        )
    except Exception as e:
        logger.debug("Heartbeat update skipped: %s", e)


def _job_id(bot_id: str) -> str:
    return f"bot-{bot_id}"


async def _bot_job(bot_id: str):
    if _db is None:
        return
    bot = await _db.bots.find_one({"id": bot_id, "active": True}, {"_id": 0})
    if not bot or bot.get("emergency_stopped"):
        # Bot no longer active — remove job
        try:
            _scheduler.remove_job(_job_id(bot_id))
        except Exception:
            pass
        return
    try:
        await run_bot_once(_db, bot, manual=False)
    except Exception as e:
        logger.exception("Bot %s run failed: %s", bot_id, e)
        try:
            await _db.bots.update_one(
                {"id": bot_id},
                {"$set": {
                    "last_execution_at": datetime.now(tz=timezone.utc).isoformat(),
                    "last_error": str(e)[:300],
                    "last_run_status": "error",
                }},
            )
        except Exception:
            pass


def get_job_next_run(bot_id: str) -> Optional[str]:
    """Return ISO timestamp of the bot's next scheduled APScheduler execution, if active."""
    if _scheduler is None:
        return None
    try:
        job = _scheduler.get_job(_job_id(bot_id))
        if job and getattr(job, "next_run_time", None):
            return job.next_run_time.isoformat()
    except Exception:
        pass
    return None


def schedule_bot(bot: Dict[str, Any]):
    """Register (or re-register) a scheduled job for a bot."""
    if _scheduler is None:
        return
    job_id = _job_id(bot["id"])
    interval_min = max(1, int(bot.get("interval_minutes", 15)))
    trigger = IntervalTrigger(minutes=interval_min)
    try:
        _scheduler.add_job(
            _bot_job, trigger, id=job_id, args=[bot["id"]],
            replace_existing=True, max_instances=1, coalesce=True,
            next_run_time=datetime.now(tz=timezone.utc),
        )
    except Exception as e:
        logger.exception("Failed to schedule bot %s: %s", bot["id"], e)
        if _db is not None:
            try:
                asyncio.create_task(_db.bots.update_one(
                    {"id": bot["id"]},
                    {"$set": {"last_error": f"schedule_failed: {e}"[:300], "last_run_status": "error"}},
                ))
            except Exception:
                pass


def unschedule_bot(bot_id: str):
    if _scheduler is None:
        return
    try:
        _scheduler.remove_job(_job_id(bot_id))
    except Exception:
        pass


async def _alerts_job():
    """Check all active alerts across all users; fire notifications when triggered."""
    if _db is None:
        return
    active = await _db.alerts.find({"triggered": False}, {"_id": 0}).to_list(2000)
    if not active:
        return

    # Group by symbol so we hit ticker once per symbol
    symbols = sorted({a["symbol"] for a in active if a.get("enabled") is not False})
    if not symbols:
        return
    stats: Dict[str, Dict[str, float]] = {}
    try:
        tickers, _src = await md.ticker_24hr(symbols)
        for t in tickers:
            stats[t["symbol"]] = {
                "price": float(t["lastPrice"]),
                "pct": float(t.get("priceChangePercent") or 0.0),
                "vol": float(t.get("quoteVolume") or 0.0),
            }
    except Exception:
        for s in symbols:
            try:
                df, _ = await md.get_klines(s, "1m", 3)
                if not df.empty:
                    stats[s] = {"price": float(df.iloc[-1]["close"]), "pct": 0.0, "vol": float(df.iloc[-1]["volume"])}
            except Exception:
                continue

    now = datetime.now(tz=timezone.utc).isoformat()
    for a in active:
        if a.get("enabled") is False:
            continue
        st = stats.get(a["symbol"])
        if not st:
            continue
        p, pct, vol = st["price"], st["pct"], st["vol"]
        cond = a.get("condition", "above")
        thr = float(a["threshold"])
        hit = (
            (cond == "above" and p >= thr)
            or (cond == "below" and p <= thr)
            or (cond == "pct_change_up" and pct >= thr)
            or (cond == "pct_change_down" and pct <= -abs(thr))
            or (cond == "volume_above" and vol >= thr)
        )
        if not hit:
            continue
        await _db.alerts.update_one(
            {"id": a["id"]},
            {"$set": {"triggered": True, "triggered_at": now, "triggered_price": p}},
        )
        qsym = "₹" if str(a["symbol"]).upper().endswith("INR") else "$"
        await emit_notification(
            _db,
            user_id=a["user_id"],
            kind="alert",
            event_type="PRICE_ALERT",
            category="SYSTEM",
            symbol=a["symbol"],
            title=f"[ALERT] {a['symbol']} {cond.replace('_', ' ')} {thr}",
            body=f"Current Price: {qsym}{p:,.4f}".rstrip("0").rstrip(".") + f" (24h: {pct:+.2f}%)",
            status="ALERT",
            dedup_key=f"alert:{a['id']}",
            payload={"alert_id": a["id"], "symbol": a["symbol"], "price": p, "condition": cond, "threshold": thr},
        )


async def _auto_ai_trader_job():
    """Background continuous AI trading job running automatically for all active user vaults."""
    if _db is None:
        return
    try:
        from services.ai_trading_engine import run_all_active_scheduled_traders
        stats = await run_all_active_scheduled_traders(_db, return_stats=True)
        _WORKER_STATE["cycles_completed"] = int(_WORKER_STATE.get("cycles_completed", 0)) + 1
        if isinstance(stats, dict):
            _WORKER_STATE["active_traders_count"] = int(stats.get("active_traders", 0))
            _WORKER_STATE["paused_monitored_count"] = int(stats.get("paused_monitored", 0))
        _WORKER_STATE["last_error"] = None
    except Exception as e:
        _WORKER_STATE["last_error"] = str(e)[:300]
        logger.exception("Auto AI Trader background job error: %s", e)
    finally:
        await _record_heartbeat_safe()


async def _auto_reeval_job():
    """Gently re-evaluate PENDING rejected setups against fresh live data (never auto-executes)."""
    if _db is None:
        return
    try:
        from services.rejection_service import run_auto_reevaluation_poll
        await run_auto_reevaluation_poll(_db, max_per_cycle=6)
    except Exception as e:
        logger.debug("Auto re-evaluation job error: %s", e)


async def start(db, worker_mode: str = "combined"):
    """Start the scheduler and schedule all currently-active bots + alerts poller."""
    global _scheduler, _db
    _db = db
    if _scheduler is not None:
        return
    _WORKER_STATE["worker_mode"] = worker_mode or "combined"
    _WORKER_STATE["started_at"] = datetime.now(tz=timezone.utc).isoformat()
    _WORKER_STATE["last_error"] = None
    _scheduler = AsyncIOScheduler(timezone="UTC")
    _scheduler.start()

    # Global alerts poller — every 60s
    _scheduler.add_job(_alerts_job, IntervalTrigger(seconds=60), id="alerts-check", replace_existing=True, max_instances=1, coalesce=True)

    # Auto AI Trader continuous background job — every 60s
    _scheduler.add_job(_auto_ai_trader_job, IntervalTrigger(seconds=60), id="auto-ai-trader-poll", replace_existing=True, max_instances=1, coalesce=True)

    # Automatic Trade Rejection re-evaluation — every 180s (read-only notification, never auto-executes)
    _scheduler.add_job(_auto_reeval_job, IntervalTrigger(seconds=180), id="rejection-reeval-poll", replace_existing=True, max_instances=1, coalesce=True)

    # Schedule active bots
    active_bots = await db.bots.find({"active": True}, {"_id": 0}).to_list(500)
    _WORKER_STATE["active_bots_count"] = len(active_bots)
    for bot in active_bots:
        schedule_bot(bot)
    await _record_heartbeat_safe()
    logger.info("Scheduler started (%s); %d active bots + alerts + continuous Auto AI Trader poller", _WORKER_STATE["worker_mode"], len(active_bots))


def shutdown():
    global _scheduler
    if _scheduler is None:
        return
    try:
        _scheduler.shutdown(wait=False)
    except Exception:
        pass
    _scheduler = None
