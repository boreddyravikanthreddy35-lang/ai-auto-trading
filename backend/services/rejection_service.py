"""Trade Rejection Persistence, Analytics, Trading Memory & Automatic Re-Evaluation Service.

Persists every rejected / WAIT trade evaluation into `db.trade_rejections` with deduplication,
computes real analytics charts & real regime trading memory (zero synthetic/fake rows), and
re-evaluates pending rejected opportunities against live market data — notifying the user via
WebSocket if an opportunity flips to eligible, while NEVER auto-executing orders.
"""
import logging
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from services import ai_signals as ai_sig
from services import market_data as md
from services.indicators import compute_indicators
from services.notifications import emit_notification
from services.trade_intelligence import build_full_trade_intelligence

logger = logging.getLogger(__name__)

_REJ_DEDUP_CACHE: Dict[str, float] = {}
_REJ_DEDUP_TTL = 120.0


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _prune_dedup() -> None:
    if len(_REJ_DEDUP_CACHE) > 2000:
        now = time.time()
        for k in [k for k, exp in _REJ_DEDUP_CACHE.items() if exp <= now]:
            _REJ_DEDUP_CACHE.pop(k, None)


def _agent_snapshot(five_agents: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for key, ag in (five_agents or {}).items():
        out.append({
            "key": key,
            "name": ag.get("name") or key.title(),
            "score": ag.get("score"),
            "confidence": ag.get("confidence"),
            "state": ag.get("state"),
            "recommendation": ag.get("recommendation"),
            "analysis_result": ag.get("analysis_result"),
            "caused_rejection": bool(ag.get("caused_rejection")),
            "explanation": ag.get("explanation") or ag.get("rationale"),
            "passed_conditions": ag.get("passed_conditions") or [],
            "failed_conditions": ag.get("failed_conditions") or [],
        })
    return out


async def build_user_risk_context(
    db,
    user_id: Optional[str],
    *,
    account_balance: Optional[float] = None,
    max_risk_pct: Optional[float] = None,
) -> Dict[str, Any]:
    """Read real user balance, open positions, daily PnL, and configured risk settings."""
    ctx: Dict[str, Any] = {
        "account_balance": float(account_balance) if account_balance is not None else 1000.0,
        "max_risk_pct": float(max_risk_pct) if max_risk_pct is not None else 1.0,
        "open_positions": 0,
        "max_open_positions": 20,
        "daily_loss_limit_reached": False,
        "min_required_score": 75,
        "proposed_size_usd": 100.0,
    }
    if not user_id or db is None:
        return ctx

    try:
        p = await db.portfolios.find_one({"user_id": user_id}, {"_id": 0})
        if p and account_balance is None and p.get("cash") is not None:
            ctx["account_balance"] = round(float(p["cash"]), 2)
    except Exception:
        pass

    try:
        cfg = await db.ai_trader_configs.find_one({"user_id": user_id}, {"_id": 0})
        if cfg:
            if cfg.get("min_entry_score"):
                ctx["min_required_score"] = max(55, min(90, int(cfg["min_entry_score"])))
            if cfg.get("max_open_positions"):
                ctx["max_open_positions"] = int(cfg["max_open_positions"])
    except Exception:
        pass

    try:
        us = await db.user_settings.find_one({"user_id": user_id}, {"_id": 0})
        if us and isinstance(us.get("risk_management"), dict):
            rm = us["risk_management"]
            if max_risk_pct is None and rm.get("risk_per_trade_pct") is not None:
                ctx["max_risk_pct"] = float(rm["risk_per_trade_pct"])
            if rm.get("max_open_positions"):
                ctx["max_open_positions"] = int(rm["max_open_positions"])
            if rm.get("max_investment_per_trade"):
                ctx["proposed_size_usd"] = float(rm["max_investment_per_trade"])
    except Exception:
        pass

    try:
        pos_list = await db.positions.find({"user_id": user_id}, {"_id": 0}).to_list(200)
        ctx["open_positions"] = sum(
            1 for pos in pos_list if float(pos.get("quantity", 0) or 0) > 0.000001 and pos.get("status") != "CLOSED"
        )
    except Exception:
        pass

    try:
        since = (datetime.now(tz=timezone.utc) - timedelta(hours=24)).isoformat()
        recent = await db.trades.find({"user_id": user_id, "created_at": {"$gte": since}}, {"_id": 0}).to_list(300)
        daily_pnl = sum(float(t.get("realized_pnl") or 0.0) for t in recent)
        if ctx["account_balance"] > 0 and daily_pnl <= -(ctx["account_balance"] * 0.05):
            ctx["daily_loss_limit_reached"] = True
    except Exception:
        pass

    return ctx


async def log_rejection_event(
    db,
    *,
    user_id: Optional[str],
    symbol: str,
    timeframe: str = "1h",
    source: str = "trade_intelligence",
    intel: Dict[str, Any],
    direction: Optional[str] = None,
    execution_status: str = "NOT SUBMITTED",
    dedup_ttl: float = _REJ_DEDUP_TTL,
) -> Optional[Dict[str, Any]]:
    """Persist a rejected/WAIT evaluation into `db.trade_rejections` with deduplication."""
    if not user_id or db is None:
        return None
    ra = intel.get("rejection_analysis") or {}
    decision = str(ra.get("final_decision") or (intel.get("decision_engine") or {}).get("final_decision") or "WAIT").upper()
    if decision in ("BUY", "SELL"):
        return None  # Only persist rejected / WAIT opportunities

    sym_u = str(symbol or ra.get("symbol") or "").upper()
    dir_u = str(direction or ra.get("direction") or "HOLD").upper()
    primary = ra.get("primary_rejection") or {}
    p_code = primary.get("code") or "UNSPECIFIED"

    _prune_dedup()
    dedup_key = f"{user_id}:{sym_u}:{dir_u}:{p_code}:{source}"
    now_ts = time.time()
    if dedup_ttl > 0 and _REJ_DEDUP_CACHE.get(dedup_key, 0.0) > now_ts:
        return None
    if dedup_ttl > 0:
        _REJ_DEDUP_CACHE[dedup_key] = now_ts + dedup_ttl

    statuses = dict(intel.get("statuses") or {})
    statuses["execution_status"] = execution_status

    doc = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "symbol": sym_u,
        "timeframe": timeframe,
        "source": source,
        "direction": dir_u,
        "current_price": ra.get("current_price"),
        "ai_confidence": ra.get("ai_confidence"),
        "trade_quality_score": ra.get("trade_quality_score"),
        "min_required_score": ra.get("min_required_score", 75),
        "market_regime": ra.get("market_regime") or "UNKNOWN",
        "selected_strategy": ra.get("selected_strategy"),
        "risk_assessment": ra.get("risk_assessment") or "UNKNOWN",
        "primary_rejection_code": p_code,
        "primary_rejection_reason": primary.get("detail") or (intel.get("decision_engine") or {}).get("reason") or "Setup did not satisfy entry criteria",
        "primary_rejection": primary or None,
        "secondary_rejections": ra.get("secondary_rejections") or [],
        "failed_conditions": ra.get("failed_conditions") or [],
        "successful_conditions": ra.get("successful_conditions") or [],
        "required_improvements": ra.get("required_improvements") or [],
        "rejection_severity": ra.get("rejection_severity") or "MEDIUM",
        "rejecting_agents": ra.get("rejecting_agents") or [],
        "final_decision": decision,
        "statuses": statuses,
        "agent_summary": _agent_snapshot(intel.get("five_agents") or {}),
        "score_breakdown": intel.get("rejection_score_breakdown") or {},
        "counterfactual_engine": intel.get("counterfactual_engine") or {},
        "reevaluate_triggers": ra.get("reevaluate_triggers") or {},
        "reevaluation_status": "PENDING",  # PENDING | ELIGIBLE | STILL_BLOCKED
        "reevaluated_at": None,
        "reevaluation_summary": None,
        "created_at": _now_iso(),
    }
    try:
        await db.trade_rejections.insert_one(dict(doc))
        return doc
    except Exception as e:
        logger.warning("Failed to persist trade_rejection: %s", e)
        return None


