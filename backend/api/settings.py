"""Enterprise Settings Dashboard API (`/api/settings/*`).

Retains 100% compatibility with legacy Binance Testnet & Live Spot endpoints
while adding encrypted multi-exchange credentials, Trading Mode, Risk Management,
AI Configuration, Notifications, Security/IP Whitelist, Advanced Trading Controls,
Emergency Stop / Kill Switch, and Performance Reports (CSV/PDF export).
"""
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from services import crypto_vault, exchange_adapters, user_settings_service as uss
from services.auth import current_user
from services.binance_client import BINANCE_SPOT_BASE, BINANCE_TESTNET_BASE
from services.notifications import make_notification

router = APIRouter(prefix="/settings", tags=["settings"])


def _db():
    from server import db as _database
    return _database


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


# ── Legacy Binance Models & Helpers (encrypted at rest, backward compatible) ──

class BinanceKeysRequest(BaseModel):
    api_key: str
    api_secret: str
    enabled: bool = False


class BinanceTestnetKeys(BinanceKeysRequest):
    pass


async def _get_exchange_status(user_id: str, exchange: str) -> Dict[str, Any]:
    doc = await _db().exchange_settings.find_one(
        {"user_id": user_id, "exchange": exchange}, {"_id": 0}
    )
    if not doc:
        return {"configured": False, "enabled": False, "api_key_masked": None, "encrypted": False}
    raw_key = doc.get("api_key", "")
    return {
        "configured": True,
        "enabled": bool(doc.get("enabled", False)),
        "api_key_masked": crypto_vault.mask_api_key(raw_key),
        "encrypted": crypto_vault.is_encrypted(raw_key),
        "updated_at": doc.get("updated_at"),
    }


async def _save_exchange_keys(user_id: str, exchange: str, req: BinanceKeysRequest) -> Dict[str, Any]:
    plain_key = req.api_key.strip()
    plain_secret = req.api_secret.strip()
    if not plain_key or not plain_secret:
        raise HTTPException(status_code=400, detail="API key and secret are required")
    enc_key = crypto_vault.encrypt_secret(plain_key)
    enc_secret = crypto_vault.encrypt_secret(plain_secret)
    doc = {
        "user_id": user_id,
        "exchange": exchange,
        "api_key": enc_key,
        "api_secret": enc_secret,
        "enabled": bool(req.enabled),
        "updated_at": _now_iso(),
    }
    await _db().exchange_settings.update_one(
        {"user_id": user_id, "exchange": exchange},
        {"$set": doc},
        upsert=True,
    )
    return {
        "configured": True,
        "enabled": bool(req.enabled),
        "api_key_masked": crypto_vault.mask_api_key(plain_key),
        "encrypted": True,
    }


async def _test_exchange_keys(user_id: str, exchange: str, base_url: str) -> Dict[str, Any]:
    doc = await _db().exchange_settings.find_one(
        {"user_id": user_id, "exchange": exchange}, {"_id": 0}
    )
    if not doc:
        raise HTTPException(status_code=400, detail=f"No {exchange} keys configured")
    plain_key = crypto_vault.decrypt_secret(doc.get("api_key", ""))
    plain_secret = crypto_vault.decrypt_secret(doc.get("api_secret", ""))
    adapter_name = "binance_spot" if exchange in ("binance_live", "binance_spot") else exchange
    res = await exchange_adapters.test_exchange_credentials(adapter_name, plain_key, plain_secret)
    return res


@router.get("/exchange/binance-testnet")
async def get_binance_testnet(user: Dict[str, Any] = Depends(current_user)):
    return await _get_exchange_status(user["id"], "binance_testnet")


@router.post("/exchange/binance-testnet")
async def save_binance_testnet(req: BinanceTestnetKeys, user: Dict[str, Any] = Depends(current_user)):
    return await _save_exchange_keys(user["id"], "binance_testnet", req)


@router.delete("/exchange/binance-testnet")
async def delete_binance_testnet(user: Dict[str, Any] = Depends(current_user)):
    await _db().exchange_settings.delete_one(
        {"user_id": user["id"], "exchange": "binance_testnet"}
    )
    return {"configured": False, "enabled": False}


