"""
Market Data Service — Unified International (USDT) + National India (INR) Feeds.

Sources:
  - International Spot: Binance → Bybit → Kraken → KuCoin → CoinDCX USDT
  - National India INR: CoinDCX Public INR Markets (330+ INR pairs + live INR candles)
  - Metadata & Logos: CoinGecko top markets + CoinDCX markets_details
"""
import asyncio
import json
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
import numpy as np
import pandas as pd

COINGECKO_BASE = "https://api.coingecko.com/api/v3"
BINANCE_BASE = "https://api.binance.com/api/v3"
BYBIT_BASE = "https://api.bybit.com/v5"
KRAKEN_BASE = "https://api.kraken.com/0/public"
KUCOIN_BASE = "https://api.kucoin.com/api/v1"
COINDCX_API = "https://api.coindcx.com/exchange"
COINDCX_PUBLIC = "https://public.coindcx.com/market_data"

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (crypto-ai/1.0)",
    "Accept": "application/json",
}

DEFAULT_USDT_INR_RATE = 88.0

# Expanded curated international coin map (CoinGecko ID -> Trading Pair).
# Dynamically augmented at runtime with 700+ Binance USDT & 330+ CoinDCX INR pairs.
DEFAULT_SYMBOLS: Dict[str, str] = {
    "bitcoin": "BTCUSDT",
    "ethereum": "ETHUSDT",
    "solana": "SOLUSDT",
    "binancecoin": "BNBUSDT",
    "ripple": "XRPUSDT",
    "cardano": "ADAUSDT",
    "dogecoin": "DOGEUSDT",
    "avalanche-2": "AVAXUSDT",
    "polkadot": "DOTUSDT",
    "chainlink": "LINKUSDT",
    "polygon-ecosystem-token": "POLUSDT",
    "matic-network": "MATICUSDT",
    "litecoin": "LTCUSDT",
    "tron": "TRXUSDT",
    "the-open-network": "TONUSDT",
    "sui": "SUIUSDT",
    "shiba-inu": "SHIBUSDT",
    "pepe": "PEPEUSDT",
    "bitcoin-cash": "BCHUSDT",
    "uniswap": "UNIUSDT",
    "near": "NEARUSDT",
    "aptos": "APTUSDT",
    "cosmos": "ATOMUSDT",
    "stellar": "XLMUSDT",
    "hedera-hashgraph": "HBARUSDT",
    "filecoin": "FILUSDT",
    "internet-computer": "ICPUSDT",
    "arbitrum": "ARBUSDT",
    "optimism": "OPUSDT",
    "injective-protocol": "INJUSDT",
    "fetch-ai": "FETUSDT",
    "render-token": "RENDERUSDT",
    "aave": "AAVEUSDT",
    "maker": "MKRUSDT",
    "algorand": "ALGOUSDT",
    "vechain": "VETUSDT",
    "the-graph": "GRTUSDT",
    "thorchain": "RUNEUSDT",
    "blockstack": "STXUSDT",
    "immutable-x": "IMXUSDT",
    "sei-network": "SEIUSDT",
    "celestia": "TIAUSDT",
    "bonk": "BONKUSDT",
    "floki": "FLOKIUSDT",
    "dogwifcoin": "WIFUSDT",
    "bittensor": "TAOUSDT",
    "ondo-finance": "ONDOUSDT",
    "ethena": "ENAUSDT",
    "jupiter-exchange-solana": "JUPUSDT",
    "worldcoin-wld": "WLDUSDT",
    "pax-gold": "PAXGUSDT",
    "zcash": "ZECUSDT",
}

SYMBOL_TO_COINGECKO = {v: k for k, v in DEFAULT_SYMBOLS.items()}

NATIONAL_CORE_INR_BASES: List[str] = [
    "BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE", "POL", "MATIC", "SHIB",
    "PEPE", "LTC", "TRX", "TON", "SUI", "AVAX", "DOT", "LINK", "UNI", "BCH",
    "NEAR", "APT", "ATOM", "XLM", "HBAR", "FIL", "ICP", "ARB", "OP", "INJ",
    "FET", "RENDER", "AAVE", "ALGO", "VET", "BONK", "FLOKI", "WIF", "TAO",
    "ONDO", "ENA", "JUP", "WLD", "USDT",
]

# Default 24 popular pairs returned by un-filtered /live ticker poll to keep fast ticks snappy
DEFAULT_LIVE_CORE: List[str] = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
    "DOGEUSDT", "POLUSDT", "LTCUSDT", "TRXUSDT", "TONUSDT", "SUIUSDT",
    "AVAXUSDT", "DOTUSDT", "LINKUSDT", "SHIBUSDT", "PEPEUSDT", "UNIUSDT",
    "NEARUSDT", "APTUSDT", "BCHUSDT", "ARBUSDT", "AAVEUSDT", "TAOUSDT",
]

# Interval maps
BYBIT_INTERVAL = {
    "1m": "1", "5m": "5", "15m": "15", "30m": "30",
    "1h": "60", "2h": "120", "4h": "240", "6h": "360", "12h": "720",
    "1d": "D", "1w": "W",
}
KRAKEN_INTERVAL = {
    "1m": 1, "5m": 5, "15m": 15, "30m": 30,
    "1h": 60, "4h": 240, "1d": 1440, "1w": 10080,
}
KUCOIN_INTERVAL = {
    "1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min",
    "1h": "1hour", "2h": "2hour", "4h": "4hour", "6h": "6hour", "12h": "12hour",
    "1d": "1day", "1w": "1week",
}
COINDCX_INTERVAL = {
    "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
    "1h": "1h", "2h": "2h", "4h": "4h", "6h": "6h", "1d": "1d", "1w": "1w",
}

_FAILED_SOURCES: set = set()
_SOURCE_COOLDOWNS: Dict[str, float] = {}
_HTTP_CLIENTS: Dict[int, httpx.AsyncClient] = {}
_INFLIGHT: Dict[Tuple[int, str], asyncio.Task] = {}
_STALE_CG_MARKETS: Dict[str, List[Dict[str, Any]]] = {}
_STALE_GLOBAL: Dict[str, Any] = {}
_STALE_FNG: Dict[str, Any] = {}
_STALE_TRENDING: List[Dict[str, Any]] = []


def _is_source_cooling(name: str) -> bool:
    if name in _FAILED_SOURCES:
        return True
    exp = _SOURCE_COOLDOWNS.get(name, 0.0)
    if exp <= 0:
        return False
    if exp <= time.time():
        _SOURCE_COOLDOWNS.pop(name, None)
        return False
    return True


def _mark_source_failed(name: str, exc: Exception) -> None:
    msg = str(exc)
    if "451" in msg or "403" in msg:
        _SOURCE_COOLDOWNS[name] = time.time() + 1800.0
    elif isinstance(exc, (httpx.ConnectTimeout, httpx.ConnectError, httpx.ReadTimeout, httpx.TimeoutException, httpx.NetworkError)) or any(
        tok in msg.lower() for tok in ("timed out", "timeout", "connecterror", "connection refused", "name or service not known")
    ):
        _SOURCE_COOLDOWNS[name] = time.time() + 120.0
    elif "429" in msg:
        _SOURCE_COOLDOWNS[name] = time.time() + 45.0


def _get_http_client() -> httpx.AsyncClient:
    loop = asyncio.get_running_loop()
    lid = id(loop)
    client = _HTTP_CLIENTS.get(lid)
    if client is None or client.is_closed:
        if len(_HTTP_CLIENTS) > 8:
            _HTTP_CLIENTS.clear()
        client = httpx.AsyncClient(
            headers=HTTP_HEADERS,
            limits=httpx.Limits(max_connections=60, max_keepalive_connections=24),
            timeout=httpx.Timeout(connect=2.5, read=8.0, write=5.0, pool=5.0),
        )
        _HTTP_CLIENTS[lid] = client
    return client


async def _coalesced(key: str, coro_factory):
    """Single-flight deduplication: concurrent callers share one upstream request per event loop."""
    lid = id(asyncio.get_running_loop())
    full_key = (lid, key)
    existing = _INFLIGHT.get(full_key)
    if existing is not None and not existing.done():
        return await asyncio.shield(existing)
    task = asyncio.create_task(coro_factory())
    _INFLIGHT[full_key] = task
    try:
        return await asyncio.shield(task)
    finally:
        if _INFLIGHT.get(full_key) is task:
            _INFLIGHT.pop(full_key, None)


def parse_symbol_parts(symbol: str) -> Tuple[str, str]:
    s = str(symbol or "").strip().upper().replace("/", "").replace("-", "")
    if s.endswith("USDT") and len(s) > 4:
        return s[:-4], "USDT"
    if s.endswith("INR") and len(s) > 3:
        return s[:-3], "INR"
    return s, "USDT"


def to_kraken_pair(unified: str) -> str:
    if unified.startswith("BTC"):
        return "XBT" + unified[3:]
    return unified


def to_kucoin_pair(unified: str) -> str:
    if unified.endswith("USDT"):
        return unified[:-4] + "-USDT"
    return unified


# ─── HTTP with pooled keep-alive client, fail-fast 4xx, tight 429 backoff ────

async def _get_json(url: str, params: Optional[Dict[str, Any]] = None, attempts: int = 2, timeout: float = 8.0) -> Any:
    client = _get_http_client()
    req_timeout = httpx.Timeout(connect=min(2.5, timeout), read=timeout, write=min(5.0, timeout), pool=min(5.0, timeout))
    last_exc: Optional[Exception] = None
    for i in range(max(1, attempts)):
        try:
            r = await client.get(url, params=params, timeout=req_timeout)
            if r.status_code == 429:
                last_exc = httpx.HTTPStatusError(
                    f"429 Too Many Requests for {url}", request=r.request, response=r
                )
                if i + 1 < attempts:
                    try:
                        retry_after = float(r.headers.get("Retry-After", 1.0))
                    except Exception:
                        retry_after = 1.0
                    await asyncio.sleep(min(max(0.25, retry_after), 1.5))
                    continue
                raise last_exc
            if 400 <= r.status_code < 500:
                # Non-429 4xx (400/401/403/404/422/451) are deterministic — fail fast with zero retry sleep
                r.raise_for_status()
            r.raise_for_status()
            return r.json()
        except httpx.HTTPStatusError as e:
            last_exc = e
            if 400 <= e.response.status_code < 500 and e.response.status_code != 429:
                raise
            if i + 1 < attempts:
                await asyncio.sleep(0.25 * (i + 1))
        except Exception as e:
            last_exc = e
            if i + 1 < attempts:
                await asyncio.sleep(0.2 * (i + 1))
    raise last_exc if last_exc else RuntimeError(f"GET {url} failed")