async def compute_real_trading_memory(db, user_id: str) -> Dict[str, Any]:
    """Compute honest trading memory strictly from persisted `db.trades`, `db.ai_decisions`, and `db.trade_rejections`."""
    try:
        trades = await db.trades.find({"user_id": user_id}, {"_id": 0}).sort("created_at", -1).limit(500).to_list(500)
    except Exception:
        trades = []
    try:
        decisions = await db.ai_decisions.find({"user_id": user_id}, {"_id": 0}).sort("created_at", -1).limit(400).to_list(400)
    except Exception:
        decisions = []
    try:
        rejections = await db.trade_rejections.find({"user_id": user_id}, {"_id": 0}).sort("created_at", -1).limit(400).to_list(400)
    except Exception:
        rejections = []

    # Map order_id -> regime from ai_decisions
    regime_by_order: Dict[str, str] = {}
    for d in decisions:
        oid = d.get("order_id")
        if oid and d.get("market_regime"):
            regime_by_order[str(oid)] = str(d["market_regime"])

    closed_sells = [t for t in trades if str(t.get("side") or "").upper() == "SELL"]
    by_regime: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0})
    for t in closed_sells:
        reg = regime_by_order.get(str(t.get("order_id") or t.get("id") or "")) or "UNCLASSIFIED"
        pnl = float(t.get("realized_pnl") or 0.0)
        by_regime[reg]["trades"] += 1
        if pnl > 0:
            by_regime[reg]["wins"] += 1
        by_regime[reg]["pnl"] += pnl

    regime_perf = [
        {
            "regime": reg,
            "trades": st["trades"],
            "win_rate": round((st["wins"] / st["trades"]) * 100.0, 1) if st["trades"] > 0 else 0.0,
            "net_pnl": round(st["pnl"], 2),
        }
        for reg, st in sorted(by_regime.items(), key=lambda kv: kv[1]["trades"], reverse=True)
    ]

    # Real lessons derived from most frequent rejection causes
    reason_counts = Counter(r.get("primary_rejection_code") for r in rejections if r.get("primary_rejection_code"))
    lessons = [
        f"{code.replace('_', ' ').title()} blocked {cnt} evaluated setup(s)."
        for code, cnt in reason_counts.most_common(4)
    ]

    best_regime = max(regime_perf, key=lambda r: (r["win_rate"], r["trades"]), default=None) if regime_perf else None
    return {
        "data_status": "LIVE_RECORDS" if (closed_sells or rejections) else "EMPTY",
        "total_closed_trades": len(closed_sells),
        "total_rejections_recorded": len(rejections),
        "regime_performance": regime_perf,
        "best_strategy": (
            f"Best observed regime: {best_regime['regime']} ({best_regime['win_rate']}% across {best_regime['trades']} trade(s))"
            if best_regime else "Insufficient closed trades recorded yet"
        ),
        "recent_lessons": lessons,
        "note": "Computed strictly from your persisted SignalForge trades, AI decisions, and rejection logs.",
    }