@router.post("/exchange/binance-testnet/test")
async def test_binance_testnet(user: Dict[str, Any] = Depends(current_user)):
    return await _test_exchange_keys(user["id"], "binance_testnet", BINANCE_TESTNET_BASE)


@router.get("/exchange/binance-live")
async def get_binance_live(user: Dict[str, Any] = Depends(current_user)):
    return await _get_exchange_status(user["id"], "binance_live")


@router.post("/exchange/binance-live")
async def save_binance_live(req: BinanceKeysRequest, user: Dict[str, Any] = Depends(current_user)):
    return await _save_exchange_keys(user["id"], "binance_live", req)


@router.delete("/exchange/binance-live")
async def delete_binance_live(user: Dict[str, Any] = Depends(current_user)):
    await _db().exchange_settings.delete_one(
        {"user_id": user["id"], "exchange": "binance_live"}
    )
    return {"configured": False, "enabled": False}


@router.post("/exchange/binance-live/test")
async def test_binance_live(user: Dict[str, Any] = Depends(current_user)):
    return await _test_exchange_keys(user["id"], "binance_live", BINANCE_SPOT_BASE)


# ── Enterprise Multi-Exchange API Key Management ──────────────────────────────

def _serialize_exchange_key(doc: Dict[str, Any]) -> Dict[str, Any]:
    ex = str(doc.get("exchange", "")).lower()
    meta = exchange_adapters.SUPPORTED_EXCHANGES.get(ex, {"name": ex, "short": ex, "category": "spot"})
    perms = doc.get("permissions") or {}
    return {
        "id": doc.get("id"),
        "exchange": ex,
        "exchange_name": meta["name"],
        "category": meta.get("category", "spot"),
        "label": doc.get("label") or meta["name"],
        "api_key_masked": crypto_vault.mask_api_key(doc.get("api_key_enc", "")),
        "has_passphrase": bool(doc.get("passphrase_enc")),
        "encrypted": crypto_vault.is_encrypted(doc.get("api_key_enc", "")),
        "enabled": bool(doc.get("enabled", True)),
        "is_default": bool(doc.get("is_default", False)),
        "withdrawals_disabled": bool(doc.get("withdrawals_disabled", True)),
        "ip_whitelist": doc.get("ip_whitelist") or [],
        "expires_at": doc.get("expires_at"),
        "expiry_alert": exchange_adapters.compute_expiry_alert(doc.get("expires_at")),
        "last_test_status": doc.get("last_test_status") or "untested",
        "last_test_error": doc.get("last_test_error"),
        "last_test_at": doc.get("last_test_at"),
        "permissions": perms,
        "created_at": doc.get("created_at"),
        "updated_at": doc.get("updated_at"),
    }


async def _sync_legacy_binance_slot(db, user_id: str, exchange: str) -> None:
    """Keep legacy `exchange_settings` synced with the default encrypted Binance key."""
    if exchange not in ("binance_spot", "binance_testnet"):
        return
    legacy_name = "binance_live" if exchange == "binance_spot" else "binance_testnet"
    keys = await db.exchange_api_keys.find(
        {"user_id": user_id, "exchange": exchange}, {"_id": 0}
    ).to_list(20)
    chosen = next((k for k in keys if k.get("is_default")), None) or (keys[0] if keys else None)
    if not chosen:
        await db.exchange_settings.delete_one({"user_id": user_id, "exchange": legacy_name})
        return
    await db.exchange_settings.update_one(
        {"user_id": user_id, "exchange": legacy_name},
        {"$set": {
            "user_id": user_id,
            "exchange": legacy_name,
            "api_key": chosen.get("api_key_enc", ""),
            "api_secret": chosen.get("api_secret_enc", ""),
            "enabled": bool(chosen.get("enabled", False)),
            "updated_at": _now_iso(),
        }},
        upsert=True,
    )


class CreateExchangeKeyRequest(BaseModel):
    exchange: str
    label: str = Field(..., min_length=1, max_length=60)
    api_key: str = Field(..., min_length=6)
    api_secret: str = Field(..., min_length=6)
    passphrase: Optional[str] = ""
    enabled: bool = True
    is_default: bool = False
    withdrawals_disabled: bool = True
    expires_at: Optional[str] = None
    ip_whitelist: List[str] = Field(default_factory=list)