# ─── TTL Cache ─────────────────────────────────────────────────────────────

class TTLCache:
    def __init__(self):
        self._store: Dict[str, Tuple[float, Any]] = {}

    def get(self, key: str):
        entry = self._store.get(key)
        if not entry:
            return None
        exp, val = entry
        if exp < time.time():
            self._store.pop(key, None)
            return None
        return val

    def set(self, key: str, value: Any, ttl: float):
        self._store[key] = (time.time() + ttl, value)

_CACHE = TTLCache()


# ─── CoinGecko ─────────────────────────────────────────────────────────────

async def coingecko_markets(vs_currency: str = "usd", per_page: int = 100) -> List[Dict[str, Any]]:
    want = max(1, min(int(per_page or 100), 250))
    master_key = f"cg-markets:{vs_currency}:250"
    cached = _CACHE.get(master_key)
    if cached is not None:
        return cached[:want]

    if _is_source_cooling("coingecko"):
        stale = _STALE_CG_MARKETS.get(vs_currency)
        if stale:
            return stale[:want]
        raise RuntimeError("CoinGecko cooling down after rate limit")

    async def _fetch():
        url = f"{COINGECKO_BASE}/coins/markets"
        params = {
            "vs_currency": vs_currency,
            "order": "market_cap_desc",
            "per_page": 250,
            "page": 1,
            "sparkline": "true",
            "price_change_percentage": "1h,24h,7d",
        }
        try:
            data = await _get_json(url, params, attempts=2, timeout=9.0)
            rows = data if isinstance(data, list) else []
            if rows:
                _CACHE.set(master_key, rows, ttl=120.0)
                _STALE_CG_MARKETS[vs_currency] = rows
            return rows
        except Exception as e:
            _mark_source_failed("coingecko", e)
            stale = _STALE_CG_MARKETS.get(vs_currency)
            if stale:
                return stale
            raise

    rows = await _coalesced(master_key, _fetch)
    return rows[:want]


async def coingecko_coin(coin_id: str) -> Dict[str, Any]:
    key = f"cg-coin:{coin_id}"
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    async def _fetch():
        url = f"{COINGECKO_BASE}/coins/{coin_id}"
        params = {
            "localization": "false",
            "tickers": "false",
            "market_data": "true",
            "community_data": "false",
            "developer_data": "false",
            "sparkline": "false",
        }
        data = await _get_json(url, params, attempts=2)
        _CACHE.set(key, data, ttl=180)
        return data

    return await _coalesced(key, _fetch)


async def coingecko_global() -> Dict[str, Any]:
    """Fetch real global crypto market cap, 24h volume, and BTC/ETH dominance."""
    key = "cg-global"
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    if _is_source_cooling("coingecko") and _STALE_GLOBAL:
        return _STALE_GLOBAL

    async def _fetch():
        try:
            raw = await _get_json(f"{COINGECKO_BASE}/global", attempts=2, timeout=8.0)
            d = (raw or {}).get("data") or {}
            t_mcap = (d.get("total_market_cap") or {}).get("usd")
            t_vol = (d.get("total_volume") or {}).get("usd")
            dom = d.get("market_cap_percentage") or {}
            parsed = {
                "total_market_cap_usd": float(t_mcap) if t_mcap is not None else None,
                "total_volume_24h_usd": float(t_vol) if t_vol is not None else None,
                "market_cap_change_pct_24h": float(d.get("market_cap_change_percentage_24h_usd") or 0.0),
                "btc_dominance": round(float(dom.get("btc") or 0.0), 2),
                "eth_dominance": round(float(dom.get("eth") or 0.0), 2),
                "active_cryptocurrencies": int(d.get("active_cryptocurrencies") or 0),
                "markets": int(d.get("markets") or 0),
                "updated_at": int(d.get("updated_at") or time.time()),
                "source": "coingecko",
            }
            if parsed["total_market_cap_usd"]:
                _CACHE.set(key, parsed, ttl=180.0)
                _STALE_GLOBAL.clear()
                _STALE_GLOBAL.update(parsed)
            return parsed
        except Exception as e:
            _mark_source_failed("coingecko", e)
            if _STALE_GLOBAL:
                return _STALE_GLOBAL
            return {}

    return await _coalesced(key, _fetch)


async def fear_and_greed_index() -> Dict[str, Any]:
    """Fetch real Crypto Fear & Greed Index from alternative.me (last 7 days)."""
    key = "alt-fng"
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    if _is_source_cooling("alternative_me") and _STALE_FNG:
        return _STALE_FNG

    async def _fetch():
        try:
            raw = await _get_json("https://api.alternative.me/fng/?limit=7", attempts=2, timeout=7.0)
            rows = (raw or {}).get("data") or []
            if not rows:
                return _STALE_FNG or {}
            latest = rows[0]
            val = int(latest.get("value") or 0)
            prev_val = int(rows[1].get("value") or val) if len(rows) > 1 else val
            history = [int(r.get("value") or 0) for r in reversed(rows)]
            parsed = {
                "value": val,
                "classification": str(latest.get("value_classification") or "Neutral"),
                "delta_24h": val - prev_val,
                "history_7d": history,
                "timestamp": int(latest.get("timestamp") or time.time()),
                "source": "alternative.me",
            }
            _CACHE.set(key, parsed, ttl=600.0)
            _STALE_FNG.clear()
            _STALE_FNG.update(parsed)
            return parsed
        except Exception as e:
            _mark_source_failed("alternative_me", e)
            return _STALE_FNG or {}

    return await _coalesced(key, _fetch)


async def coingecko_trending() -> List[Dict[str, Any]]:
    """Fetch real trending cryptocurrencies from CoinGecko."""
    key = "cg-trending"
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    if _is_source_cooling("coingecko") and _STALE_TRENDING:
        return _STALE_TRENDING

    async def _fetch():
        try:
            raw = await _get_json(f"{COINGECKO_BASE}/search/trending", attempts=2, timeout=8.0)
            coins = []
            for entry in (raw or {}).get("coins") or []:
                item = entry.get("item") or {}
                data = item.get("data") or {}
                pct_map = data.get("price_change_percentage_24h") or {}
                pct_usd = pct_map.get("usd") if isinstance(pct_map, dict) else None
                coins.append({
                    "id": item.get("id"),
                    "symbol": str(item.get("symbol") or "").upper(),
                    "name": item.get("name"),
                    "thumb": item.get("thumb") or item.get("small"),
                    "market_cap_rank": item.get("market_cap_rank"),
                    "price": data.get("price"),
                    "price_change_percentage_24h": round(float(pct_usd), 2) if pct_usd is not None else None,
                })
            if coins:
                _CACHE.set(key, coins[:10], ttl=300.0)
                _STALE_TRENDING[:] = coins[:10]
            return coins[:10]
        except Exception as e:
            _mark_source_failed("coingecko", e)
            return list(_STALE_TRENDING)

    return await _coalesced(key, _fetch)


# ─── CoinDCX National (India INR) + USDT Feeds ─────────────────────────────

async def coindcx_raw_tickers(ttl: float = 4.0) -> List[Dict[str, Any]]:
    key = "coindcx-all-tickers"
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    async def _fetch():
        data = await _get_json(f"{COINDCX_API}/ticker", attempts=2, timeout=7.0)
        rows = data if isinstance(data, list) else []
        if rows:
            _CACHE.set(key, rows, ttl=ttl)
        return rows

    return await _coalesced(key, _fetch)


async def coindcx_markets_details(ttl: float = 600.0) -> Dict[str, Dict[str, Any]]:
    key = "coindcx-markets-details"
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    async def _fetch():
        try:
            rows = await _get_json(f"{COINDCX_API}/v1/markets_details", attempts=2, timeout=9.0)
            mapping: Dict[str, Dict[str, Any]] = {}
            for item in rows if isinstance(rows, list) else []:
                name = item.get("coindcx_name")
                if name and item.get("status", "active") == "active":
                    mapping[name.upper()] = item
            if mapping:
                _CACHE.set(key, mapping, ttl=ttl)
            return mapping
        except Exception:
            return {}

    return await _coalesced(key, _fetch)


async def get_usdt_inr_rate() -> float:
    cached = _CACHE.get("usdt-inr-fx")
    if cached is not None:
        return float(cached)
    try:
        rows = await coindcx_raw_tickers(ttl=10.0)
        for r in rows:
            if str(r.get("market", "")).upper() == "USDTINR":
                p = float(r.get("last_price") or 0)
                if p > 50:
                    _CACHE.set("usdt-inr-fx", p, ttl=30.0)
                    return p
    except Exception:
        pass
    return DEFAULT_USDT_INR_RATE


def _normalize_coindcx_row(r: Dict[str, Any]) -> Dict[str, Any]:
    last = float(r.get("last_price") or 0)
    pct = float(r.get("change_24_hour") or 0)
    denom = 1.0 + (pct / 100.0)
    open_p = (last / denom) if denom > 0 and last > 0 else last
    return {
        "symbol": str(r.get("market", "")).upper(),
        "lastPrice": last,
        "openPrice": open_p,
        "priceChange": last - open_p,
        "priceChangePercent": pct,
        "quoteVolume": float(r.get("volume") or 0),
        "highPrice": float(r.get("high") or last),
        "lowPrice": float(r.get("low") or last),
        "bidPrice": float(r.get("bid") or last),
        "askPrice": float(r.get("ask") or last),
    }


async def coindcx_ticker_24hr(symbols: List[str]) -> List[Dict[str, Any]]:
    rows = await coindcx_raw_tickers(ttl=4.0)
    wanted = {s.upper() for s in symbols}
    out = []
    for r in rows:
        mkt = str(r.get("market") or "").upper()
        if mkt in wanted and float(r.get("last_price") or 0) > 0:
            out.append(_normalize_coindcx_row(r))
    return out


# ─── International Tickers (24h stats) ─────────────────────────────────────