async def compute_rejection_analytics(
    db,
    user_id: str,
    *,
    days: int = 30,
    symbol: Optional[str] = None,
) -> Dict[str, Any]:
    """Aggregate persistent rejection history for charts and audits."""
    cutoff = (datetime.now(tz=timezone.utc) - timedelta(days=max(1, min(365, days)))).isoformat()
    q: Dict[str, Any] = {"user_id": user_id}
    if symbol and symbol.strip():
        q["symbol"] = symbol.strip().upper()
    rows = await db.trade_rejections.find(q, {"_id": 0}).sort("created_at", -1).limit(500).to_list(500)
    rows = [r for r in rows if str(r.get("created_at") or "") >= cutoff]

    total = len(rows)
    wait_cnt = sum(1 for r in rows if r.get("final_decision") == "WAIT")
    rej_cnt = sum(1 for r in rows if r.get("final_decision") == "REJECTED")
    elig_cnt = sum(1 for r in rows if r.get("reevaluation_status") == "ELIGIBLE")
    scores = [float(r["trade_quality_score"]) for r in rows if r.get("trade_quality_score") is not None]
    confs = [float(r["ai_confidence"]) for r in rows if r.get("ai_confidence") is not None]

    reason_ctr: Counter = Counter()
    sym_ctr: Counter = Counter()
    reg_ctr: Counter = Counter()
    sev_ctr: Counter = Counter()
    cond_ctr: Counter = Counter()
    daily_map: Dict[str, Dict[str, int]] = defaultdict(lambda: {"REJECTED": 0, "WAIT": 0, "total": 0})
    weekly_map: Dict[str, Dict[str, int]] = defaultdict(lambda: {"REJECTED": 0, "WAIT": 0, "total": 0})

    for r in rows:
        reason_ctr[str(r.get("primary_rejection_code") or "OTHER")] += 1
        sym_ctr[str(r.get("symbol") or "UNKNOWN")] += 1
        reg_ctr[str(r.get("market_regime") or "UNKNOWN")] += 1
        sev_ctr[str(r.get("rejection_severity") or "MEDIUM")] += 1
        for fc in r.get("failed_conditions") or []:
            cond_ctr[str(fc.get("title") or fc.get("code") or "Condition")] += 1

        ts_str = str(r.get("created_at") or "")
        dec = "WAIT" if r.get("final_decision") == "WAIT" else "REJECTED"
        try:
            dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            dkey = dt.strftime("%Y-%m-%d")
            iso_yr, iso_wk, _ = dt.isocalendar()
            wkey = f"{iso_yr}-W{iso_wk:02d}"
            daily_map[dkey][dec] += 1
            daily_map[dkey]["total"] += 1
            weekly_map[wkey][dec] += 1
            weekly_map[wkey]["total"] += 1
        except Exception:
            pass

    by_reason = [
        {"reason": k.replace("_", " ").title(), "code": k, "count": v, "pct": round((v / total) * 100.0, 1) if total else 0.0}
        for k, v in reason_ctr.most_common(8)
    ]
    by_symbol = [{"symbol": k, "count": v} for k, v in sym_ctr.most_common(10)]
    by_regime = [{"regime": k, "count": v} for k, v in reg_ctr.most_common()]
    by_severity = [{"severity": k, "count": v} for k, v in sev_ctr.most_common()]
    top_failed_conditions = [{"condition": k, "count": v} for k, v in cond_ctr.most_common(10)]

    daily_trend = [{"date": k, **v} for k, v in sorted(daily_map.items())[-14:]]
    weekly_trend = [{"week": k, **v} for k, v in sorted(weekly_map.items())[-8:]]
    trading_memory = await compute_real_trading_memory(db, user_id)

    return {
        "total_rejections": total,
        "wait_count": wait_cnt,
        "hard_rejected_count": rej_cnt,
        "eligible_after_reeval": elig_cnt,
        "avg_quality_score": round(sum(scores) / len(scores), 1) if scores else None,
        "avg_confidence": round(sum(confs) / len(confs), 1) if confs else None,
        "by_reason": by_reason,
        "by_symbol": by_symbol,
        "by_regime": by_regime,
        "by_severity": by_severity,
        "daily_trend": daily_trend,
        "weekly_trend": weekly_trend,
        "top_failed_conditions": top_failed_conditions,
        "trading_memory": trading_memory,
    }


