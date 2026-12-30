"""Enterprise user settings service — validation, persistence, risk checks, reports, and PDF/CSV export."""
import copy
import csv
import io
import ipaddress
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from services import crypto_vault

TRADING_MODES = ("PAPER", "TESTNET", "LIVE")
ORDER_TYPES = ("MARKET", "LIMIT")
TIMEFRAMES = ("1m", "5m", "15m", "1h", "4h", "1d")
STRATEGIES = ("momentum_trend", "mean_reversion", "breakout_volatility", "adaptive_ai")
AI_MODELS = ("claude", "gemini", "quant_ensemble")


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def default_user_settings(user_id: str) -> Dict[str, Any]:
    now = _now_iso()
    return {
        "user_id": user_id,
        "trading_mode": {
            "mode": "PAPER",
            "ai_auto_enabled": True,
            "manual_trading_enabled": True,
            "default_pair": "BTCUSDT",
            "default_timeframe": "1h",
            "default_order_type": "MARKET",
            "live_confirmed_at": None,
        },
        "risk_management": {
            "max_investment_per_trade_usdt": 100.0,
            "max_daily_investment_usdt": 500.0,
            "max_open_positions": 10,
            "risk_per_trade_pct": 2.0,
            "daily_max_loss_pct": 5.0,
            "weekly_max_loss_pct": 12.0,
            "stop_loss_pct": 2.5,
            "take_profit_pct": 5.0,
            "trailing_stop_enabled": True,
            "trailing_stop_pct": 1.5,
            "max_portfolio_exposure_pct": 100.0,
            "auto_suspend_on_loss_limit": True,
            "emergency_stop_active": False,
            "emergency_stop_at": None,
            "emergency_stop_reason": "",
            "cancel_pending_on_emergency": True,
        },
        "ai_config": {
            "ai_trading_enabled": True,
            "strategy": "adaptive_ai",
            "model_key": "quant_ensemble",
            "technical_analysis_enabled": True,
            "sentiment_analysis_enabled": True,
            "trend_analysis_enabled": True,
            "confidence_threshold": 65,
            "buy_signal_threshold": 68,
            "sell_signal_threshold": 42,
            "auto_execute_enabled": True,
        },
        "notifications": {
            "events": {
                "buy_signal": True,
                "sell_signal": True,
                "order_executed": True,
                "order_failed": True,
                "stop_loss_triggered": True,
                "take_profit_triggered": True,
                "daily_pnl_report": True,
                "api_connection_lost": True,
                "exchange_restored": True,
                "risk_limit_reached": True,
                "insufficient_balance": True,
            },
            "channels": {
                "email": True,
                "telegram": False,
                "browser": True,
            },
            "email_address": "",
            "telegram_bot_token_enc": "",
            "telegram_chat_id": "",
        },
        "security": {
            "security_alerts_enabled": True,
            "ip_whitelist": [],
            "last_password_changed_at": None,
        },
        "advanced": {
            "trading_frequency_sec": 60,
            "max_orders_per_hour": 12,
            "slippage_tolerance_pct": 0.5,
            "maker_fee_pct": 0.1,
            "taker_fee_pct": 0.1,
            "market_orders_enabled": True,
            "limit_orders_enabled": True,
            "order_timeout_sec": 30,
            "auto_reconnect": True,
            "trading_schedule_enabled": False,
            "schedule_start_utc": "00:00",
            "schedule_end_utc": "23:59",
            "maintenance_notifications": True,
        },
        "created_at": now,
        "updated_at": now,
    }