async def binance_all_tickers_24hr(ttl: float = 5.0) -> List[Dict[str, Any]]:
    if _is_source_cooling("binance"):
        return []
    key = "binance-all-24hr"
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    async def _fetch():
        try:
            data = await _get_json(f"{BINANCE_BASE}/ticker/24hr", attempts=1, timeout=4.5)
            rows = data if isinstance(data, list) else []
            if rows:
                _CACHE.set(key, rows, ttl=ttl)
            return rows
        except Exception as e:
            _mark_source_failed("binance", e)
            return []

    return await _coalesced(key, _fetch)


async def binance_ticker_24hr(symbols: List[str]) -> List[Dict[str, Any]]:
    alias_map = {"MATICUSDT": "POLUSDT"}
    rev_aliases = {}
    api_symbols = []
    for s in symbols:
        su = s.upper()
        mapped = alias_map.get(su, su)
        api_symbols.append(mapped)
        if mapped != su:
            rev_aliases[mapped] = su
    api_symbols = list(dict.fromkeys(api_symbols))

    rows_out: Optional[List[Dict[str, Any]]] = None
    if len(api_symbols) <= 15:
        url = f"{BINANCE_BASE}/ticker/24hr"
        try:
            if len(api_symbols) == 1:
                params = {"symbol": api_symbols[0]}
            else:
                params = {"symbols": json.dumps(api_symbols, separators=(',', ':'))}
            data = await _get_json(url, params, attempts=2)
            rows_out = [data] if isinstance(data, dict) else data
        except Exception:
            # Fall back to filtering full Binance ticker list if any symbol in batch isn't listed on Binance
            pass
    if rows_out is None:
        wanted = {s.upper() for s in api_symbols}
        all_rows = await binance_all_tickers_24hr(ttl=4.0)
        rows_out = [r for r in all_rows if str(r.get("symbol", "")).upper() in wanted]

    if not rev_aliases:
        return rows_out
    final_rows: List[Dict[str, Any]] = []
    for r in rows_out:
        final_rows.append(r)
        rsym = str(r.get("symbol", "")).upper()
        if rsym in rev_aliases:
            clone = dict(r)
            clone["symbol"] = rev_aliases[rsym]
            final_rows.append(clone)
    return final_rows


async def bybit_all_tickers_24hr(ttl: float = 4.0) -> List[Dict[str, Any]]:
    key = "bybit-all-24hr"
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    async def _fetch():
        url = f"{BYBIT_BASE}/market/tickers"
        data = await _get_json(url, {"category": "spot"}, attempts=2, timeout=7.0)
        rows = data.get("result", {}).get("list", []) if isinstance(data, dict) else []
        if rows:
            _CACHE.set(key, rows, ttl=ttl)
        return rows

    return await _coalesced(key, _fetch)


async def bybit_ticker_24hr(symbols: List[str]) -> List[Dict[str, Any]]:
    rows = await bybit_all_tickers_24hr(ttl=4.0)
    wanted = set(symbols)
    filt = [r for r in rows if r.get("symbol") in wanted]
    out: List[Dict[str, Any]] = []
    for r in filt:
        last = float(r.get("lastPrice", 0) or 0)
        open_p = float(r.get("prevPrice24h", last) or last)
        out.append({
            "symbol": r["symbol"],
            "lastPrice": last,
            "openPrice": open_p,
            "priceChange": last - open_p,
            "priceChangePercent": float(r.get("price24hPcnt", 0) or 0) * 100,
            "quoteVolume": float(r.get("turnover24h", 0) or 0),
            "highPrice": float(r.get("highPrice24h", last) or last),
            "lowPrice": float(r.get("lowPrice24h", last) or last),
            "bidPrice": float(r.get("bid1Price", last) or last),
            "askPrice": float(r.get("ask1Price", last) or last),
        })
    return out


async def kraken_ticker_24hr(symbols: List[str]) -> List[Dict[str, Any]]:
    pairs = [to_kraken_pair(s) for s in symbols]
    url = f"{KRAKEN_BASE}/Ticker"
    data = await _get_json(url, {"pair": ",".join(pairs)}, attempts=2)
    result = data.get("result", {}) if isinstance(data, dict) else {}
    norm: List[Dict[str, Any]] = []
    for k, s in result.items():
        last = float(s["c"][0])
        open24 = float(s.get("o", last))
        pct = ((last - open24) / open24 * 100) if open24 else 0.0
        unified = k.replace("XBT", "BTC")
        norm.append({
            "symbol": unified,
            "lastPrice": last,
            "openPrice": open24,
            "priceChange": last - open24,
            "priceChangePercent": pct,
            "quoteVolume": float(s["v"][1]) * last,
            "highPrice": float(s["h"][1]),
            "lowPrice": float(s["l"][1]),
            "bidPrice": float(s["b"][0]) if s.get("b") else last,
            "askPrice": float(s["a"][0]) if s.get("a") else last,
        })
    return norm


async def kucoin_ticker_24hr(symbols: List[str]) -> List[Dict[str, Any]]:
    norm: List[Dict[str, Any]] = []
    for s in symbols[:25]:
        try:
            data = await _get_json(f"{KUCOIN_BASE}/market/stats", {"symbol": to_kucoin_pair(s)}, attempts=2)
            d = data.get("data", {}) if isinstance(data, dict) else {}
            if not d or not d.get("last"):
                continue
            last = float(d.get("last", 0) or 0)
            chg_price = float(d.get("changePrice", 0) or 0)
            norm.append({
                "symbol": s,
                "lastPrice": last,
                "openPrice": last - chg_price,
                "priceChange": chg_price,
                "priceChangePercent": float(d.get("changeRate", 0) or 0) * 100,
                "quoteVolume": float(d.get("volValue", 0) or 0),
                "highPrice": float(d.get("high", last) or last),
                "lowPrice": float(d.get("low", last) or last),
                "bidPrice": float(d.get("buy", last) or last),
                "askPrice": float(d.get("sell", last) or last),
            })
        except Exception:
            continue
    return norm


async def ticker_24hr(symbols: List[str], ttl: float = 20.0) -> Tuple[List[Dict[str, Any]], str]:
    """Fetch 24h tickers supporting both International (*USDT) and National India (*INR) symbols."""
    cleaned = [s.strip().upper() for s in symbols if s and s.strip()]
    if not cleaned:
        return [], "none"

    sorted_key = ",".join(sorted(cleaned))
    cache_key = f"ticker:{sorted_key}"
    cached = _CACHE.get(cache_key)
    if cached is not None and ttl >= 20.0:
        return cached
    live_key = f"ticker-live:{sorted_key}"
    if ttl < 20.0:
        live_cached = _CACHE.get(live_key)
        if live_cached is not None:
            return live_cached

    async def _fetch():
        inr_syms = [s for s in cleaned if s.endswith("INR")]
        usdt_syms = [s for s in cleaned if not s.endswith("INR")]

        results: List[Dict[str, Any]] = []
        sources_used: List[str] = []
        last_exc: Optional[Exception] = None

        if usdt_syms:
            sources = [
                ("binance", binance_ticker_24hr),
                ("bybit", bybit_ticker_24hr),
                ("coindcx", coindcx_ticker_24hr),
                ("kraken", kraken_ticker_24hr),
                ("kucoin", kucoin_ticker_24hr),
            ]
            found_usdt: Dict[str, Dict[str, Any]] = {}
            remaining = list(usdt_syms)
            for name, fn in sources:
                if _is_source_cooling(name) or not remaining:
                    continue
                try:
                    data = await fn(remaining)
                    if data:
                        sources_used.append(name)
                        for row in data:
                            sym_u = str(row.get("symbol", "")).upper()
                            if sym_u and sym_u not in found_usdt:
                                found_usdt[sym_u] = row
                        remaining = [s for s in remaining if s not in found_usdt]
                except Exception as e:
                    last_exc = e
                    _mark_source_failed(name, e)
            results.extend(found_usdt.values())

        if inr_syms:
            try:
                inr_rows = await coindcx_ticker_24hr(inr_syms)
                if inr_rows:
                    sources_used.append("coindcx_inr")
                    results.extend(inr_rows)
                found_inr_set = {str(r.get("symbol", "")).upper() for r in inr_rows}
                missing_inr = [s for s in inr_syms if s not in found_inr_set]
            except Exception as e:
                last_exc = e
                missing_inr = list(inr_syms)

            # Synthesize INR quote from live USDT ticker * live USDTINR rate for any missing coin
            if missing_inr:
                fx = await get_usdt_inr_rate()
                proxy_usdt = [s[:-3] + "USDT" for s in missing_inr]
                try:
                    u_rows, u_src = await ticker_24hr(proxy_usdt, ttl=max(ttl, 5.0))
                    u_map = {str(r.get("symbol", "")).upper(): r for r in u_rows}
                    for sym_i in missing_inr:
                        base_u = sym_i[:-3] + "USDT"
                        ur = u_map.get(base_u)
                        if ur and float(ur.get("lastPrice") or 0) > 0:
                            results.append({
                                "symbol": sym_i,
                                "lastPrice": round(float(ur["lastPrice"]) * fx, 4),
                                "openPrice": round(float(ur.get("openPrice") or ur["lastPrice"]) * fx, 4),
                                "priceChange": round(float(ur.get("priceChange") or 0) * fx, 4),
                                "priceChangePercent": float(ur.get("priceChangePercent") or 0),
                                "quoteVolume": float(ur.get("quoteVolume") or 0) * fx,
                                "highPrice": round(float(ur.get("highPrice") or ur["lastPrice"]) * fx, 4),
                                "lowPrice": round(float(ur.get("lowPrice") or ur["lastPrice"]) * fx, 4),
                                "bidPrice": round(float(ur.get("bidPrice") or ur["lastPrice"]) * fx, 4),
                                "askPrice": round(float(ur.get("askPrice") or ur["lastPrice"]) * fx, 4),
                            })
                    if u_src and "fx_inr" not in sources_used:
                        sources_used.append(f"{u_src}_fx_inr")
                except Exception as e:
                    last_exc = e

        if not results:
            raise last_exc if last_exc else RuntimeError("All ticker sources failed")

        src_label = "+".join(dict.fromkeys(sources_used)) or "live"
        if ttl < 20.0:
            _CACHE.set(live_key, (results, src_label), ttl=ttl)
        _CACHE.set(cache_key, (results, src_label), ttl=max(ttl, 20.0))
        return results, src_label

    return await _coalesced(f"ticker:{sorted_key}:{int(ttl < 20.0)}", _fetch)


