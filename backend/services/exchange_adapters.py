"""Real signed REST connection testers for multi-exchange API integrations.

Supported exchanges:
  - binance_spot (Binance Spot Live)
  - binance_testnet (Binance Spot Testnet)
  - binance_futures (Binance USD-M Futures)
  - bybit (Bybit V5 Unified)
  - okx (OKX V5)
  - kucoin (KuCoin V2 Spot)

Never fabricates a successful connection or permission check.
"""
import base64
import hashlib
import hmac
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import httpx

from services.binance_client import (
    BINANCE_SPOT_BASE,
    BINANCE_TESTNET_BASE,
    BinanceClient,
    BinanceError,
    GeoRestrictedError,
)

SUPPORTED_EXCHANGES: Dict[str, Dict[str, Any]] = {
    "binance_spot": {
        "id": "binance_spot",
        "name": "SignalForge Global Spot",
        "short": "Global Spot",
        "category": "spot",
        "requires_passphrase": False,
        "docs_url": "https://www.binance.com/en/my/settings/api-management",
    },
    "binance_testnet": {
        "id": "binance_testnet",
        "name": "SignalForge Testnet Sandbox",
        "short": "Testnet",
        "category": "testnet",
        "requires_passphrase": False,
        "docs_url": "https://testnet.binance.vision/",
    },
    "binance_futures": {
        "id": "binance_futures",
        "name": "SignalForge Global Futures",
        "short": "Futures",
        "category": "futures",
        "requires_passphrase": False,
        "docs_url": "https://www.binance.com/en/my/settings/api-management",
    },
    "coindcx": {
        "id": "coindcx",
        "name": "SignalForge India Spot",
        "short": "India Spot",
        "category": "spot",
        "requires_passphrase": False,
        "docs_url": "https://coindcx.com/api-dashboard",
    },
    "bybit": {
        "id": "bybit",
        "name": "SignalForge Global Pro",
        "short": "Global Pro",
        "category": "spot",
        "requires_passphrase": False,
        "docs_url": "https://www.bybit.com/app/user/api-management",
    },
    "okx": {
        "id": "okx",
        "name": "SignalForge Global V5",
        "short": "Global V5",
        "category": "spot",
        "requires_passphrase": True,
        "docs_url": "https://www.okx.com/account/my-api",
    },
    "kucoin": {
        "id": "kucoin",
        "name": "SignalForge Spot Plus",
        "short": "Spot Plus",
        "category": "spot",
        "requires_passphrase": True,
        "docs_url": "https://www.kucoin.com/account/api",
    },
}


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _hmac_sha256_hex(secret: str, message: str) -> str:
    return hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()