async def reevaluate_symbol(
    db,
    *,
    user_id: str,
    symbol: str,
    timeframe: str = "1h",
    prior_rejection_id: Optional[str] = None,
    account_balance: Optional[float] = None,
    max_risk_pct: Optional[float] = None,
    notify_if_eligible: bool = True,
) -> Dict[str, Any]:
    """Re-evaluate a symbol on fresh live market data; notify if eligible; NEVER auto-execute."""
    sym_u = str(symbol or "").strip().upper()
    df, kline_source = await md.get_klines(sym_u, timeframe, 250)
    if df is None or len(df) < 30:
        raise RuntimeError(f"Insufficient live candles for {sym_u} ({timeframe})")

    indicators = compute_indicators(df)
    base, quote = md.parse_symbol_parts(sym_u)
    coin_meta = {
        "name": base,
        "symbol": sym_u,
        "current_price": indicators.get("price"),
        "price_change_percentage_24h": indicators.get("pct_change_24h"),
        "total_volume": indicators.get("volume_24h"),
    }
    tech_res = ai_sig._build_technical_fallback_signal("gemini", sym_u, coin_meta, indicators, timeframe)
    signal_dict = tech_res["signal"]

    risk_ctx = await build_user_risk_context(db, user_id, account_balance=account_balance, max_risk_pct=max_risk_pct)
    intel = build_full_trade_intelligence(
        signal_dict,
        indicators,
        coin_meta,
        risk_context=risk_ctx,
        execution_status="NOT SUBMITTED",
        data_source=kline_source,
    )
    statuses = intel["statuses"]
    became_eligible = (
        statuses["final_decision"] in ("BUY", "SELL")
        and statuses["strategy_validation"] == "PASSED"
        and statuses["risk_validation"] == "APPROVED"
    )
    now = _now_iso()
    new_status = "ELIGIBLE" if became_eligible else "STILL_BLOCKED"

    reeval_summary = {
        "checked_at": now,
        "data_source": kline_source,
        "price": indicators.get("price"),
        "final_decision": statuses["final_decision"],
        "trade_quality_score": intel["trade_quality"]["score"],
        "min_required_score": risk_ctx["min_required_score"],
        "strategy_validation": statuses["strategy_validation"],
        "risk_validation": statuses["risk_validation"],
        "primary_rejection_reason": (intel["rejection_analysis"].get("primary_rejection") or {}).get("detail"),
        "became_eligible": became_eligible,
        "auto_executed": False,
    }

    target_id = prior_rejection_id
    prior_doc = None
    if target_id:
        prior_doc = await db.trade_rejections.find_one({"id": target_id, "user_id": user_id}, {"_id": 0})
    else:
        prior_doc = await db.trade_rejections.find_one(
            {"user_id": user_id, "symbol": sym_u, "reevaluation_status": "PENDING"},
            {"_id": 0},
        )
        if prior_doc:
            target_id = prior_doc["id"]

    if target_id and prior_doc:
        await db.trade_rejections.update_one(
            {"id": target_id, "user_id": user_id},
            {"$set": {
                "reevaluation_status": new_status,
                "reevaluated_at": now,
                "reevaluation_summary": reeval_summary,
            }},
        )

    if became_eligible and notify_if_eligible:
        await emit_notification(
            db,
            user_id=user_id,
            kind="system",
            event_type="OPPORTUNITY_ELIGIBLE",
            category=statuses["final_decision"],
            symbol=sym_u,
            title=f"[RE-EVALUATED ELIGIBLE] {statuses['final_decision']} {sym_u}",
            body=(
                f"Previously rejected setup now satisfies strategy & risk checks "
                f"(Quality {intel['trade_quality']['score']}/100, Risk: APPROVED). "
                f"No order was auto-executed."
            ),
            confidence=signal_dict.get("confidence"),
            setup_quality=intel["trade_quality"]["score"],
            risk_assessment="APPROVED",
            status="ELIGIBLE",
            dedup_key=f"reeval_elig:{user_id}:{sym_u}:{statuses['final_decision']}",
            dedup_ttl=600.0,
            payload={"rejection_id": target_id, "auto_executed": False, "timeframe": timeframe},
        )

    return {
        "symbol": sym_u,
        "timeframe": timeframe,
        "data_source": kline_source,
        "rejection_id": target_id,
        "reevaluation_status": new_status,
        "became_eligible": became_eligible,
        "auto_executed": False,
        "reevaluation_summary": reeval_summary,
        "indicators": indicators,
        "signal": signal_dict,
        "trade_intelligence": intel,
    }