# ─── Unified National + International Coins Catalog ────────────────────────

def _is_valid_binance_usdt(sym: str) -> bool:
    if not sym.endswith("USDT") or len(sym) <= 4:
        return False
    base = sym[:-4]
    if base.endswith(("UP", "DOWN", "BULL", "BEAR")):
        return False
    return base.isalnum()


async def get_all_coins_catalog(
    scope: str = "all",
    search: Optional[str] = None,
    limit: int = 250,
    ttl: float = 15.0,
) -> Dict[str, Any]:
    """
    Build unified catalog of ALL live International (USDT) + National India (INR) coins.
    Returns entries sorted by 24h liquidity / market relevance.
    """
    scope_norm = str(scope or "all").strip().lower()
    cache_key = "unified-coins-catalog"
    cached = _CACHE.get(cache_key)

    async def _build_catalog():
        existing = _CACHE.get(cache_key)
        if existing is not None:
            return existing

        cg_rows: List[Dict[str, Any]] = []
        bn_rows: List[Dict[str, Any]] = []
        dcx_rows: List[Dict[str, Any]] = []
        dcx_details: Dict[str, Dict[str, Any]] = {}

        res = await asyncio.gather(
            coingecko_markets(vs_currency="usd", per_page=250),
            binance_all_tickers_24hr(ttl=15.0),
            coindcx_raw_tickers(ttl=10.0),
            coindcx_markets_details(ttl=600.0),
            return_exceptions=True,
        )
        if isinstance(res[0], list):
            cg_rows = res[0]
        if isinstance(res[1], list):
            bn_rows = res[1]
        if isinstance(res[2], list):
            dcx_rows = res[2]
        if isinstance(res[3], dict):
            dcx_details = res[3]

        cg_by_base: Dict[str, Dict[str, Any]] = {}
        for c in cg_rows:
            base = str(c.get("symbol") or "").upper()
            if base and base not in cg_by_base:
                cg_by_base[base] = c

        items: Dict[str, Dict[str, Any]] = {}

        # 1. International (Binance Spot USDT pairs, falling back to Bybit Spot if Binance unreachable)
        intl_source_name = "Binance Global"
        if not bn_rows:
            try:
                raw_bybit = await bybit_all_tickers_24hr(ttl=15.0)
                if raw_bybit:
                    intl_source_name = "Bybit Global"
                    bn_rows = [
                        {
                            "symbol": r.get("symbol"),
                            "lastPrice": r.get("lastPrice"),
                            "openPrice": r.get("prevPrice24h") or r.get("lastPrice"),
                            "priceChange": float(r.get("lastPrice") or 0) - float(r.get("prevPrice24h") or r.get("lastPrice") or 0),
                            "priceChangePercent": float(r.get("price24hPcnt") or 0) * 100.0,
                            "quoteVolume": r.get("turnover24h"),
                            "highPrice": r.get("highPrice24h") or r.get("lastPrice"),
                            "lowPrice": r.get("lowPrice24h") or r.get("lastPrice"),
                            "bidPrice": r.get("bid1Price") or r.get("lastPrice"),
                            "askPrice": r.get("ask1Price") or r.get("lastPrice"),
                        }
                        for r in raw_bybit
                    ]
            except Exception:
                pass

        for r in bn_rows:
            sym = str(r.get("symbol") or "").upper()
            if not _is_valid_binance_usdt(sym):
                continue
            last = float(r.get("lastPrice") or 0)
            vol = float(r.get("quoteVolume") or 0)
            if last <= 0 or vol <= 0:
                continue
            base = sym[:-4]
            cg = cg_by_base.get(base, {})
            items[sym] = {
                "symbol": sym,
                "base": base.lower(),
                "base_upper": base,
                "quote": "USDT",
                "scope": "INTERNATIONAL",
                "exchange": intl_source_name,
                "coingecko_id": cg.get("id") or SYMBOL_TO_COINGECKO.get(sym, base.lower()),
                "name": cg.get("name") or base,
                "image": cg.get("image"),
                "market_cap_rank": cg.get("market_cap_rank"),
                "price": last,
                "open_price": float(r.get("openPrice") or last),
                "price_change": float(r.get("priceChange") or 0),
                "price_change_percent": float(r.get("priceChangePercent") or 0),
                "high_24h": float(r.get("highPrice") or last),
                "low_24h": float(r.get("lowPrice") or last),
                "volume_24h": vol,
                "bid": float(r.get("bidPrice") or last),
                "ask": float(r.get("askPrice") or last),
            }

        # Supplement International USDT pairs from CoinDCX USDT markets if missing from Binance
        for r in dcx_rows:
            mkt = str(r.get("market") or "").upper()
            if not mkt.endswith("USDT") or mkt in items:
                continue
            last = float(r.get("last_price") or 0)
            if last <= 0:
                continue
            base = mkt[:-4]
            if not base.isalnum():
                continue
            cg = cg_by_base.get(base, {})
            meta = dcx_details.get(mkt, {})
            norm = _normalize_coindcx_row(r)
            items[mkt] = {
                "symbol": mkt,
                "base": base.lower(),
                "base_upper": base,
                "quote": "USDT",
                "scope": "INTERNATIONAL",
                "exchange": "Global Spot",
                "coingecko_id": cg.get("id") or SYMBOL_TO_COINGECKO.get(mkt, base.lower()),
                "name": meta.get("target_currency_name") or cg.get("name") or base,
                "image": cg.get("image"),
                "market_cap_rank": cg.get("market_cap_rank"),
                "price": norm["lastPrice"],
                "open_price": norm["openPrice"],
                "price_change": norm["priceChange"],
                "price_change_percent": norm["priceChangePercent"],
                "high_24h": norm["highPrice"],
                "low_24h": norm["lowPrice"],
                "volume_24h": norm["quoteVolume"],
                "bid": norm["bidPrice"],
                "ask": norm["askPrice"],
            }

        # 2. National India (CoinDCX INR pairs — all live Indian Rupee markets)
        usdt_inr_fx = await get_usdt_inr_rate()
        for r in dcx_rows:
            mkt = str(r.get("market") or "").upper()
            if not mkt.endswith("INR"):
                continue
            last = float(r.get("last_price") or 0)
            if last <= 0:
                continue
            base = mkt[:-3]
            if not base.isalnum():
                continue
            cg = cg_by_base.get(base, {})
            meta = dcx_details.get(mkt, {})
            norm = _normalize_coindcx_row(r)
            items[mkt] = {
                "symbol": mkt,
                "base": base.lower(),
                "base_upper": base,
                "quote": "INR",
                "scope": "NATIONAL",
                "exchange": "India INR (CoinDCX)",
                "coindcx_pair": meta.get("pair") or f"I-{base}_INR",
                "coingecko_id": cg.get("id") or base.lower(),
                "name": meta.get("target_currency_name") or cg.get("name") or base,
                "image": cg.get("image"),
                "market_cap_rank": cg.get("market_cap_rank"),
                "price": norm["lastPrice"],
                "open_price": norm["openPrice"],
                "price_change": norm["priceChange"],
                "price_change_percent": norm["priceChangePercent"],
                "high_24h": norm["highPrice"],
                "low_24h": norm["lowPrice"],
                "volume_24h": norm["quoteVolume"],
                "volume_usd_approx": norm["quoteVolume"] / max(usdt_inr_fx, 1.0),
                "bid": norm["bidPrice"],
                "ask": norm["askPrice"],
            }

        # 3. Ensure static defaults always appear even if upstream live fetches partially failed
        for cg_id, sym in DEFAULT_SYMBOLS.items():
            if sym not in items:
                base = sym[:-4]
                cg = cg_by_base.get(base, {})
                items[sym] = {
                    "symbol": sym,
                    "base": base.lower(),
                    "base_upper": base,
                    "quote": "USDT",
                    "scope": "INTERNATIONAL",
                    "exchange": "Global Spot",
                    "coingecko_id": cg.get("id") or cg_id,
                    "name": cg.get("name") or cg_id.replace("-", " ").title(),
                    "image": cg.get("image"),
                    "market_cap_rank": cg.get("market_cap_rank"),
                    "price": float(cg.get("current_price") or 0),
                    "open_price": float(cg.get("current_price") or 0),
                    "price_change": 0.0,
                    "price_change_percent": float(cg.get("price_change_percentage_24h") or 0),
                    "high_24h": float(cg.get("high_24h") or 0),
                    "low_24h": float(cg.get("low_24h") or 0),
                    "volume_24h": float(cg.get("total_volume") or 0),
                    "bid": float(cg.get("current_price") or 0),
                    "ask": float(cg.get("current_price") or 0),
                }

        all_list = list(items.values())
        all_list.sort(
            key=lambda x: (
                float(x.get("volume_usd_approx") if x["quote"] == "INR" else (x.get("volume_24h") or 0)),
                -(x.get("market_cap_rank") or 99999),
            ),
            reverse=True,
        )
        built = {
            "items": all_list,
            "total_count": len(all_list),
            "international_count": sum(1 for x in all_list if x["scope"] == "INTERNATIONAL"),
            "national_count": sum(1 for x in all_list if x["scope"] == "NATIONAL"),
        }
        _CACHE.set(cache_key, built, ttl=max(ttl, 15.0))
        return built

    if cached is None:
        cached = await _coalesced(cache_key, _build_catalog)

    rows = cached["items"]
    if scope_norm == "national":
        rows = [r for r in rows if r["scope"] == "NATIONAL"]
    elif scope_norm == "international":
        rows = [r for r in rows if r["scope"] == "INTERNATIONAL"]

    if search and search.strip():
        q = search.strip().lower()
        rows = [
            r for r in rows
            if q in r["symbol"].lower()
            or q in r["name"].lower()
            or q in r["base"]
            or q in r["quote"].lower()
        ]

    up_cnt = sum(1 for r in rows if float(r.get("price_change_percent") or 0) >= 0)
    down_cnt = len(rows) - up_cnt
    pct_rows = [r for r in rows if r.get("price_change_percent") is not None]
    top_gainer = max(pct_rows, key=lambda x: float(x.get("price_change_percent") or 0), default=None)
    top_loser = min(pct_rows, key=lambda x: float(x.get("price_change_percent") or 0), default=None)
    top_vol = max(rows, key=lambda x: float(x.get("volume_usd_approx") if x.get("quote") == "INR" else (x.get("volume_24h") or 0)), default=None)
    breadth = {
        "up": up_cnt,
        "down": down_cnt,
        "total": len(rows),
        "up_pct": round((up_cnt / len(rows)) * 100, 1) if rows else 50.0,
        "top_gainer": (
            {"symbol": top_gainer["symbol"], "name": top_gainer["name"], "pct": float(top_gainer["price_change_percent"]), "price": float(top_gainer.get("price") or 0)}
            if top_gainer else None
        ),
        "top_loser": (
            {"symbol": top_loser["symbol"], "name": top_loser["name"], "pct": float(top_loser["price_change_percent"]), "price": float(top_loser.get("price") or 0)}
            if top_loser else None
        ),
        "top_volume": (
            {"symbol": top_vol["symbol"], "name": top_vol["name"], "volume": float(top_vol.get("volume_24h") or 0)}
            if top_vol else None
        ),
    }

    return {
        "coins": rows[: max(1, min(limit, 2000))],
        "filtered_count": len(rows),
        "total_count": cached["total_count"],
        "international_count": cached["international_count"],
        "national_count": cached["national_count"],
        "breadth": breadth,
    }