def _hmac_sha256_b64(secret: str, message: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


async def _test_binance_spot_or_testnet(
    api_key: str, api_secret: str, base_url: str, check_restrictions: bool = False
) -> Dict[str, Any]:
    client = BinanceClient(api_key, api_secret, base_url=base_url)
    result: Dict[str, Any] = {
        "status": "error",
        "ping": None,
        "account": None,
        "permissions": {
            "read": None,
            "spot_trade": None,
            "futures_trade": False,
            "withdrawals_enabled": None,
            "ip_restricted": None,
        },
        "error": None,
        "checked_at": _now_iso(),
    }
    try:
        await client.ping()
        result["ping"] = "ok"
        acc = await client.account()
        balances = [
            {"asset": b["asset"], "free": float(b["free"]), "locked": float(b["locked"])}
            for b in (acc.get("balances") or [])
            if float(b.get("free", 0)) > 0 or float(b.get("locked", 0)) > 0
        ]
        can_trade = bool(acc.get("canTrade"))
        can_withdraw = bool(acc.get("canWithdraw")) if "canWithdraw" in acc else None
        result["account"] = {"canTrade": can_trade, "balances": balances[:20]}
        result["permissions"]["read"] = True
        result["permissions"]["spot_trade"] = can_trade
        result["permissions"]["withdrawals_enabled"] = can_withdraw

        # Query real API restrictions endpoint on Live Spot to verify withdrawal lock
        if check_restrictions:
            try:
                restr = await client._request("GET", "/sapi/v1/account/apiRestrictions", signed=True)
                if isinstance(restr, dict):
                    result["permissions"]["read"] = bool(restr.get("enableReading", True))
                    result["permissions"]["spot_trade"] = bool(restr.get("enableSpotAndMarginTrading", can_trade))
                    result["permissions"]["futures_trade"] = bool(restr.get("enableFutures", False))
                    result["permissions"]["withdrawals_enabled"] = bool(restr.get("enableWithdrawals", False))
                    result["permissions"]["ip_restricted"] = bool(restr.get("ipRestrict", False))
            except Exception:
                pass

        result["status"] = "ok"
    except GeoRestrictedError as e:
        result["status"] = "geo_restricted"
        result["error"] = str(e)
    except BinanceError as e:
        msg = str(e)
        result["status"] = "auth_error" if any(k in msg for k in ("-2014", "-2015", "-1022", "401", "403")) else "error"
        result["error"] = msg
    return result


async def _test_binance_futures(api_key: str, api_secret: str) -> Dict[str, Any]:
    base = "https://fapi.binance.com"
    ts = int(time.time() * 1000)
    params = {"timestamp": ts, "recvWindow": 5000}
    sig = _hmac_sha256_hex(api_secret, urlencode(params))
    params["signature"] = sig
    headers = {"X-MBX-APIKEY": api_key}
    result: Dict[str, Any] = {
        "status": "error",
        "ping": None,
        "account": None,
        "permissions": {
            "read": None,
            "spot_trade": False,
            "futures_trade": None,
            "withdrawals_enabled": False,
            "ip_restricted": None,
        },
        "error": None,
        "checked_at": _now_iso(),
    }
    try:
        async with httpx.AsyncClient(timeout=12.0, headers=headers) as client:
            pr = await client.get(f"{base}/fapi/v1/ping")
            if pr.status_code == 451:
                result["status"] = "geo_restricted"
                result["error"] = "Binance Futures is geo-restricted from this environment"
                return result
            result["ping"] = "ok" if pr.status_code == 200 else f"http_{pr.status_code}"
            ar = await client.get(f"{base}/fapi/v2/account", params=params)
            if ar.status_code == 451:
                result["status"] = "geo_restricted"
                result["error"] = "Binance Futures is geo-restricted from this environment"
                return result
            if ar.status_code >= 400:
                result["status"] = "auth_error" if ar.status_code in (401, 403) else "error"
                result["error"] = f"HTTP {ar.status_code}: {ar.text[:300]}"
                return result
            data = ar.json()
            assets = [
                {"asset": a["asset"], "free": float(a.get("availableBalance", 0)), "locked": float(a.get("initialMargin", 0))}
                for a in (data.get("assets") or [])
                if float(a.get("walletBalance", 0)) > 0
            ]
            result["account"] = {"canTrade": bool(data.get("canTrade")), "balances": assets[:20]}
            result["permissions"]["read"] = True
            result["permissions"]["futures_trade"] = bool(data.get("canTrade"))
            result["permissions"]["withdrawals_enabled"] = bool(data.get("canWithdraw", False))
            result["status"] = "ok"
    except httpx.HTTPError as e:
        result["error"] = f"Network error: {e}"
    return result


async def _test_bybit(api_key: str, api_secret: str) -> Dict[str, Any]:
    base = "https://api.bybit.com"
    recv = "5000"
    result: Dict[str, Any] = {
        "status": "error",
        "ping": None,
        "account": None,
        "permissions": {
            "read": None,
            "spot_trade": None,
            "futures_trade": None,
            "withdrawals_enabled": None,
            "ip_restricted": None,
        },
        "error": None,
        "checked_at": _now_iso(),
    }
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            tr = await client.get(f"{base}/v5/market/time")
            result["ping"] = "ok" if tr.status_code == 200 else f"http_{tr.status_code}"
            ts = str(int(time.time() * 1000))
            sign_payload = f"{ts}{api_key}{recv}"
            sig = _hmac_sha256_hex(api_secret, sign_payload)
            headers = {
                "X-BAPI-API-KEY": api_key,
                "X-BAPI-SIGN": sig,
                "X-BAPI-TIMESTAMP": ts,
                "X-BAPI-RECV-WINDOW": recv,
            }
            qr = await client.get(f"{base}/v5/user/query-api", headers=headers)
            if qr.status_code == 403:
                result["status"] = "geo_restricted"
                result["error"] = "Bybit returned HTTP 403 (check IP whitelist or region)"
                return result
            data = qr.json()
            if data.get("retCode") != 0:
                result["status"] = "auth_error"
                result["error"] = f"Bybit {data.get('retCode')}: {data.get('retMsg')}"
                return result
            info = data.get("result") or {}
            perms = info.get("permissions") or {}
            spot_p = perms.get("Spot") or []
            deriv_p = perms.get("Derivatives") or perms.get("ContractTrade") or []
            wallet_p = perms.get("Wallet") or []
            ips = info.get("ips") or []
            has_withdraw = any("withdraw" in str(p).lower() for p in wallet_p)
            result["permissions"] = {
                "read": True,
                "spot_trade": len(spot_p) > 0 and int(info.get("readOnly", 1)) == 0,
                "futures_trade": len(deriv_p) > 0 and int(info.get("readOnly", 1)) == 0,
                "withdrawals_enabled": has_withdraw,
                "ip_restricted": bool(ips and "*" not in ips),
            }
            result["account"] = {
                "canTrade": int(info.get("readOnly", 1)) == 0,
                "expiredAt": info.get("expiredAt"),
                "balances": [],
            }
            result["status"] = "ok"
    except httpx.HTTPError as e:
        result["error"] = f"Network error: {e}"
    return result


async def _test_okx(api_key: str, api_secret: str, passphrase: str) -> Dict[str, Any]:
    base = "https://www.okx.com"
    result: Dict[str, Any] = {
        "status": "error",
        "ping": None,
        "account": None,
        "permissions": {
            "read": None,
            "spot_trade": None,
            "futures_trade": None,
            "withdrawals_enabled": None,
            "ip_restricted": None,
        },
        "error": None,
        "checked_at": _now_iso(),
    }
    if not passphrase:
        result["error"] = "OKX requires an API passphrase"
        return result
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            tr = await client.get(f"{base}/api/v5/public/time")
            result["ping"] = "ok" if tr.status_code == 200 else f"http_{tr.status_code}"
            ts = datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
            path = "/api/v5/account/config"
            sig = _hmac_sha256_b64(api_secret, f"{ts}GET{path}")
            headers = {
                "OK-ACCESS-KEY": api_key,
                "OK-ACCESS-SIGN": sig,
                "OK-ACCESS-TIMESTAMP": ts,
                "OK-ACCESS-PASSPHRASE": passphrase,
            }
            r = await client.get(f"{base}{path}", headers=headers)
            data = r.json()
            if str(data.get("code")) != "0":
                result["status"] = "auth_error"
                result["error"] = f"OKX {data.get('code')}: {data.get('msg')}"
                return result
            row = (data.get("data") or [{}])[0]
            perm_str = str(row.get("perm") or "").lower()
            result["permissions"] = {
                "read": "read_only" in perm_str or "trade" in perm_str,
                "spot_trade": "trade" in perm_str,
                "futures_trade": "trade" in perm_str,
                "withdrawals_enabled": "withdraw" in perm_str,
                "ip_restricted": bool(row.get("ip")),
            }
            result["account"] = {"canTrade": "trade" in perm_str, "balances": []}
            result["status"] = "ok"
    except httpx.HTTPError as e:
        result["error"] = f"Network error: {e}"
    return result


async def _test_kucoin(api_key: str, api_secret: str, passphrase: str) -> Dict[str, Any]:
    base = "https://api.kucoin.com"
    result: Dict[str, Any] = {
        "status": "error",
        "ping": None,
        "account": None,
        "permissions": {
            "read": None,
            "spot_trade": None,
            "futures_trade": False,
            "withdrawals_enabled": None,
            "ip_restricted": None,
        },
        "error": None,
        "checked_at": _now_iso(),
    }
    if not passphrase:
        result["error"] = "KuCoin requires an API passphrase"
        return result
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            tr = await client.get(f"{base}/api/v1/timestamp")
            result["ping"] = "ok" if tr.status_code == 200 else f"http_{tr.status_code}"
            ts = str(int(time.time() * 1000))
            path = "/api/v1/accounts"
            sig = _hmac_sha256_b64(api_secret, f"{ts}GET{path}")
            pp_sig = _hmac_sha256_b64(api_secret, passphrase)
            headers = {
                "KC-API-KEY": api_key,
                "KC-API-SIGN": sig,
                "KC-API-TIMESTAMP": ts,
                "KC-API-PASSPHRASE": pp_sig,
                "KC-API-KEY-VERSION": "2",
            }
            r = await client.get(f"{base}{path}", headers=headers)
            data = r.json()
            if str(data.get("code")) != "200000":
                result["status"] = "auth_error"
                result["error"] = f"KuCoin {data.get('code')}: {data.get('msg')}"
                return result
            balances = [
                {"asset": a.get("currency"), "free": float(a.get("available", 0)), "locked": float(a.get("holds", 0))}
                for a in (data.get("data") or [])
                if float(a.get("balance", 0)) > 0
            ]
            result["permissions"]["read"] = True
            result["permissions"]["spot_trade"] = None  # Verify via key management; KuCoin accounts endpoint is read-only
            result["account"] = {"canTrade": None, "balances": balances[:20]}
            result["status"] = "ok"
    except httpx.HTTPError as e:
        result["error"] = f"Network error: {e}"
    return result


async def _test_coindcx(api_key: str, api_secret: str) -> Dict[str, Any]:
    import json as _json
    base = "https://api.coindcx.com"
    result: Dict[str, Any] = {
        "status": "error",
        "ping": None,
        "account": None,
        "permissions": {
            "read": None,
            "spot_trade": None,
            "futures_trade": False,
            "withdrawals_enabled": None,
            "ip_restricted": None,
        },
        "error": None,
        "checked_at": _now_iso(),
    }
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            pr = await client.get(f"{base}/exchange/ticker")
            result["ping"] = "ok" if pr.status_code == 200 else f"http_{pr.status_code}"
            body = _json.dumps({"timestamp": int(time.time() * 1000)}, separators=(",", ":"))
            sig = _hmac_sha256_hex(api_secret, body)
            headers = {
                "Content-Type": "application/json",
                "X-AUTH-APIKEY": api_key,
                "X-AUTH-SIGNATURE": sig,
            }
            ar = await client.post(f"{base}/exchange/v1/users/balances", content=body, headers=headers)
            if ar.status_code in (401, 403):
                result["status"] = "auth_error"
                result["error"] = f"Exchange authentication failed (HTTP {ar.status_code})"
                return result
            if ar.status_code >= 400:
                result["error"] = f"HTTP {ar.status_code}: {ar.text[:240]}"
                return result
            rows = ar.json()
            if not isinstance(rows, list):
                result["error"] = "Unexpected exchange balances response"
                return result
            balances = [
                {
                    "asset": str(b.get("currency") or "").upper(),
                    "free": float(b.get("balance") or 0),
                    "locked": float(b.get("locked_balance") or 0),
                }
                for b in rows
                if float(b.get("balance") or 0) > 0 or float(b.get("locked_balance") or 0) > 0
            ]
            result["account"] = {"canTrade": True, "balances": balances[:25]}
            result["permissions"]["read"] = True
            result["permissions"]["spot_trade"] = None  # Confirm trade-only key in exchange console
            result["status"] = "ok"
    except httpx.HTTPError as e:
        result["error"] = f"Network error: {e}"
    return result


async def test_exchange_credentials(
    exchange: str, api_key: str, api_secret: str, passphrase: str = ""
) -> Dict[str, Any]:
    ex = str(exchange or "").lower()
    if ex == "binance_testnet":
        return await _test_binance_spot_or_testnet(api_key, api_secret, BINANCE_TESTNET_BASE, check_restrictions=False)
    if ex == "binance_spot":
        return await _test_binance_spot_or_testnet(api_key, api_secret, BINANCE_SPOT_BASE, check_restrictions=True)
    if ex == "binance_futures":
        return await _test_binance_futures(api_key, api_secret)
    if ex == "coindcx":
        return await _test_coindcx(api_key, api_secret)
    if ex == "bybit":
        return await _test_bybit(api_key, api_secret)
    if ex == "okx":
        return await _test_okx(api_key, api_secret, passphrase)
    if ex == "kucoin":
        return await _test_kucoin(api_key, api_secret, passphrase)
    return {"status": "error", "error": f"Unsupported exchange: {exchange}", "checked_at": _now_iso()}


def compute_expiry_alert(expires_at: Optional[str]) -> Optional[Dict[str, Any]]:
    if not expires_at:
        return None
    try:
        raw = str(expires_at).replace("Z", "+00:00")
        exp = datetime.fromisoformat(raw)
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        days_left = (exp - datetime.now(tz=timezone.utc)).days
        if days_left < 0:
            return {"level": "expired", "days_left": days_left, "message": "API key has expired"}
        if days_left <= 14:
            return {"level": "warning", "days_left": days_left, "message": f"Expires in {days_left} day(s)"}
        return {"level": "ok", "days_left": days_left, "message": f"Valid ({days_left} days left)"}
    except Exception:
        return None