def _deep_merge_defaults(defaults: Dict[str, Any], saved: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(defaults)
    for k, v in (saved or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge_defaults(out[k], v)
        elif v is not None:
            out[k] = v
    return out


async def get_user_settings(db, user_id: str) -> Dict[str, Any]:
    defaults = default_user_settings(user_id)
    doc = await db.user_settings.find_one({"user_id": user_id}, {"_id": 0})
    if not doc:
        return defaults
    return _deep_merge_defaults(defaults, doc)


def sanitize_settings_for_client(settings: Dict[str, Any]) -> Dict[str, Any]:
    """Strip/mask any encrypted credentials before sending settings to frontend."""
    clean = copy.deepcopy(settings)
    notif = clean.get("notifications") or {}
    raw_tok = notif.pop("telegram_bot_token_enc", "")
    notif["telegram_bot_token_configured"] = bool(raw_tok)
    notif["telegram_bot_token_masked"] = crypto_vault.mask_api_key(raw_tok) if raw_tok else None
    clean["notifications"] = notif
    return clean


async def save_settings_section(db, user_id: str, section: str, data: Dict[str, Any]) -> Dict[str, Any]:
    current = await get_user_settings(db, user_id)
    payload = dict(data)
    if section == "risk_management" and "risk_customized" not in payload:
        payload["risk_customized"] = True
    if section == "advanced" and "adv_customized" not in payload:
        payload["adv_customized"] = True
    current[section] = payload
    current["updated_at"] = _now_iso()
    await db.user_settings.update_one(
        {"user_id": user_id},
        {"$set": current},
        upsert=True,
    )
    return current


def validate_ip_whitelist(ips: List[str]) -> List[str]:
    cleaned: List[str] = []
    for raw in ips:
        s = str(raw or "").strip()
        if not s:
            continue
        try:
            if "/" in s:
                ipaddress.ip_network(s, strict=False)
            else:
                ipaddress.ip_address(s)
        except ValueError:
            raise ValueError(f"Invalid IP or CIDR entry: '{s}'")
        if s not in cleaned:
            cleaned.append(s)
    if len(cleaned) > 30:
        raise ValueError("Maximum 30 IP whitelist entries allowed")
    return cleaned


def _within_utc_schedule(start_hhmm: str, end_hhmm: str) -> bool:
    try:
        sh, sm = [int(x) for x in start_hhmm.split(":")]
        eh, em = [int(x) for x in end_hhmm.split(":")]
        now = datetime.now(tz=timezone.utc)
        cur = now.hour * 60 + now.minute
        s_min = sh * 60 + sm
        e_min = eh * 60 + em
        if s_min <= e_min:
            return s_min <= cur <= e_min
        return cur >= s_min or cur <= e_min
    except Exception:
        return True


async def validate_trade_against_user_settings(
    db,
    user_id: str,
    mode: str,
    quote_amount_usdt: float,
    order_type: str = "MARKET",
    open_positions_count: int = 0,
    invested_usdt: float = 0.0,
    allocated_usdt: float = 0.0,
    configured_max_positions: Optional[int] = None,
) -> Tuple[bool, str]:
    """Backend pre-trade guard enforcing Risk Management, Emergency Stop & Advanced limits."""
    settings = await get_user_settings(db, user_id)
    tm = settings.get("trading_mode") or {}
    rm = settings.get("risk_management") or {}
    adv = settings.get("advanced") or {}
    ai_cfg = settings.get("ai_config") or {}

    if rm.get("emergency_stop_active"):
        return False, "Emergency Stop / Kill Switch is active — automated entries halted."
    if not tm.get("ai_auto_enabled", True) or not ai_cfg.get("ai_trading_enabled", True):
        return False, "AI Auto Trading is disabled in Settings."

    # Order type toggle check
    ot = str(order_type or "MARKET").upper()
    if ot == "MARKET" and not adv.get("market_orders_enabled", True):
        return False, "Market orders are disabled in Advanced Settings."
    if ot == "LIMIT" and not adv.get("limit_orders_enabled", True):
        return False, "Limit orders are disabled in Advanced Settings."

    # UTC trading schedule check
    if adv.get("trading_schedule_enabled"):
        if not _within_utc_schedule(
            str(adv.get("schedule_start_utc", "00:00")),
            str(adv.get("schedule_end_utc", "23:59")),
        ):
            return False, (
                f"Outside configured UTC trading schedule "
                f"({adv.get('schedule_start_utc')}–{adv.get('schedule_end_utc')})"
            )

    # Max investment per trade (only enforces when > 0)
    max_per_trade = float(rm.get("max_investment_per_trade_usdt") or 0.0)
    if max_per_trade > 0 and quote_amount_usdt > max_per_trade + 1e-4:
        return False, f"Order (${quote_amount_usdt:.2f}) exceeds max investment per trade (${max_per_trade:.2f})."

    # Max open positions (honor Auto Trader's configured slots unless user explicitly set a stricter cap in Settings)
    max_open = int(rm.get("max_open_positions") or 0)
    if configured_max_positions is not None and int(configured_max_positions) > 0:
        if rm.get("risk_customized") and max_open > 0:
            max_open = min(max_open, int(configured_max_positions))
        else:
            max_open = max(max_open, int(configured_max_positions))
    if max_open > 0 and open_positions_count >= max_open:
        return False, f"Max open positions ({max_open}) reached."

    # Max portfolio exposure %
    max_exp = float(rm.get("max_portfolio_exposure_pct") or 100.0)
    if allocated_usdt > 0 and max_exp < 100.0:
        projected_exp = ((invested_usdt + quote_amount_usdt) / allocated_usdt) * 100.0
        if projected_exp > max_exp + 0.5:
            return False, f"Projected exposure ({projected_exp:.1f}%) exceeds max portfolio exposure ({max_exp:.1f}%)."

    # Recent order checks (max daily investment, max orders/hour, daily/weekly loss %)
    now = datetime.now(tz=timezone.utc)
    today_prefix = now.strftime("%Y-%m-%d")
    hour_ago_iso = (now - timedelta(hours=1)).isoformat()
    week_ago_iso = (now - timedelta(days=7)).isoformat()

    try:
        recent_orders = await db.ai_trader_orders.find(
            {"user_id": user_id, "mode": mode, "side": "BUY", "status": "FILLED"},
            {"_id": 0},
        ).to_list(500)
    except Exception:
        recent_orders = []

    orders_last_hour = sum(1 for o in recent_orders if str(o.get("created_at") or "") >= hour_ago_iso)
    max_per_hr = int(adv.get("max_orders_per_hour") or 0)
    if max_per_hr > 0 and not adv.get("adv_customized") and configured_max_positions:
        max_per_hr = max(max_per_hr, int(configured_max_positions) * 3)
    if max_per_hr > 0 and orders_last_hour >= max_per_hr:
        return False, f"Hourly order limit reached ({orders_last_hour}/{max_per_hr} orders in past hour)."

    daily_invested = sum(
        float(o.get("filled_quote_usdt") or o.get("requested_quote_usdt") or 0.0)
        for o in recent_orders
        if str(o.get("created_at") or "").startswith(today_prefix)
    )
    max_daily_inv = float(rm.get("max_daily_investment_usdt") or 0.0)
    # In PAPER sandbox (when Settings daily cap was left at default), scale daily turnover headroom with allocated budget
    if max_daily_inv > 0 and str(mode).upper() == "PAPER" and not rm.get("risk_customized") and allocated_usdt > 0:
        max_daily_inv = max(max_daily_inv, allocated_usdt * 3.0)
    if max_daily_inv > 0 and (daily_invested + quote_amount_usdt) > max_daily_inv + 1e-4:
        return False, (
            f"Daily investment cap reached (${daily_invested:.2f} used today / "
            f"${max_daily_inv:.2f} max)."
        )

    # Daily & Weekly realized loss % circuit breakers
    if allocated_usdt > 0:
        try:
            closed_pos = await db.ai_trader_positions.find(
                {"user_id": user_id, "mode": mode, "status": "CLOSED"},
                {"_id": 0},
            ).to_list(500)
        except Exception:
            closed_pos = []

        daily_pnl = sum(
            float(p.get("realized_pnl_usdt") or 0.0)
            for p in closed_pos
            if str(p.get("closed_at") or p.get("updated_at") or "").startswith(today_prefix)
        )
        weekly_pnl = sum(
            float(p.get("realized_pnl_usdt") or 0.0)
            for p in closed_pos
            if str(p.get("closed_at") or p.get("updated_at") or "") >= week_ago_iso
        )
        daily_loss_limit = float(rm.get("daily_max_loss_pct") or 0.0)
        weekly_loss_limit = float(rm.get("weekly_max_loss_pct") or 0.0)

        if daily_loss_limit > 0 and daily_pnl < 0 and (abs(daily_pnl) / allocated_usdt * 100.0) >= daily_loss_limit:
            if rm.get("auto_suspend_on_loss_limit", True):
                await db.ai_trader_configs.update_one(
                    {"user_id": user_id},
                    {"$set": {"status": "PAUSED", "updated_at": _now_iso()}},
                )
            return False, f"Daily max loss limit ({daily_loss_limit:.1f}%) hit — trading suspended."

        if weekly_loss_limit > 0 and weekly_pnl < 0 and (abs(weekly_pnl) / allocated_usdt * 100.0) >= weekly_loss_limit:
            if rm.get("auto_suspend_on_loss_limit", True):
                await db.ai_trader_configs.update_one(
                    {"user_id": user_id},
                    {"$set": {"status": "PAUSED", "updated_at": _now_iso()}},
                )
            return False, f"Weekly max loss limit ({weekly_loss_limit:.1f}%) hit — trading suspended."

    return True, "ok"


# ── Trading Performance & Reports ─────────────────────────────────────────────

def _parse_iso_dt(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


async def build_trading_report(
    db,
    user_id: str,
    period: str = "monthly",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> Dict[str, Any]:
    now = datetime.now(tz=timezone.utc)
    p = str(period or "monthly").lower()
    if p == "daily":
        start_dt = now - timedelta(days=1)
        end_dt = now
    elif p == "weekly":
        start_dt = now - timedelta(days=7)
        end_dt = now
    elif p == "custom" and date_from:
        start_dt = _parse_iso_dt(date_from) or (now - timedelta(days=30))
        end_dt = _parse_iso_dt(date_to) or now
        if len(str(date_to or "")) == 10:
            end_dt = end_dt.replace(hour=23, minute=59, second=59)
    else:
        p = "monthly"
        start_dt = now - timedelta(days=30)
        end_dt = now

    positions = await db.ai_trader_positions.find({"user_id": user_id}, {"_id": 0}).to_list(1000)
    orders = await db.ai_trader_orders.find({"user_id": user_id}, {"_id": 0}).to_list(1000)

    def _in_range(ts_str: Optional[str]) -> bool:
        dt = _parse_iso_dt(ts_str)
        if dt is None:
            return True
        return start_dt <= dt <= end_dt

    closed_in_range = [
        pos for pos in positions
        if pos.get("status") == "CLOSED" and _in_range(pos.get("closed_at") or pos.get("updated_at"))
    ]
    orders_in_range = [o for o in orders if _in_range(o.get("created_at"))]

    successful_trades = sum(1 for o in orders_in_range if str(o.get("status")).upper() == "FILLED")
    failed_trades = sum(1 for o in orders_in_range if str(o.get("status")).upper() in ("FAILED", "REJECTED", "CANCELED"))
    total_trades = len(orders_in_range)

    total_profit = 0.0
    total_loss = 0.0
    wins = 0
    strategy_pnl: Dict[str, float] = {}
    rows: List[Dict[str, Any]] = []

    for pos in closed_in_range:
        pnl = float(pos.get("realized_pnl_usdt") or 0.0)
        if pnl >= 0:
            total_profit += pnl
            if pnl > 0:
                wins += 1
        else:
            total_loss += abs(pnl)
        strat = str(pos.get("entry_regime") or "ADAPTIVE").upper()
        strategy_pnl[strat] = strategy_pnl.get(strat, 0.0) + pnl
        rows.append({
            "symbol": pos.get("symbol"),
            "mode": pos.get("mode", "PAPER"),
            "strategy": strat,
            "entry_price": float(pos.get("average_entry_price") or 0.0),
            "exit_price": float(pos.get("close_price") or 0.0),
            "pnl_usdt": round(pnl, 4),
            "fees_usdt": round(float(pos.get("buy_fee_usdt") or 0.0) + float(pos.get("sell_fee_usdt") or 0.0), 4),
            "close_reason": pos.get("close_reason", ""),
            "closed_at": pos.get("closed_at") or pos.get("updated_at"),
        })

    rows.sort(key=lambda r: str(r.get("closed_at") or ""), reverse=True)
    closed_count = len(closed_in_range)
    win_rate = round((wins / closed_count) * 100.0, 2) if closed_count > 0 else 0.0
    net_pnl = round(total_profit - total_loss, 4)

    sorted_strats = sorted(strategy_pnl.items(), key=lambda kv: kv[1], reverse=True)
    best_strategy = {"name": sorted_strats[0][0], "pnl_usdt": round(sorted_strats[0][1], 4)} if sorted_strats else None
    worst_strategy = {"name": sorted_strats[-1][0], "pnl_usdt": round(sorted_strats[-1][1], 4)} if sorted_strats else None

    return {
        "period": p,
        "date_from": start_dt.isoformat(),
        "date_to": end_dt.isoformat(),
        "summary": {
            "total_trades": total_trades,
            "closed_positions": closed_count,
            "successful_trades": successful_trades,
            "failed_trades": failed_trades,
            "win_rate": win_rate,
            "total_profit_usdt": round(total_profit, 4),
            "total_loss_usdt": round(total_loss, 4),
            "net_pnl_usdt": net_pnl,
            "best_strategy": best_strategy,
            "worst_strategy": worst_strategy,
        },
        "strategies": [
            {"strategy": k, "net_pnl_usdt": round(v, 4)} for k, v in sorted_strats
        ],
        "trades": rows[:200],
    }


def render_report_csv(report: Dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    s = report["summary"]
    writer.writerow(["SignalForge Trading Performance Report", report["period"].upper()])
    writer.writerow(["From", report["date_from"], "To", report["date_to"]])
    writer.writerow(["Total Trades", s["total_trades"], "Successful", s["successful_trades"], "Failed", s["failed_trades"]])
    writer.writerow(["Win Rate (%)", s["win_rate"], "Profit (USDT)", s["total_profit_usdt"], "Loss (USDT)", s["total_loss_usdt"], "Net PnL (USDT)", s["net_pnl_usdt"]])
    writer.writerow([])
    writer.writerow(["Closed At", "Symbol", "Mode", "Strategy", "Entry Price", "Exit Price", "PnL (USDT)", "Fees (USDT)", "Reason"])
    for r in report.get("trades") or []:
        writer.writerow([
            r.get("closed_at", ""),
            r.get("symbol", ""),
            r.get("mode", ""),
            r.get("strategy", ""),
            r.get("entry_price", 0),
            r.get("exit_price", 0),
            r.get("pnl_usdt", 0),
            r.get("fees_usdt", 0),
            r.get("close_reason", ""),
        ])
    return buf.getvalue()


def _pdf_escape(text: str) -> str:
    return (
        str(text)
        .encode("latin-1", "replace")
        .decode("latin-1")
        .replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
    )


def render_report_pdf(report: Dict[str, Any], user_email: str = "") -> bytes:
    """Generate a lightweight, valid PDF 1.4 performance report (no external binary deps)."""
    s = report["summary"]
    lines: List[str] = [
        "SignalForge - AI Auto Trading Performance Report",
        f"Account: {user_email or 'Trader'}   |   Period: {report['period'].upper()}",
        f"Range: {report['date_from'][:10]} to {report['date_to'][:10]}",
        "-" * 72,
        f"Total Trades: {s['total_trades']}   Successful: {s['successful_trades']}   Failed: {s['failed_trades']}",
        f"Closed Positions: {s['closed_positions']}   Win Rate: {s['win_rate']}%",
        f"Total Profit: ${s['total_profit_usdt']:.4f}   Total Loss: ${s['total_loss_usdt']:.4f}   Net PnL: ${s['net_pnl_usdt']:.4f}",
        f"Best Strategy: {s['best_strategy']['name'] + ' ($' + str(s['best_strategy']['pnl_usdt']) + ')' if s.get('best_strategy') else 'N/A'}",
        f"Worst Strategy: {s['worst_strategy']['name'] + ' ($' + str(s['worst_strategy']['pnl_usdt']) + ')' if s.get('worst_strategy') else 'N/A'}",
        "-" * 72,
        "Date        Symbol      Mode   Strategy          PnL(USDT)   Fees",
    ]
    for r in (report.get("trades") or [])[:32]:
        dt_s = str(r.get("closed_at") or "")[:10]
        sym = str(r.get("symbol") or "").ljust(10)[:10]
        md_s = str(r.get("mode") or "").ljust(5)[:5]
        st_s = str(r.get("strategy") or "").ljust(16)[:16]
        pnl_s = f"{float(r.get('pnl_usdt') or 0):+.4f}".rjust(10)
        fee_s = f"{float(r.get('fees_usdt') or 0):.4f}".rjust(8)
        lines.append(f"{dt_s}  {sym}  {md_s}  {st_s}  {pnl_s}  {fee_s}")

    content_ops = ["BT", "/F1 10 Tf", "40 760 Td", "15 TL"]
    for idx, line in enumerate(lines):
        esc = _pdf_escape(line)
        if idx == 0:
            content_ops.append(f"/F1 13 Tf ({esc}) Tj /F1 10 Tf")
        else:
            content_ops.append(f"T* ({esc}) Tj")
    content_ops.append("ET")
    stream = "\n".join(content_ops).encode("latin-1", "replace")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Courier >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)


def render_invoice_html(tx: Dict[str, Any], user: Dict[str, Any]) -> str:
    meta = tx.get("metadata") or {}
    inv_no = f"SF-{str(tx.get('id') or tx.get('session_id') or '')[:10].upper()}"
    amount = tx.get("amount") or 0
    currency = (tx.get("currency") or "INR").upper()
    sym = "₹" if currency == "INR" else "$"
    created = str(tx.get("created_at") or "")[:19].replace("T", " ")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Invoice {inv_no}</title>
<style>
body{{font-family:system-ui,-apple-system,sans-serif;background:#0b0f14;color:#e6edf3;padding:40px;margin:0}}
.card{{max-width:680px;margin:0 auto;background:#111820;border:1px solid #24303e;border-radius:12px;padding:32px}}
.row{{display:flex;justify-content:space-between;margin:10px 0}}
.muted{{color:#8b98a8;font-size:13px}}
.badge{{background:#06b6d422;color:#22d3ee;border:1px solid #22d3ee55;padding:3px 10px;border-radius:999px;font-size:12px}}
table{{width:100%;border-collapse:collapse;margin-top:24px}}
th,td{{padding:12px;border-bottom:1px solid #24303e;text-align:left;font-size:14px}}
.total{{font-size:20px;font-weight:700;color:#22d3ee}}
</style></head><body><div class="card">
<div class="row"><div><h1 style="margin:0;font-size:22px">SignalForge Invoice</h1><div class="muted">{inv_no}</div></div>
<div><span class="badge">{str(tx.get('payment_status') or tx.get('status') or 'RECORDED').upper()}</span></div></div>
<hr style="border:none;border-top:1px solid #24303e;margin:20px 0">
<div class="row"><div><div class="muted">Billed To</div><div>{user.get('name') or 'Trader'}</div><div class="muted">{user.get('email') or ''}</div></div>
<div style="text-align:right"><div class="muted">Date (UTC)</div><div>{created}</div><div class="muted">Gateway: {meta.get('gateway', 'STRIPE')}</div></div></div>
<table><thead><tr><th>Description</th><th>Reference</th><th style="text-align:right">Amount</th></tr></thead>
<tbody><tr><td>{meta.get('purpose', 'Payment').replace('_', ' ').title()}{(' — ' + str(tx.get('plan_id')).upper()) if tx.get('plan_id') else ''}</td>
<td class="muted">{tx.get('session_id') or meta.get('payment_id') or '—'}</td>
<td style="text-align:right">{sym}{float(amount):,.2f} {currency}</td></tr></tbody></table>
<div class="row" style="margin-top:24px"><div class="muted">USDT Credited: {meta.get('usdt_credited') or '—'}</div>
<div class="total">Total: {sym}{float(amount):,.2f} {currency}</div></div>
</div></body></html>"""