async def run_auto_reevaluation_poll(db, max_per_cycle: int = 8) -> int:
    """Scheduler job: gently re-evaluates oldest PENDING rejections without auto-executing."""
    if db is None:
        return 0
    try:
        rows = await db.trade_rejections.find({"reevaluation_status": "PENDING"}, {"_id": 0}).sort("created_at", -1).limit(50).to_list(50)
    except Exception:
        return 0
    if not rows:
        return 0

    now = datetime.now(tz=timezone.utc)
    seen_pairs = set()
    checked = 0
    for r in rows:
        if checked >= max_per_cycle:
            break
        uid = r.get("user_id")
        sym = r.get("symbol")
        if not uid or not sym or (uid, sym) in seen_pairs:
            continue
        last_chk = r.get("reevaluated_at") or r.get("created_at")
        try:
            dt = datetime.fromisoformat(str(last_chk).replace("Z", "+00:00"))
            if (now - dt).total_seconds() < 180:
                continue
        except Exception:
            pass
        seen_pairs.add((uid, sym))
        try:
            await reevaluate_symbol(
                db,
                user_id=uid,
                symbol=sym,
                timeframe=r.get("timeframe") or "1h",
                prior_rejection_id=r.get("id"),
                notify_if_eligible=True,
            )
            checked += 1
        except Exception as e:
            logger.debug("Auto re-evaluation skipped for %s: %s", sym, e)
    return checked