# ─── Klines (OHLCV) ────────────────────────────────────────────────────────

async def binance_klines(symbol: str, interval: str, limit: int) -> pd.DataFrame:
    api_symbol = "POLUSDT" if symbol.upper() == "MATICUSDT" else symbol.upper()
    url = f"{BINANCE_BASE}/klines"
    data = await _get_json(url, {"symbol": api_symbol, "interval": interval, "limit": limit}, attempts=2)
    cols = ["open_time", "open", "high", "low", "close", "volume", "close_time",
            "qav", "num_trades", "taker_base", "taker_quote", "ignore"]
    df = pd.DataFrame(data, columns=cols)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms")
    df["close_time"] = pd.to_datetime(df["close_time"], unit="ms")
    return df[["open_time", "open", "high", "low", "close", "volume", "close_time"]]


async def bybit_klines(symbol: str, interval: str, limit: int) -> pd.DataFrame:
    bi = BYBIT_INTERVAL.get(interval, "60")
    data = await _get_json(f"{BYBIT_BASE}/market/kline",
                           {"category": "spot", "symbol": symbol, "interval": bi, "limit": min(limit, 1000)}, attempts=2)
    rows = list(reversed(data.get("result", {}).get("list", []) if isinstance(data, dict) else []))
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows, columns=["open_time", "open", "high", "low", "close", "volume", "turnover"])
    df["open_time"] = pd.to_datetime(df["open_time"].astype(np.int64), unit="ms")
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df["close_time"] = df["open_time"]
    return df[["open_time", "open", "high", "low", "close", "volume", "close_time"]]


async def kraken_klines(symbol: str, interval: str, limit: int) -> pd.DataFrame:
    ki = KRAKEN_INTERVAL.get(interval, 60)
    data = await _get_json(f"{KRAKEN_BASE}/OHLC", {"pair": to_kraken_pair(symbol), "interval": ki}, attempts=2)
    if data.get("error"):
        raise RuntimeError(f"Kraken: {data['error']}")
    result = data.get("result", {})
    rows: List[Any] = []
    for k, v in result.items():
        if k == "last":
            continue
        rows = v
        break
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows, columns=["open_time", "open", "high", "low", "close", "vwap", "volume", "count"])
    df["open_time"] = pd.to_datetime(df["open_time"].astype(np.int64), unit="s")
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df["close_time"] = df["open_time"]
    df = df.tail(limit).reset_index(drop=True)
    return df[["open_time", "open", "high", "low", "close", "volume", "close_time"]]


async def kucoin_klines(symbol: str, interval: str, limit: int) -> pd.DataFrame:
    ki = KUCOIN_INTERVAL.get(interval, "1hour")
    data = await _get_json(f"{KUCOIN_BASE}/market/candles", {"symbol": to_kucoin_pair(symbol), "type": ki}, attempts=2)
    rows = data.get("data", []) if isinstance(data, dict) else []
    if not rows:
        return pd.DataFrame()
    rows = list(reversed(rows))
    df = pd.DataFrame(rows, columns=["open_time", "open", "close", "high", "low", "volume", "turnover"])
    df["open_time"] = pd.to_datetime(df["open_time"].astype(np.int64), unit="s")
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df["close_time"] = df["open_time"]
    df = df.tail(limit).reset_index(drop=True)
    return df[["open_time", "open", "high", "low", "close", "volume", "close_time"]]


async def coindcx_klines(symbol: str, interval: str, limit: int) -> pd.DataFrame:
    details = await coindcx_markets_details()
    meta = details.get(symbol.upper(), {})
    base, quote = parse_symbol_parts(symbol)
    pair = meta.get("pair")
    if not pair:
        prefix = "I" if quote == "INR" else "B"
        pair = f"{prefix}-{base}_{quote}"
    ci = COINDCX_INTERVAL.get(interval, "1h")
    rows = await _get_json(
        f"{COINDCX_PUBLIC}/candles",
        {"pair": pair, "interval": ci, "limit": min(limit, 500)},
        attempts=2,
        timeout=8.0,
    )
    if not isinstance(rows, list) or not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["open_time"] = pd.to_datetime(df["time"].astype(np.int64), unit="ms")
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df["close_time"] = df["open_time"]
    df = df.sort_values("open_time").tail(limit).reset_index(drop=True)
    return df[["open_time", "open", "high", "low", "close", "volume", "close_time"]]


async def get_klines(symbol: str, interval: str = "1h", limit: int = 200, ttl: float = 15.0) -> Tuple[pd.DataFrame, str]:
    """Cascading OHLCV loader supporting International (*USDT) and National India (*INR) coins."""
    symbol = str(symbol or "").strip().upper().replace("/", "").replace("-", "")
    cache_key = f"kl:{symbol}:{interval}:{limit}"
    if ttl >= 15.0:
        cached = _CACHE.get(cache_key)
        if cached is not None:
            df, src = cached
            return df, src
    else:
        live_cached = _CACHE.get(f"kl-live:{symbol}:{interval}:{limit}")
        if live_cached is not None:
            df, src = live_cached
            return df, src

    async def _fetch_klines():
        last_exc = None

        # National INR path: try CoinDCX native INR candles first, else derive cleanly from USDT pair * INR FX
        if symbol.endswith("INR"):
            try:
                df = await coindcx_klines(symbol, interval, limit)
                if df is not None and len(df) > 0:
                    if ttl < 15.0:
                        _CACHE.set(f"kl-live:{symbol}:{interval}:{limit}", (df, "coindcx_inr"), ttl=ttl)
                    _CACHE.set(cache_key, (df, "coindcx_inr"), ttl=max(ttl, 15.0))
                    return df, "coindcx_inr"
            except Exception as e:
                last_exc = e

            base_usdt = symbol[:-3] + "USDT"
            try:
                df_u, src_u = await get_klines(base_usdt, interval, limit, ttl=ttl)
                if df_u is not None and len(df_u) > 0:
                    fx = await get_usdt_inr_rate()
                    df_scaled = df_u.copy()
                    for col in ["open", "high", "low", "close"]:
                        df_scaled[col] = df_scaled[col] * fx
                    src_label = f"{src_u}_inr"
                    if ttl < 15.0:
                        _CACHE.set(f"kl-live:{symbol}:{interval}:{limit}", (df_scaled, src_label), ttl=ttl)
                    _CACHE.set(cache_key, (df_scaled, src_label), ttl=max(ttl, 15.0))
                    return df_scaled, src_label
            except Exception as e:
                last_exc = e

            raise last_exc if last_exc else RuntimeError(f"INR klines unavailable for {symbol}")

        # International USDT path
        sources = [
            ("binance", binance_klines),
            ("bybit", bybit_klines),
            ("coindcx", coindcx_klines),
            ("kraken", kraken_klines),
            ("kucoin", kucoin_klines),
        ]
        for name, fn in sources:
            if _is_source_cooling(name):
                continue
            try:
                df = await fn(symbol, interval, limit)
                if df is not None and len(df) > 0:
                    if ttl < 15.0:
                        _CACHE.set(f"kl-live:{symbol}:{interval}:{limit}", (df, name), ttl=ttl)
                    _CACHE.set(cache_key, (df, name), ttl=max(ttl, 15.0))
                    return df, name
            except Exception as e:
                last_exc = e
                _mark_source_failed(name, e)

        # Alias fallback (e.g., legacy MATICUSDT -> POLUSDT if an exchange completed rebranding)
        if symbol == "MATICUSDT":
            return await get_klines("POLUSDT", interval, limit, ttl=ttl)

        raise last_exc if last_exc else RuntimeError(f"All kline sources failed for {symbol}")

    return await _coalesced(f"{cache_key}:{int(ttl < 15.0)}", _fetch_klines)