class PatchExchangeKeyRequest(BaseModel):
    label: Optional[str] = None
    enabled: Optional[bool] = None
    expires_at: Optional[str] = None
    withdrawals_disabled: Optional[bool] = None
    ip_whitelist: Optional[List[str]] = None


@router.get("/exchanges")
async def list_exchange_keys(user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    rows = await db.exchange_api_keys.find(
        {"user_id": user["id"]}, {"_id": 0}
    ).to_list(100)
    serialized = [_serialize_exchange_key(r) for r in rows]
    return {
        "status": "ok",
        "supported": list(exchange_adapters.SUPPORTED_EXCHANGES.values()),
        "keys": serialized,
    }


@router.post("/exchanges")
async def add_exchange_key(
    req: CreateExchangeKeyRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    ex = req.exchange.strip().lower()
    if ex not in exchange_adapters.SUPPORTED_EXCHANGES:
        raise HTTPException(status_code=400, detail=f"Unsupported exchange '{ex}'")
    if not req.withdrawals_disabled:
        raise HTTPException(
            status_code=400,
            detail="Withdrawal permissions MUST be disabled for API keys connected to SignalForge.",
        )
    if exchange_adapters.SUPPORTED_EXCHANGES[ex]["requires_passphrase"] and not (req.passphrase or "").strip():
        raise HTTPException(status_code=400, detail=f"{exchange_adapters.SUPPORTED_EXCHANGES[ex]['name']} requires an API passphrase.")
    try:
        ip_list = uss.validate_ip_whitelist(req.ip_whitelist)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    db = _db()
    existing = await db.exchange_api_keys.find(
        {"user_id": user["id"], "exchange": ex}, {"_id": 0}
    ).to_list(50)
    make_default = bool(req.is_default or len(existing) == 0)
    if make_default and existing:
        await db.exchange_api_keys.update_many(
            {"user_id": user["id"], "exchange": ex}, {"$set": {"is_default": False}}
        )

    now = _now_iso()
    doc = {
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "exchange": ex,
        "label": req.label.strip(),
        "api_key_enc": crypto_vault.encrypt_secret(req.api_key.strip()),
        "api_secret_enc": crypto_vault.encrypt_secret(req.api_secret.strip()),
        "passphrase_enc": crypto_vault.encrypt_secret((req.passphrase or "").strip()),
        "enabled": bool(req.enabled),
        "is_default": make_default,
        "withdrawals_disabled": True,
        "ip_whitelist": ip_list,
        "expires_at": (req.expires_at or "").strip() or None,
        "last_test_status": "untested",
        "last_test_error": None,
        "last_test_at": None,
        "permissions": {},
        "created_at": now,
        "updated_at": now,
    }
    await db.exchange_api_keys.insert_one(dict(doc))
    await _sync_legacy_binance_slot(db, user["id"], ex)
    return {"status": "ok", "key": _serialize_exchange_key(doc)}


@router.patch("/exchanges/{key_id}")
async def update_exchange_key(
    key_id: str,
    req: PatchExchangeKeyRequest,
    user: Dict[str, Any] = Depends(current_user),
):
    db = _db()
    doc = await db.exchange_api_keys.find_one({"id": key_id, "user_id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="API key not found")
    patch: Dict[str, Any] = {"updated_at": _now_iso()}
    if req.label is not None and req.label.strip():
        patch["label"] = req.label.strip()[:60]
    if req.enabled is not None:
        patch["enabled"] = bool(req.enabled)
    if req.expires_at is not None:
        patch["expires_at"] = req.expires_at.strip() or None
    if req.ip_whitelist is not None:
        try:
            patch["ip_whitelist"] = uss.validate_ip_whitelist(req.ip_whitelist)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    await db.exchange_api_keys.update_one({"id": key_id, "user_id": user["id"]}, {"$set": patch})
    doc.update(patch)
    await _sync_legacy_binance_slot(db, user["id"], doc["exchange"])
    return {"status": "ok", "key": _serialize_exchange_key(doc)}


@router.post("/exchanges/{key_id}/default")
async def set_default_exchange_key(key_id: str, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    doc = await db.exchange_api_keys.find_one({"id": key_id, "user_id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="API key not found")
    await db.exchange_api_keys.update_many(
        {"user_id": user["id"]}, {"$set": {"is_global_default": False}}
    )
    await db.exchange_api_keys.update_many(
        {"user_id": user["id"], "exchange": doc["exchange"]}, {"$set": {"is_default": False}}
    )
    await db.exchange_api_keys.update_one(
        {"id": key_id, "user_id": user["id"]},
        {"$set": {"is_default": True, "is_global_default": True, "updated_at": _now_iso()}},
    )
    await _sync_legacy_binance_slot(db, user["id"], doc["exchange"])
    doc["is_default"] = True
    return {"status": "ok", "key": _serialize_exchange_key(doc)}


@router.post("/exchanges/{key_id}/test")
async def test_saved_exchange_key(key_id: str, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    doc = await db.exchange_api_keys.find_one({"id": key_id, "user_id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="API key not found")
    plain_key = crypto_vault.decrypt_secret(doc.get("api_key_enc", ""))
    plain_secret = crypto_vault.decrypt_secret(doc.get("api_secret_enc", ""))
    plain_pp = crypto_vault.decrypt_secret(doc.get("passphrase_enc", ""))
    res = await exchange_adapters.test_exchange_credentials(
        doc["exchange"], plain_key, plain_secret, passphrase=plain_pp
    )
    perms = res.get("permissions") or {}
    withdrawals_enabled = perms.get("withdrawals_enabled") is True
    patch = {
        "last_test_status": res.get("status", "error"),
        "last_test_error": res.get("error"),
        "last_test_at": res.get("checked_at") or _now_iso(),
        "permissions": perms,
        "updated_at": _now_iso(),
    }
    if withdrawals_enabled:
        patch["enabled"] = False
        patch["withdrawals_disabled"] = False
        res["warning"] = "Withdrawals permission detected! Key disabled automatically for safety."
    await db.exchange_api_keys.update_one({"id": key_id, "user_id": user["id"]}, {"$set": patch})
    doc.update(patch)
    await _sync_legacy_binance_slot(db, user["id"], doc["exchange"])
    return {"result": res, "key": _serialize_exchange_key(doc)}


@router.delete("/exchanges/{key_id}")
async def delete_saved_exchange_key(key_id: str, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    doc = await db.exchange_api_keys.find_one({"id": key_id, "user_id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="API key not found")
    await db.exchange_api_keys.delete_one({"id": key_id, "user_id": user["id"]})
    await _sync_legacy_binance_slot(db, user["id"], doc["exchange"])
    return {"status": "ok", "deleted_id": key_id}


# ── Unified Enterprise Settings Dashboard ─────────────────────────────────────

@router.get("/dashboard")
async def get_settings_dashboard(user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    uid = user["id"]
    raw_settings = await uss.get_user_settings(db, uid)
    clean_settings = uss.sanitize_settings_for_client(raw_settings)

    # AI Trader live status & open positions summary
    trader_cfg = await db.ai_trader_configs.find_one({"user_id": uid}, {"_id": 0}) or {}
    open_positions = await db.ai_trader_positions.find(
        {"user_id": uid, "status": "OPEN"}, {"_id": 0}
    ).to_list(100)
    active_open = [p for p in open_positions if float(p.get("quantity", 0)) > 1e-8]
    pending_orders = await db.ai_trader_orders.find(
        {"user_id": uid, "status": "PENDING"}, {"_id": 0}
    ).to_list(100)
    ex_keys = await db.exchange_api_keys.find({"user_id": uid}, {"_id": 0}).to_list(100)

    # Count active sessions
    sessions = await db.user_sessions.find({"user_id": uid}, {"_id": 0}).to_list(100)
    active_sessions_count = sum(1 for s in sessions if not s.get("revoked"))

    return {
        "status": "ok",
        "settings": clean_settings,
        "exchanges": {
            "supported": list(exchange_adapters.SUPPORTED_EXCHANGES.values()),
            "keys": [_serialize_exchange_key(k) for k in ex_keys],
        },
        "ai_status": {
            "trader_status": trader_cfg.get("status", "STOPPED"),
            "execution_mode": trader_cfg.get("execution_mode", "PAPER"),
            "last_cycle_at": trader_cfg.get("last_cycle_at"),
            "last_cycle_summary": trader_cfg.get("last_cycle_summary"),
            "open_positions_count": len(active_open),
            "pending_orders_count": len(pending_orders),
        },
        "security_summary": {
            "active_sessions": active_sessions_count,
            "encryption": "Fernet AES-128-CBC + HMAC-SHA256",
        },
    }


# ── Trading Mode Configuration ────────────────────────────────────────────────

class TradingModeRequest(BaseModel):
    mode: str = Field(..., description="PAPER | TESTNET | LIVE")
    ai_auto_enabled: bool = True
    manual_trading_enabled: bool = True
    default_pair: str = "BTCUSDT"
    default_timeframe: str = "1h"
    default_order_type: str = "MARKET"
    live_confirmation: Optional[str] = ""


@router.put("/trading-mode")
async def save_trading_mode(req: TradingModeRequest, user: Dict[str, Any] = Depends(current_user)):
    mode = req.mode.strip().upper()
    if mode not in uss.TRADING_MODES:
        raise HTTPException(status_code=400, detail="mode must be PAPER, TESTNET, or LIVE")
    tf = req.default_timeframe.strip().lower()
    if tf not in uss.TIMEFRAMES:
        raise HTTPException(status_code=400, detail=f"default_timeframe must be one of {uss.TIMEFRAMES}")
    ot = req.default_order_type.strip().upper()
    if ot not in uss.ORDER_TYPES:
        raise HTTPException(status_code=400, detail="default_order_type must be MARKET or LIMIT")

    live_confirmed_at = None
    if mode == "LIVE":
        if (req.live_confirmation or "").strip().upper() != "ENABLE LIVE TRADING":
            raise HTTPException(
                status_code=400,
                detail='Type "ENABLE LIVE TRADING" to confirm Live Trading Mode activation.',
            )
        live_confirmed_at = _now_iso()

    db = _db()
    section_data = {
        "mode": mode,
        "ai_auto_enabled": bool(req.ai_auto_enabled),
        "manual_trading_enabled": bool(req.manual_trading_enabled),
        "default_pair": req.default_pair.strip().upper().replace("/", ""),
        "default_timeframe": tf,
        "default_order_type": ot,
        "live_confirmed_at": live_confirmed_at,
    }
    saved = await uss.save_settings_section(db, user["id"], "trading_mode", section_data)

    # Sync with AI Trading Engine config cleanly
    exec_mode = "PAPER" if mode == "PAPER" else "LIVE"
    venue = "binance_live" if mode == "LIVE" else "binance_testnet"
    await db.ai_trader_configs.update_one(
        {"user_id": user["id"]},
        {"$set": {"execution_mode": exec_mode, "exchange_venue": venue, "updated_at": _now_iso()}},
    )
    return {"status": "ok", "trading_mode": saved["trading_mode"]}


# ── Risk Management ───────────────────────────────────────────────────────────

class RiskSettingsRequest(BaseModel):
    max_investment_per_trade_usdt: float = Field(..., ge=1, le=1_000_000)
    max_daily_investment_usdt: float = Field(..., ge=1, le=5_000_000)
    max_open_positions: int = Field(..., ge=1, le=50)
    risk_per_trade_pct: float = Field(..., ge=0.1, le=50)
    daily_max_loss_pct: float = Field(..., ge=0.5, le=100)
    weekly_max_loss_pct: float = Field(..., ge=0.5, le=100)
    stop_loss_pct: float = Field(..., ge=0.5, le=50)
    take_profit_pct: float = Field(..., ge=0.5, le=500)
    trailing_stop_enabled: bool = True
    trailing_stop_pct: float = Field(..., ge=0, le=30)
    max_portfolio_exposure_pct: float = Field(..., ge=5, le=100)
    auto_suspend_on_loss_limit: bool = True
    cancel_pending_on_emergency: bool = True


@router.put("/risk")
async def save_risk_settings(req: RiskSettingsRequest, user: Dict[str, Any] = Depends(current_user)):
    if req.max_investment_per_trade_usdt > req.max_daily_investment_usdt:
        raise HTTPException(
            status_code=400,
            detail="Max investment per trade cannot exceed max daily investment.",
        )
    db = _db()
    cur = await uss.get_user_settings(db, user["id"])
    rm = cur["risk_management"]
    rm.update(req.model_dump())
    saved = await uss.save_settings_section(db, user["id"], "risk_management", rm)

    # Sync shared guardrails with AI Trading Engine
    await db.ai_trader_configs.update_one(
        {"user_id": user["id"]},
        {"$set": {
            "stop_loss_pct": round(req.stop_loss_pct, 2),
            "take_profit_pct": round(req.take_profit_pct, 2),
            "trailing_stop_pct": round(req.trailing_stop_pct if req.trailing_stop_enabled else 0.0, 2),
            "max_open_positions": min(20, int(req.max_open_positions)),
            "updated_at": _now_iso(),
        }},
    )
    return {"status": "ok", "risk_management": saved["risk_management"]}


@router.post("/risk/reset")
async def reset_risk_settings(user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    cur = await uss.get_user_settings(db, user["id"])
    defaults = uss.default_user_settings(user["id"])["risk_management"]
    # Preserve emergency stop state during reset
    defaults["emergency_stop_active"] = cur["risk_management"].get("emergency_stop_active", False)
    defaults["emergency_stop_at"] = cur["risk_management"].get("emergency_stop_at")
    defaults["emergency_stop_reason"] = cur["risk_management"].get("emergency_stop_reason", "")
    defaults["risk_customized"] = False
    saved = await uss.save_settings_section(db, user["id"], "risk_management", defaults)
    return {"status": "ok", "risk_management": saved["risk_management"]}


# ── AI Trading Configuration ──────────────────────────────────────────────────

class AIConfigRequest(BaseModel):
    ai_trading_enabled: bool = True
    strategy: str = "adaptive_ai"
    model_key: str = "quant_ensemble"
    technical_analysis_enabled: bool = True
    sentiment_analysis_enabled: bool = True
    trend_analysis_enabled: bool = True
    confidence_threshold: int = Field(..., ge=30, le=95)
    buy_signal_threshold: int = Field(..., ge=40, le=95)
    sell_signal_threshold: int = Field(..., ge=5, le=70)
    auto_execute_enabled: bool = True


@router.put("/ai-config")
async def save_ai_config(req: AIConfigRequest, user: Dict[str, Any] = Depends(current_user)):
    if req.strategy not in uss.STRATEGIES:
        raise HTTPException(status_code=400, detail=f"strategy must be one of {uss.STRATEGIES}")
    if req.model_key not in uss.AI_MODELS:
        raise HTTPException(status_code=400, detail=f"model_key must be one of {uss.AI_MODELS}")
    db = _db()
    saved = await uss.save_settings_section(db, user["id"], "ai_config", req.model_dump())
    await db.ai_trader_configs.update_one(
        {"user_id": user["id"]},
        {"$set": {
            "min_entry_score": max(40, min(95, int(req.buy_signal_threshold))),
            "use_trade_intelligence": bool(req.technical_analysis_enabled),
            "use_llm_signals": req.model_key in ("claude", "gemini"),
            "updated_at": _now_iso(),
        }},
    )
    return {"status": "ok", "ai_config": saved["ai_config"]}


# ── Notifications & Alerts ────────────────────────────────────────────────────

class NotificationSettingsRequest(BaseModel):
    events: Dict[str, bool]
    channels: Dict[str, bool]
    email_address: Optional[str] = ""
    telegram_bot_token: Optional[str] = ""
    telegram_chat_id: Optional[str] = ""


@router.put("/notifications")
async def save_notifications(req: NotificationSettingsRequest, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    cur = await uss.get_user_settings(db, user["id"])
    existing_tok = (cur.get("notifications") or {}).get("telegram_bot_token_enc", "")
    new_tok_enc = existing_tok
    if req.telegram_bot_token and req.telegram_bot_token.strip():
        new_tok_enc = crypto_vault.encrypt_secret(req.telegram_bot_token.strip())
    data = {
        "events": {k: bool(v) for k, v in req.events.items()},
        "channels": {k: bool(v) for k, v in req.channels.items()},
        "email_address": (req.email_address or "").strip(),
        "telegram_bot_token_enc": new_tok_enc,
        "telegram_chat_id": (req.telegram_chat_id or "").strip(),
    }
    saved = await uss.save_settings_section(db, user["id"], "notifications", data)
    return {"status": "ok", "notifications": uss.sanitize_settings_for_client(saved)["notifications"]}


@router.post("/notifications/test")
async def send_test_notification(user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    cur = await uss.get_user_settings(db, user["id"])
    notif_cfg = cur.get("notifications") or {}
    channels_tested = ["in_app"]
    telegram_status = None

    await db.notifications.insert_one(dict(make_notification(
        user_id=user["id"],
        kind="system",
        title="SignalForge Test Alert",
        body="Your Settings notification configuration is active and delivering alerts.",
    )))

    if (notif_cfg.get("channels") or {}).get("telegram"):
        tok = crypto_vault.decrypt_secret(notif_cfg.get("telegram_bot_token_enc", ""))
        chat_id = notif_cfg.get("telegram_chat_id", "")
        if tok and chat_id:
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    r = await client.post(
                        f"https://api.telegram.org/bot{tok}/sendMessage",
                        json={"chat_id": chat_id, "text": "SignalForge: Test alert delivered successfully."},
                    )
                    telegram_status = "sent" if r.status_code == 200 else f"http_{r.status_code}"
                    channels_tested.append("telegram")
            except Exception as e:
                telegram_status = f"error: {e}"
        else:
            telegram_status = "missing_credentials"

    return {"status": "ok", "channels_tested": channels_tested, "telegram_status": telegram_status}


# ── Security & Privacy ────────────────────────────────────────────────────────

class SecuritySettingsRequest(BaseModel):
    security_alerts_enabled: bool = True
    ip_whitelist: List[str] = Field(default_factory=list)


@router.put("/security")
async def save_security_settings(req: SecuritySettingsRequest, user: Dict[str, Any] = Depends(current_user)):
    try:
        ips = uss.validate_ip_whitelist(req.ip_whitelist)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    db = _db()
    cur = await uss.get_user_settings(db, user["id"])
    sec = cur.get("security") or {}
    sec["security_alerts_enabled"] = bool(req.security_alerts_enabled)
    sec["ip_whitelist"] = ips
    saved = await uss.save_settings_section(db, user["id"], "security", sec)
    return {"status": "ok", "security": saved["security"]}


# ── Advanced Trading Settings ─────────────────────────────────────────────────

class AdvancedSettingsRequest(BaseModel):
    trading_frequency_sec: int = Field(..., ge=15, le=3600)
    max_orders_per_hour: int = Field(..., ge=1, le=200)
    slippage_tolerance_pct: float = Field(..., ge=0.05, le=10.0)
    maker_fee_pct: float = Field(..., ge=0.0, le=2.0)
    taker_fee_pct: float = Field(..., ge=0.0, le=2.0)
    market_orders_enabled: bool = True
    limit_orders_enabled: bool = True
    order_timeout_sec: int = Field(..., ge=5, le=300)
    auto_reconnect: bool = True
    trading_schedule_enabled: bool = False
    schedule_start_utc: str = "00:00"
    schedule_end_utc: str = "23:59"
    maintenance_notifications: bool = True


@router.put("/advanced")
async def save_advanced_settings(req: AdvancedSettingsRequest, user: Dict[str, Any] = Depends(current_user)):
    if not req.market_orders_enabled and not req.limit_orders_enabled:
        raise HTTPException(status_code=400, detail="At least one order type (Market or Limit) must stay enabled.")
    db = _db()
    saved = await uss.save_settings_section(db, user["id"], "advanced", req.model_dump())
    await db.ai_trader_configs.update_one(
        {"user_id": user["id"]},
        {"$set": {"scan_interval_seconds": int(req.trading_frequency_sec), "updated_at": _now_iso()}},
    )
    return {"status": "ok", "advanced": saved["advanced"]}


# ── Emergency Stop / Kill Switch ──────────────────────────────────────────────

class EmergencyStopRequest(BaseModel):
    reason: Optional[str] = "Manual Emergency Stop activated by user"
    cancel_pending_orders: bool = True
    close_open_positions: bool = False


@router.post("/emergency-stop")
async def trigger_emergency_stop(req: EmergencyStopRequest, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    uid = user["id"]
    now = _now_iso()
    cur = await uss.get_user_settings(db, uid)
    rm = cur["risk_management"]
    rm["emergency_stop_active"] = True
    rm["emergency_stop_at"] = now
    rm["emergency_stop_reason"] = (req.reason or "Manual Emergency Stop")[:240]
    await uss.save_settings_section(db, uid, "risk_management", rm)

    # Stop AI Auto Trader immediately
    await db.ai_trader_configs.update_one(
        {"user_id": uid}, {"$set": {"status": "STOPPED", "updated_at": now}}
    )

    canceled_pending = 0
    if req.cancel_pending_orders:
        pending = await db.ai_trader_orders.find(
            {"user_id": uid, "status": "PENDING"}, {"_id": 0}
        ).to_list(200)
        for o in pending:
            await db.ai_trader_orders.update_one(
                {"id": o["id"], "user_id": uid},
                {"$set": {"status": "CANCELED", "error": "Canceled by Emergency Stop", "updated_at": now}},
            )
            canceled_pending += 1

    open_positions = await db.ai_trader_positions.find(
        {"user_id": uid, "status": "OPEN"}, {"_id": 0}
    ).to_list(100)
    active_open = [p for p in open_positions if float(p.get("quantity", 0)) > 1e-8]

    closed_symbols: List[str] = []
    if req.close_open_positions and active_open:
        from services import ai_trading_engine as engine
        for p in active_open:
            try:
                await engine.close_position_manual(db, uid, p["symbol"], mode=p.get("mode", "PAPER"))
                closed_symbols.append(p["symbol"])
            except Exception:
                pass
        remaining = await db.ai_trader_positions.find({"user_id": uid, "status": "OPEN"}, {"_id": 0}).to_list(100)
        active_open = [p for p in remaining if float(p.get("quantity", 0)) > 1e-8]

    await db.notifications.insert_one(dict(make_notification(
        user_id=uid,
        kind="system",
        title="EMERGENCY STOP ACTIVATED",
        body=(
            f"All new AI orders halted. Pending canceled: {canceled_pending}. "
            f"Open positions remaining: {len(active_open)}."
        ),
    )))

    return {
        "status": "ok",
        "emergency_stop_active": True,
        "activated_at": now,
        "canceled_pending_orders": canceled_pending,
        "closed_positions": closed_symbols,
        "open_positions": [
            {
                "symbol": p.get("symbol"),
                "mode": p.get("mode", "PAPER"),
                "quantity": p.get("quantity"),
                "average_entry_price": p.get("average_entry_price"),
                "total_invested_usdt": p.get("total_invested_usdt"),
            }
            for p in active_open
        ],
    }


@router.post("/emergency-stop/resume")
async def resume_from_emergency_stop(user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    uid = user["id"]
    cur = await uss.get_user_settings(db, uid)
    rm = cur["risk_management"]
    rm["emergency_stop_active"] = False
    rm["emergency_stop_at"] = None
    rm["emergency_stop_reason"] = ""
    await uss.save_settings_section(db, uid, "risk_management", rm)
    return {"status": "ok", "emergency_stop_active": False}


# ── Trading Performance & Reports (JSON / CSV / PDF) ──────────────────────────

@router.get("/reports")
async def get_trading_reports(
    period: str = "monthly",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    user: Dict[str, Any] = Depends(current_user),
):
    report = await uss.build_trading_report(_db(), user["id"], period=period, date_from=date_from, date_to=date_to)
    return {"status": "ok", **report}


@router.get("/reports/export")
async def export_trading_report(
    format: str = "csv",
    period: str = "monthly",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    user: Dict[str, Any] = Depends(current_user),
):
    report = await uss.build_trading_report(_db(), user["id"], period=period, date_from=date_from, date_to=date_to)
    fmt = format.strip().lower()
    if fmt == "pdf":
        pdf_bytes = uss.render_report_pdf(report, user_email=user.get("email", ""))
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="signalforge-report-{period}.pdf"'},
        )
    csv_text = uss.render_report_csv(report)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="signalforge-report-{period}.csv"'},
    )