def klines_to_records(df: pd.DataFrame) -> List[Dict[str, Any]]:
    if df is None or df.empty:
        return []
    ts_utc = pd.to_datetime(df["open_time"], utc=True)
    epoch = pd.Timestamp("1970-01-01", tz="UTC")
    times = ((ts_utc - epoch) // pd.Timedelta("1s")).astype("int64").tolist()
    return [
        {
            "time": int(t),
            "open": float(o),
            "high": float(h),
            "low": float(l),
            "close": float(c),
            "volume": float(v),
        }
        for t, o, h, l, c, v in zip(
            times,
            df["open"].to_numpy(dtype=float).tolist(),
            df["high"].to_numpy(dtype=float).tolist(),
            df["low"].to_numpy(dtype=float).tolist(),
            df["close"].to_numpy(dtype=float).tolist(),
            df["volume"].to_numpy(dtype=float).tolist(),
        )
    ]


# ─── Real Order Book & Recent Trades (zero simulated data) ─────────────────

async def get_order_book(symbol: str, limit: int = 15) -> Dict[str, Any]:
    sym = symbol.strip().upper().replace("/", "").replace("-", "")
    lim = max(5, min(int(limit or 15), 50))
    base, quote = parse_symbol_parts(sym)

    if quote == "INR":
        try:
            details = await coindcx_markets_details()
            pair = details.get(sym, {}).get("pair") or f"I-{base}_{quote}"
            data = await _get_json(f"{COINDCX_PUBLIC}/orderbook", {"pair": pair}, attempts=1, timeout=6.0)
            bids_raw = data.get("bids") or {}
            asks_raw = data.get("asks") or {}
            bids = sorted([[float(p), float(q)] for p, q in bids_raw.items()], key=lambda x: -x[0])[:lim]
            asks = sorted([[float(p), float(q)] for p, q in asks_raw.items()], key=lambda x: x[0])[:lim]
            if bids or asks:
                return {"available": True, "source": "coindcx", "symbol": sym, "bids": bids, "asks": asks, "timestamp": int(time.time() * 1000)}
        except Exception:
            pass
        return {"available": False, "source": None, "symbol": sym, "bids": [], "asks": [], "reason": "Live INR order book unavailable for this pair right now."}

    sources = [("bybit", "bybit"), ("binance", "binance"), ("kucoin", "kucoin")]
    for name in [s[0] for s in sources]:
        if _is_source_cooling(name):
            continue
        try:
            if name == "bybit":
                data = await _get_json(f"{BYBIT_BASE}/market/orderbook", {"category": "spot", "symbol": sym, "limit": lim}, attempts=1, timeout=5.0)
                res = data.get("result") or {}
                bids = [[float(p), float(q)] for p, q in (res.get("b") or [])[:lim]]
                asks = [[float(p), float(q)] for p, q in (res.get("a") or [])[:lim]]
                if bids or asks:
                    return {"available": True, "source": "bybit", "symbol": sym, "bids": bids, "asks": asks, "timestamp": int(time.time() * 1000)}
            elif name == "binance":
                data = await _get_json(f"{BINANCE_BASE}/depth", {"symbol": sym, "limit": min(lim, 20)}, attempts=1, timeout=5.0)
                bids = [[float(p), float(q)] for p, q in (data.get("bids") or [])[:lim]]
                asks = [[float(p), float(q)] for p, q in (data.get("asks") or [])[:lim]]
                if bids or asks:
                    return {"available": True, "source": "binance", "symbol": sym, "bids": bids, "asks": asks, "timestamp": int(time.time() * 1000)}
            elif name == "kucoin":
                data = await _get_json(f"{KUCOIN_BASE}/market/orderbook/level2_20", {"symbol": to_kucoin_pair(sym)}, attempts=1, timeout=5.0)
                res = data.get("data") or {}
                bids = [[float(p), float(q)] for p, q in (res.get("bids") or [])[:lim]]
                asks = [[float(p), float(q)] for p, q in (res.get("asks") or [])[:lim]]
                if bids or asks:
                    return {"available": True, "source": "kucoin", "symbol": sym, "bids": bids, "asks": asks, "timestamp": int(time.time() * 1000)}
        except Exception as e:
            _mark_source_failed(name, e)
    return {"available": False, "source": None, "symbol": sym, "bids": [], "asks": [], "reason": "Live order book temporarily unavailable from exchange feeds."}


async def get_recent_trades(symbol: str, limit: int = 25) -> Dict[str, Any]:
    sym = symbol.strip().upper().replace("/", "").replace("-", "")
    lim = max(5, min(int(limit or 25), 50))
    base, quote = parse_symbol_parts(sym)

    if quote == "INR":
        try:
            details = await coindcx_markets_details()
            pair = details.get(sym, {}).get("pair") or f"I-{base}_{quote}"
            rows = await _get_json(f"{COINDCX_PUBLIC}/trade_history", {"pair": pair, "limit": lim}, attempts=1, timeout=6.0)
            if isinstance(rows, list) and rows:
                trades = [
                    {
                        "id": f"{r.get('T', i)}-{r.get('p')}",
                        "price": float(r.get("p") or 0),
                        "qty": float(r.get("q") or 0),
                        "side": "sell" if r.get("m") else "buy",
                        "time": int(r.get("T") or int(time.time() * 1000)),
                    }
                    for i, r in enumerate(rows[:lim])
                ]
                return {"available": True, "source": "coindcx", "symbol": sym, "trades": trades, "timestamp": int(time.time() * 1000)}
        except Exception:
            pass
        return {"available": False, "source": None, "symbol": sym, "trades": [], "reason": "Recent INR trade tape unavailable for this pair right now."}

    for name in ("bybit", "binance", "kucoin"):
        if _is_source_cooling(name):
            continue
        try:
            if name == "bybit":
                data = await _get_json(f"{BYBIT_BASE}/market/recent-trade", {"category": "spot", "symbol": sym, "limit": lim}, attempts=1, timeout=5.0)
                rows = (data.get("result") or {}).get("list") or []
                if rows:
                    trades = [
                        {
                            "id": str(r.get("execId") or i),
                            "price": float(r.get("price") or 0),
                            "qty": float(r.get("size") or 0),
                            "side": str(r.get("side") or "Buy").lower(),
                            "time": int(r.get("time") or int(time.time() * 1000)),
                        }
                        for i, r in enumerate(rows[:lim])
                    ]
                    return {"available": True, "source": "bybit", "symbol": sym, "trades": trades, "timestamp": int(time.time() * 1000)}
            elif name == "binance":
                rows = await _get_json(f"{BINANCE_BASE}/trades", {"symbol": sym, "limit": lim}, attempts=1, timeout=5.0)
                if isinstance(rows, list) and rows:
                    trades = [
                        {
                            "id": str(r.get("id") or i),
                            "price": float(r.get("price") or 0),
                            "qty": float(r.get("qty") or 0),
                            "side": "sell" if r.get("isBuyerMaker") else "buy",
                            "time": int(r.get("time") or int(time.time() * 1000)),
                        }
                        for i, r in enumerate(reversed(rows[-lim:]))
                    ]
                    return {"available": True, "source": "binance", "symbol": sym, "trades": trades, "timestamp": int(time.time() * 1000)}
            elif name == "kucoin":
                data = await _get_json(f"{KUCOIN_BASE}/market/histories", {"symbol": to_kucoin_pair(sym)}, attempts=1, timeout=5.0)
                rows = data.get("data") or []
                if rows:
                    trades = [
                        {
                            "id": str(r.get("sequence") or i),
                            "price": float(r.get("price") or 0),
                            "qty": float(r.get("size") or 0),
                            "side": str(r.get("side") or "buy").lower(),
                            "time": int(int(r.get("time") or 0) // 1_000_000) or int(time.time() * 1000),
                        }
                        for i, r in enumerate(rows[:lim])
                    ]
                    return {"available": True, "source": "kucoin", "symbol": sym, "trades": trades, "timestamp": int(time.time() * 1000)}
        except Exception as e:
            _mark_source_failed(name, e)
    return {"available": False, "source": None, "symbol": sym, "trades": [], "reason": "Recent trades temporarily unavailable from exchange feeds."}


# ─── Backtest Historical Market Data & Multi-Asset Providers ──────────────────

YAHOO_CHART_BASE = "https://query1.finance.yahoo.com/v8/finance/chart"

INTERVAL_SECONDS: Dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
    "1w": 604800,
}

BACKTEST_MARKET_CATALOG: Dict[str, Dict[str, Any]] = {
    "crypto_global": {
        "label": "Cryptocurrency (Global USDT)",
        "currency": "USD",
        "exchanges": [
            {"id": "auto", "label": "Auto (Bybit / Binance / KuCoin / Kraken)"},
            {"id": "bybit", "label": "Bybit Spot"},
            {"id": "binance", "label": "Binance Spot"},
            {"id": "kucoin", "label": "KuCoin Spot"},
            {"id": "kraken", "label": "Kraken Spot"},
        ],
        "timeframes": ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"],
        "symbols": [
            {"symbol": "BTCUSDT", "name": "Bitcoin"},
            {"symbol": "ETHUSDT", "name": "Ethereum"},
            {"symbol": "SOLUSDT", "name": "Solana"},
            {"symbol": "BNBUSDT", "name": "BNB"},
            {"symbol": "XRPUSDT", "name": "XRP"},
            {"symbol": "ADAUSDT", "name": "Cardano"},
            {"symbol": "DOGEUSDT", "name": "Dogecoin"},
            {"symbol": "AVAXUSDT", "name": "Avalanche"},
            {"symbol": "LINKUSDT", "name": "Chainlink"},
            {"symbol": "UNIUSDT", "name": "Uniswap"},
        ],
    },
    "crypto_india": {
        "label": "Cryptocurrency (India INR)",
        "currency": "INR",
        "exchanges": [
            {"id": "auto", "label": "Auto (CoinDCX INR + Live FX fallback)"},
            {"id": "coindcx", "label": "CoinDCX Direct INR"},
        ],
        "timeframes": ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"],
        "symbols": [
            {"symbol": "BTCINR", "name": "Bitcoin / INR"},
            {"symbol": "ETHINR", "name": "Ethereum / INR"},
            {"symbol": "SOLINR", "name": "Solana / INR"},
            {"symbol": "BNBINR", "name": "BNB / INR"},
            {"symbol": "XRPINR", "name": "XRP / INR"},
            {"symbol": "ADAINR", "name": "Cardano / INR"},
            {"symbol": "POLINR", "name": "Polygon / INR"},
            {"symbol": "DOGEINR", "name": "Dogecoin / INR"},
        ],
    },
    "indian_stocks": {
        "label": "Indian Stocks (NSE / BSE)",
        "currency": "INR",
        "exchanges": [
            {"id": "nse", "label": "NSE India (Yahoo Finance .NS)"},
            {"id": "bse", "label": "BSE India (Yahoo Finance .BO)"},
        ],
        "timeframes": ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"],
        "symbols": [
            {"symbol": "RELIANCE.NS", "name": "Reliance Industries"},
            {"symbol": "TCS.NS", "name": "Tata Consultancy Services"},
            {"symbol": "HDFCBANK.NS", "name": "HDFC Bank"},
            {"symbol": "INFY.NS", "name": "Infosys"},
            {"symbol": "ICICIBANK.NS", "name": "ICICI Bank"},
            {"symbol": "SBIN.NS", "name": "State Bank of India"},
            {"symbol": "BHARTIARTL.NS", "name": "Bharti Airtel"},
            {"symbol": "ITC.NS", "name": "ITC Limited"},
            {"symbol": "LT.NS", "name": "Larsen & Toubro"},
            {"symbol": "KOTAKBANK.NS", "name": "Kotak Mahindra Bank"},
            {"symbol": "^NSEI", "name": "NIFTY 50 Index"},
            {"symbol": "^BSESN", "name": "BSE SENSEX Index"},
        ],
    },
    "global_equities": {
        "label": "Global Stocks, ETFs & Commodities",
        "currency": "USD",
        "exchanges": [
            {"id": "yahoo", "label": "US & Global Markets (Yahoo Finance)"},
        ],
        "timeframes": ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"],
        "symbols": [
            {"symbol": "AAPL", "name": "Apple Inc."},
            {"symbol": "MSFT", "name": "Microsoft Corp."},
            {"symbol": "NVDA", "name": "NVIDIA Corp."},
            {"symbol": "GOOGL", "name": "Alphabet Inc."},
            {"symbol": "TSLA", "name": "Tesla Inc."},
            {"symbol": "SPY", "name": "SPDR S&P 500 ETF"},
            {"symbol": "QQQ", "name": "Invesco QQQ Trust"},
            {"symbol": "GC=F", "name": "Gold Futures"},
        ],
    },
}


def get_backtest_markets_metadata() -> Dict[str, Any]:
    """Return supported backtest markets, exchanges, timeframes, symbols, and provider notes."""
    return {
        "markets": BACKTEST_MARKET_CATALOG,
        "provider_notes": {
            "crypto": "Live historical OHLCV via Bybit/Binance/CoinDCX/Kraken/KuCoin REST APIs (paginated up to 3,000 bars).",
            "stocks": "Indian NSE/BSE & Global equities retrieved via Yahoo Finance Chart API (1m: max 7d, 5m-4h: max 60d, 1d/1w: multi-year).",
            "broker_note": "Zerodha/Upstox tick-level NSE futures require configured broker API credentials; Yahoo Finance supplies cash-equity OHLCV.",
        },
    }


def _parse_date_bounds(
    start_date: Optional[str],
    end_date: Optional[str],
    interval: str,
    limit: int,
) -> Tuple[Optional[int], Optional[int]]:
    step_s = INTERVAL_SECONDS.get(interval, 3600)
    end_ms: Optional[int] = None
    start_ms: Optional[int] = None

    if end_date:
        s = str(end_date).strip()
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if len(s) == 10:  # YYYY-MM-DD -> end of day UTC
            dt = dt.replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
        elif dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        end_ms = int(dt.timestamp() * 1000)

    if start_date:
        s = str(start_date).strip()
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        start_ms = int(dt.timestamp() * 1000)
        if end_ms is None:
            end_ms = int(datetime.now(tz=timezone.utc).timestamp() * 1000)
        if start_ms >= end_ms:
            raise ValueError("Start date must be earlier than end date")
    elif end_ms is not None:
        start_ms = end_ms - max(10, limit) * step_s * 1000

    return start_ms, end_ms


def _clean_ohlcv_df(df: pd.DataFrame) -> Tuple[pd.DataFrame, int]:
    """Deduplicate, sort chronologically, and drop invalid/non-positive bars cleanly."""
    if df is None or df.empty:
        return pd.DataFrame(), 0
    raw_len = len(df)
    clean = df.copy()
    for c in ["open", "high", "low", "close", "volume"]:
        clean[c] = pd.to_numeric(clean[c], errors="coerce")
    clean = clean.dropna(subset=["open_time", "open", "high", "low", "close"])
    clean = clean[(clean["open"] > 0) & (clean["high"] > 0) & (clean["low"] > 0) & (clean["close"] > 0)]
    clean["volume"] = clean["volume"].fillna(0.0)
    clean = clean.sort_values("open_time").drop_duplicates(subset=["open_time"], keep="last").reset_index(drop=True)
    if "close_time" not in clean.columns:
        clean["close_time"] = clean["open_time"]
    return clean[["open_time", "open", "high", "low", "close", "volume", "close_time"]], max(0, raw_len - len(clean))


def validate_ohlcv_completeness(
    df: pd.DataFrame,
    interval: str,
    market_type: str,
    dropped_invalid: int = 0,
) -> Dict[str, Any]:
    """Audit historical dataset completeness, actual timestamps, and missing candle gaps."""
    if df is None or df.empty:
        return {
            "candle_count": 0,
            "actual_start": None,
            "actual_end": None,
            "missing_gaps": 0,
            "max_gap_bars": 0,
            "dropped_invalid_rows": int(dropped_invalid),
            "is_complete": False,
            "note": "No historical candles returned.",
        }
    times = pd.to_datetime(df["open_time"], utc=True)
    diffs = times.diff().dt.total_seconds().dropna()
    step_s = INTERVAL_SECONDS.get(interval, 3600)
    # Stocks trade ~6.5h/day + weekends/holidays, so only count large breaks on crypto 24/7 as missing bar gaps cleanly
    gap_threshold_s = step_s * (2.5 if market_type.startswith("crypto") else (72.0 if interval in ("1d", "1w") else 96.0))
    gap_series = diffs[diffs > gap_threshold_s]
    gap_count = int(len(gap_series))
    max_gap_bars = int(max(0.0, (float(gap_series.max()) / step_s) - 1)) if gap_count > 0 else 0
    actual_start = times.iloc[0].isoformat()
    actual_end = times.iloc[-1].isoformat()
    return {
        "candle_count": int(len(df)),
        "actual_start": actual_start,
        "actual_end": actual_end,
        "missing_gaps": gap_count,
        "max_gap_bars": max_gap_bars,
        "dropped_invalid_rows": int(dropped_invalid),
        "is_complete": gap_count == 0 and dropped_invalid == 0,
        "note": (
            "Chronological data verified — no missing candle gaps."
            if gap_count == 0
            else f"Detected {gap_count} timeline gap(s) (largest ~{max_gap_bars} bars) preserved without synthetic backfill."
        ),
    }


def _normalize_yahoo_symbol(symbol: str, market_type: str, exchange: str) -> str:
    raw = str(symbol or "").strip().upper()
    if not raw:
        return "RELIANCE.NS" if market_type == "indian_stocks" else "AAPL"
    if market_type == "indian_stocks":
        if raw.startswith("^") or raw.endswith(".NS") or raw.endswith(".BO"):
            return raw
        suffix = ".BO" if exchange == "bse" else ".NS"
        return f"{raw}{suffix}"
    return raw


async def yahoo_finance_klines(
    symbol: str,
    interval: str = "1d",
    start_ms: Optional[int] = None,
    end_ms: Optional[int] = None,
    limit: int = 500,
    market_type: str = "indian_stocks",
    exchange: str = "nse",
) -> Tuple[pd.DataFrame, str]:
    """Fetch genuine historical OHLCV data for Indian Stocks (.NS/.BO) & Global Equities via Yahoo Finance."""
    y_sym = _normalize_yahoo_symbol(symbol, market_type, exchange)
    yahoo_iv_map = {
        "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
        "1h": "1h", "4h": "1h", "1d": "1d", "1w": "1wk",
    }
    y_interval = yahoo_iv_map.get(interval, "1d")
    now_s = int(time.time())
    step_s = INTERVAL_SECONDS.get(interval, 86400)
    p2 = int(end_ms // 1000) if end_ms else now_s
    if start_ms:
        p1 = int(start_ms // 1000)
    else:
        lookback_bars = max(limit, 120) * (4 if interval == "4h" else 1)
        p1 = max(0, p2 - lookback_bars * (3600 if interval == "4h" else step_s) - 86400 * 7)

    # Guard Yahoo intraday limits transparently rather than failing mysteriously
    span_days = max(1, (p2 - p1) / 86400.0)
    if interval == "1m" and span_days > 7:
        raise ValueError("Yahoo Finance supports up to 7 days of 1m intraday stock history. Select a shorter date range or 15m/1h/1d timeframe.")
    if interval in {"5m", "15m", "30m", "1h", "4h"} and span_days > 59:
        p1_clamped = max(p1, p2 - 58 * 86400)
        if span_days > 65 and start_ms:
            raise ValueError(f"Yahoo Finance supports up to 60 days for {interval} stock intraday candles. Shorten the range or switch to 1d/1w.")
        p1 = p1_clamped

    data = await _get_json(
        f"{YAHOO_CHART_BASE}/{y_sym}",
        {"period1": p1, "period2": p2, "interval": y_interval, "events": "history"},
        attempts=2,
        timeout=12.0,
    )
    chart = (data or {}).get("chart") or {}
    if chart.get("error"):
        err_desc = (chart["error"] or {}).get("description") or str(chart["error"])
        raise RuntimeError(f"Equity data provider error for {y_sym}: {err_desc}")
    results = chart.get("result") or []
    if not results:
        raise RuntimeError(f"No historical market data found for '{y_sym}'. Verify symbol (e.g. RELIANCE.NS, TCS.NS, AAPL).")

    res0 = results[0]
    ts_list = res0.get("timestamp") or []
    quote = ((res0.get("indicators") or {}).get("quote") or [{}])[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    vols = quote.get("volume") or []

    rows = []
    for t, o, h, l, c, v in zip(ts_list, opens, highs, lows, closes, vols):
        if None in (t, o, h, l, c):
            continue
        rows.append({
            "open_time": pd.to_datetime(int(t), unit="s"),
            "open": float(o),
            "high": float(h),
            "low": float(l),
            "close": float(c),
            "volume": float(v or 0.0),
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return df, y_sym

    if interval == "4h":
        df = df.set_index("open_time").resample("4h").agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
        }).dropna().reset_index()

    df["close_time"] = df["open_time"]
    if not start_ms:
        df = df.tail(limit).reset_index(drop=True)
    return df[["open_time", "open", "high", "low", "close", "volume", "close_time"]], y_sym


async def _bybit_klines_range(
    symbol: str,
    interval: str,
    start_ms: Optional[int],
    end_ms: Optional[int],
    limit: int = 500,
    max_bars: int = 3000,
    cancel_check=None,
) -> pd.DataFrame:
    bi = BYBIT_INTERVAL.get(interval, "60")
    api_symbol = "POLUSDT" if symbol.upper() == "MATICUSDT" else symbol.upper()
    if start_ms is None and limit <= 1000:
        return await bybit_klines(api_symbol, interval, limit)

    all_rows: List[List[Any]] = []
    cursor_end = end_ms or int(time.time() * 1000)
    target = max_bars if start_ms is not None else min(limit, max_bars)

    for _ in range(6):
        if cancel_check and cancel_check():
            raise asyncio.CancelledError("Backtest cancelled during market data load")
        params: Dict[str, Any] = {
            "category": "spot",
            "symbol": api_symbol,
            "interval": bi,
            "limit": 1000,
            "end": int(cursor_end),
        }
        data = await _get_json(f"{BYBIT_BASE}/market/kline", params, attempts=2, timeout=10.0)
        batch = (data.get("result") or {}).get("list") or []
        if not batch:
            break
        all_rows.extend(batch)
        oldest_ms = min(int(r[0]) for r in batch)
        if start_ms is not None and oldest_ms <= start_ms:
            break
        if len(all_rows) >= target or len(batch) < 200:
            break
        cursor_end = oldest_ms - 1
        await asyncio.sleep(0.12)

    if not all_rows:
        return pd.DataFrame()
    df = pd.DataFrame(all_rows, columns=["open_time", "open", "high", "low", "close", "volume", "turnover"])
    df["ts_ms"] = df["open_time"].astype(np.int64)
    if start_ms is not None:
        df = df[df["ts_ms"] >= start_ms]
    if end_ms is not None:
        df = df[df["ts_ms"] <= end_ms]
    df["open_time"] = pd.to_datetime(df["ts_ms"], unit="ms")
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df["close_time"] = df["open_time"]
    df = df.sort_values("open_time").drop_duplicates(subset=["open_time"]).reset_index(drop=True)
    if start_ms is None:
        df = df.tail(target).reset_index(drop=True)
    return df[["open_time", "open", "high", "low", "close", "volume", "close_time"]]


async def _binance_klines_range(
    symbol: str,
    interval: str,
    start_ms: Optional[int],
    end_ms: Optional[int],
    limit: int = 500,
    max_bars: int = 3000,
    cancel_check=None,
) -> pd.DataFrame:
    api_symbol = "POLUSDT" if symbol.upper() == "MATICUSDT" else symbol.upper()
    if start_ms is None and limit <= 1000:
        return await binance_klines(api_symbol, interval, limit)

    cols = ["open_time", "open", "high", "low", "close", "volume", "close_time", "qav", "num_trades", "taker_base", "taker_quote", "ignore"]
    frames: List[pd.DataFrame] = []
    cur_start = start_ms or ((end_ms or int(time.time() * 1000)) - limit * INTERVAL_SECONDS.get(interval, 3600) * 1000)
    cur_end = end_ms or int(time.time() * 1000)

    for _ in range(4):
        if cancel_check and cancel_check():
            raise asyncio.CancelledError("Backtest cancelled during market data load")
        data = await _get_json(
            f"{BINANCE_BASE}/klines",
            {"symbol": api_symbol, "interval": interval, "startTime": int(cur_start), "endTime": int(cur_end), "limit": 1000},
            attempts=2,
            timeout=10.0,
        )
        if not data:
            break
        batch_df = pd.DataFrame(data, columns=cols)
        frames.append(batch_df)
        last_open_ms = int(data[-1][0])
        if len(data) < 1000 or last_open_ms >= cur_end or sum(len(f) for f in frames) >= max_bars:
            break
        cur_start = last_open_ms + 1
        await asyncio.sleep(0.12)

    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms")
    df["close_time"] = pd.to_datetime(df["close_time"], unit="ms")
    df = df.sort_values("open_time").drop_duplicates(subset=["open_time"]).reset_index(drop=True)
    return df[["open_time", "open", "high", "low", "close", "volume", "close_time"]]


async def get_historical_ohlcv(
    symbol: str,
    interval: str = "1h",
    *,
    market_type: str = "crypto_global",
    exchange: str = "auto",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 500,
    cancel_check=None,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Load validated chronological OHLCV history across Crypto (Global/India) & Equities (NSE/BSE/Global)."""
    if interval not in INTERVAL_SECONDS:
        raise ValueError(f"Unsupported timeframe '{interval}'. Supported: {', '.join(INTERVAL_SECONDS.keys())}")

    mtype = str(market_type or "").strip().lower()
    sym_clean = str(symbol or "").strip().upper()
    if not mtype:
        if sym_clean.endswith(".NS") or sym_clean.endswith(".BO") or sym_clean.startswith("^"):
            mtype = "indian_stocks"
        elif sym_clean.endswith("INR"):
            mtype = "crypto_india"
        else:
            mtype = "crypto_global"

    exch = str(exchange or "auto").strip().lower()
    start_ms, end_ms = _parse_date_bounds(start_date, end_date, interval, limit)
    df = pd.DataFrame()
    source_used = ""
    exchange_label = ""
    last_exc: Optional[Exception] = None

    if mtype in {"indian_stocks", "global_equities"}:
        df, resolved_sym = await yahoo_finance_klines(
            sym_clean,
            interval=interval,
            start_ms=start_ms,
            end_ms=end_ms,
            limit=limit,
            market_type=mtype,
            exchange=exch,
        )
        source_used = f"yahoo_finance ({resolved_sym})"
        exchange_label = "NSE India" if resolved_sym.endswith(".NS") or resolved_sym == "^NSEI" else (
            "BSE India" if resolved_sym.endswith(".BO") or resolved_sym == "^BSESN" else "Global Equities (Yahoo Finance)"
        )
    elif mtype == "crypto_india" or sym_clean.replace("/", "").endswith("INR"):
        sym_inr = sym_clean.replace("/", "").replace("-", "")
        if not sym_inr.endswith("INR"):
            sym_inr += "INR"
        try:
            dcx_df = await coindcx_klines(sym_inr, interval, max(limit, 500))
            if dcx_df is not None and len(dcx_df) > 0:
                if start_ms is not None or end_ms is not None:
                    ts_ms = (pd.to_datetime(dcx_df["open_time"], utc=True).astype("int64") // 10**6)
                    mask = pd.Series(True, index=dcx_df.index)
                    if start_ms is not None:
                        mask &= ts_ms >= start_ms
                    if end_ms is not None:
                        mask &= ts_ms <= end_ms
                    filtered = dcx_df[mask].reset_index(drop=True)
                    if len(filtered) >= 60 or exch == "coindcx":
                        df = filtered
                        source_used = "coindcx_inr"
                        exchange_label = "CoinDCX India (INR)"
                else:
                    df = dcx_df
                    source_used = "coindcx_inr"
                    exchange_label = "CoinDCX India (INR)"
        except Exception as e:
            last_exc = e

        if df.empty and exch != "coindcx":
            base_usdt = sym_inr[:-3] + "USDT"
            df_u, meta_u = await get_historical_ohlcv(
                base_usdt,
                interval=interval,
                market_type="crypto_global",
                exchange="auto",
                start_date=start_date,
                end_date=end_date,
                limit=limit,
                cancel_check=cancel_check,
            )
            if df_u is not None and len(df_u) > 0:
                fx = await get_usdt_inr_rate()
                df = df_u.copy()
                for c in ["open", "high", "low", "close"]:
                    df[c] = df[c] * fx
                source_used = f"{meta_u['data_source']}_inr_fx"
                exchange_label = f"{meta_u['exchange_label']} × Live USDT/INR FX ({fx:.2f})"
        if df.empty and last_exc:
            raise last_exc
    else:
        sym_norm = sym_clean.replace("/", "").replace("-", "")
        if exch == "bybit":
            order = [("bybit", "Bybit Spot")]
        elif exch == "binance":
            order = [("binance", "Binance Spot")]
        elif exch == "kucoin":
            order = [("kucoin", "KuCoin Spot")]
        elif exch == "kraken":
            order = [("kraken", "Kraken Spot")]
        else:
            order = [("bybit", "Bybit Spot"), ("binance", "Binance Spot"), ("coindcx", "CoinDCX Global"), ("kucoin", "KuCoin Spot"), ("kraken", "Kraken Spot")]

        for src_id, lbl in order:
            if cancel_check and cancel_check():
                raise asyncio.CancelledError("Backtest cancelled by user")
            if exch == "auto" and _is_source_cooling(src_id):
                continue
            try:
                if src_id == "bybit":
                    cand = await _bybit_klines_range(sym_norm, interval, start_ms, end_ms, limit=limit, cancel_check=cancel_check)
                elif src_id == "binance":
                    cand = await _binance_klines_range(sym_norm, interval, start_ms, end_ms, limit=limit, cancel_check=cancel_check)
                elif src_id == "coindcx":
                    cand = await coindcx_klines(sym_norm, interval, min(limit, 500))
                elif src_id == "kucoin":
                    cand = await kucoin_klines(sym_norm, interval, min(limit, 1000))
                else:
                    cand = await kraken_klines(sym_norm, interval, min(limit, 720))
                if cand is not None and len(cand) > 0:
                    if start_ms is not None and src_id not in ("bybit", "binance"):
                        ts_ms = (pd.to_datetime(cand["open_time"], utc=True).astype("int64") // 10**6)
                        mask = ts_ms >= start_ms
                        if end_ms is not None:
                            mask &= ts_ms <= end_ms
                        cand = cand[mask].reset_index(drop=True)
                    if len(cand) > 0:
                        df = cand
                        source_used = src_id
                        exchange_label = lbl
                        break
            except asyncio.CancelledError:
                raise
            except Exception as e:
                last_exc = e
                _mark_source_failed(src_id, e)

    cleaned_df, dropped_cnt = _clean_ohlcv_df(df)
    if cleaned_df.empty:
        if last_exc:
            raise last_exc
        raise RuntimeError(f"No historical OHLCV candles found for {sym_clean} ({interval}, {mtype}) on the selected range.")

    quality = validate_ohlcv_completeness(cleaned_df, interval, mtype, dropped_invalid=dropped_cnt)
    meta = {
        "market_type": mtype,
        "exchange": exch,
        "exchange_label": exchange_label or source_used,
        "data_source": source_used,
        "is_simulated_data": False,
        "requested_start_date": start_date,
        "requested_end_date": end_date,
        "data_quality": quality,
    }
    return cleaned_df, meta

