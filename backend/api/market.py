"""Market data endpoints: overview, live tickers, coin detail, klines."""
import asyncio
import time
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect

from services import market_data as md
from services.indicators import compute_indicators, compute_indicator_series

router = APIRouter(prefix="/market", tags=["market"])


@router.get("/global-stats")
async def global_stats():
    """Real global crypto market statistics, Fear & Greed Index, and trending coins."""
    import asyncio
    g_res, fng_res, tr_res = await asyncio.gather(
        md.coingecko_global(),
        md.fear_and_greed_index(),
        md.coingecko_trending(),
        return_exceptions=True,
    )
    return {
        "global": g_res if isinstance(g_res, dict) else {},
        "fear_greed": fng_res if isinstance(fng_res, dict) else {},
        "trending": tr_res if isinstance(tr_res, list) else [],
        "timestamp": int(time.time() * 1000),
    }


@router.get("/overview")
async def overview(per_page: int = 25):
    """Top N coins by market cap with sparklines and 24h stats."""
    try:
        data = await md.coingecko_markets(per_page=per_page)
        return {"source": "coingecko", "coins": data}
    except Exception:
        # Fallback: synth from ticker cascade
        try:
            symbols = list(md.DEFAULT_SYMBOLS.values())[:per_page]
            tickers, src = await md.ticker_24hr(symbols)
            bn_to_cg = {v: k for k, v in md.DEFAULT_SYMBOLS.items()}
            coins = []
            for t in tickers:
                cg_id = bn_to_cg.get(t["symbol"], t["symbol"].lower())
                coins.append({
                    "id": cg_id,
                    "symbol": t["symbol"].replace("USDT", "").lower(),
                    "name": cg_id.title().replace("-", " "),
                    "image": None,
                    "current_price": float(t["lastPrice"]),
                    "market_cap": None,
                    "market_cap_rank": None,
                    "total_volume": float(t["quoteVolume"]),
                    "price_change_percentage_24h": float(t["priceChangePercent"]),
                    "price_change_percentage_1h_in_currency": None,
                    "price_change_percentage_7d_in_currency": None,
                    "sparkline_in_7d": {"price": []},
                })
            return {"source": src, "coins": coins}
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"Market data unavailable: {e}")


@router.get("/coin/{coin_id}")
async def coin_detail(coin_id: str):
    """Detailed metadata for a coin from CoinGecko."""
    try:
        data = await md.coingecko_coin(coin_id)
        # Trim payload
        md_ = data.get("market_data", {}) or {}
        return {
            "id": data.get("id"),
            "symbol": data.get("symbol"),
            "name": data.get("name"),
            "image": (data.get("image") or {}).get("large"),
            "description": (data.get("description") or {}).get("en", "")[:600],
            "market_cap_rank": data.get("market_cap_rank"),
            "current_price": (md_.get("current_price") or {}).get("usd"),
            "market_cap": (md_.get("market_cap") or {}).get("usd"),
            "total_volume": (md_.get("total_volume") or {}).get("usd"),
            "price_change_percentage_24h": md_.get("price_change_percentage_24h"),
            "price_change_percentage_7d": md_.get("price_change_percentage_7d"),
            "price_change_percentage_30d": md_.get("price_change_percentage_30d"),
            "high_24h": (md_.get("high_24h") or {}).get("usd"),
            "low_24h": (md_.get("low_24h") or {}).get("usd"),
            "ath": (md_.get("ath") or {}).get("usd"),
            "atl": (md_.get("atl") or {}).get("usd"),
            "homepage": (data.get("links") or {}).get("homepage", [None])[0],
        }
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Coin detail unavailable: {e}")


@router.get("/live")
async def live_tickers(
    symbols: Optional[str] = Query(None, description="Comma-separated pairs e.g. BTCUSDT,ETHUSDT,BTCINR"),
    scope: str = Query("all", description="all | international | national"),
    search: Optional[str] = Query(None, description="Search symbol or coin name"),
    limit: int = Query(100, ge=1, le=1200),
):
    """Real-time ticker snapshot for International (*USDT) and National India (*INR) coins."""
    # If caller requested an explicit symbol list (e.g. Watchlist, CoinPage, Dashboard quick chart)
    if symbols:
        sym_list = [s.strip().upper().replace("/", "").replace("-", "") for s in symbols.split(",") if s.strip()]
        try:
            raw, source = await md.ticker_24hr(sym_list, ttl=2.0)
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"Live ticker unavailable: {e}")

        cg_lookup = md.SYMBOL_TO_COINGECKO
        tickers = []
        for t in raw:
            sym = str(t["symbol"]).upper()
            base, quote = md.parse_symbol_parts(sym)
            last = float(t.get("lastPrice") or 0)
            open_p = float(t.get("openPrice") or last)
            chg = float(t.get("priceChange") if t.get("priceChange") is not None else (last - open_p))
            pct = float(t.get("priceChangePercent") or 0)
            cg_id = cg_lookup.get(sym, base.lower())
            tickers.append({
                "symbol": sym,
                "base": base.lower(),
                "quote": quote,
                "scope": "NATIONAL" if quote == "INR" else "INTERNATIONAL",
                "coingecko_id": cg_id,
                "name": cg_id.replace("-", " ").title(),
                "price": last,
                "open_price": open_p,
                "price_change": chg,
                "price_change_percent": pct,
                "high_24h": float(t.get("highPrice") or last),
                "low_24h": float(t.get("lowPrice") or last),
                "volume_24h": float(t.get("quoteVolume") or 0),
                "bid": float(t.get("bidPrice") or last),
                "ask": float(t.get("askPrice") or last),
            })
        return {
            "source": source,
            "timestamp": int(time.time() * 1000),
            "tickers": tickers,
            "total_count": len(tickers),
        }

    # Dynamic multi-market live board across ALL National & International coins
    try:
        cat = await md.get_all_coins_catalog(scope=scope, search=search, limit=limit, ttl=4.0)
        usdt_inr_rate = await md.get_usdt_inr_rate()
        return {
            "source": "signalforge_unified",
            "timestamp": int(time.time() * 1000),
            "usdt_inr_rate": usdt_inr_rate,
            "tickers": cat["coins"],
            "filtered_count": cat["filtered_count"],
            "total_count": cat["total_count"],
            "international_count": cat["international_count"],
            "national_count": cat["national_count"],
            "breadth": cat.get("breadth"),
        }
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Live market catalog unavailable: {e}")


@router.get("/klines")
async def klines(
    symbol: str = Query(..., description="e.g. BTCUSDT or BTCINR"),
    interval: str = "1h",
    limit: int = 300,
    with_indicators: bool = False,
    live: bool = False,
):
    clean_sym = symbol.strip().upper().replace("/", "").replace("-", "")
    try:
        df, source = await md.get_klines(clean_sym, interval, limit, ttl=2.0 if live else 15.0)
        candles = md.klines_to_records(df)
        payload = {
            "source": source,
            "symbol": clean_sym,
            "interval": interval,
            "candles": candles,
        }
        if with_indicators and len(df) >= 30:
            payload["indicators"] = compute_indicators(df)
            payload["indicator_series"] = compute_indicator_series(df)
        return payload
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Klines unavailable: {e}")


@router.get("/symbols")
async def supported_symbols(
    scope: str = Query("all", description="all | international | national"),
    q: Optional[str] = Query(None, description="Search keyword"),
    limit: int = Query(1500, ge=1, le=2000),
):
    """List ALL supported National India (INR) and International (USDT) trading pairs."""
    try:
        cat = await md.get_all_coins_catalog(scope=scope, search=q, limit=limit, ttl=30.0)
        return {
            "symbols": cat["coins"],
            "total_count": cat["total_count"],
            "international_count": cat["international_count"],
            "national_count": cat["national_count"],
        }
    except Exception:
        fallback = [
            {
                "symbol": v,
                "coingecko_id": k,
                "base": v.replace("USDT", "").lower(),
                "base_upper": v.replace("USDT", ""),
                "quote": "USDT",
                "scope": "INTERNATIONAL",
                "name": k.replace("-", " ").title(),
            }
            for k, v in md.DEFAULT_SYMBOLS.items()
        ] + [
            {
                "symbol": f"{b}INR",
                "coingecko_id": b.lower(),
                "base": b.lower(),
                "base_upper": b,
                "quote": "INR",
                "scope": "NATIONAL",
                "name": b,
            }
            for b in md.NATIONAL_CORE_INR_BASES
        ]
        return {"symbols": fallback[:limit], "total_count": len(fallback)}


@router.get("/movers")
async def movers(direction: str = "gainers", limit: int = 5):
    """Top gainers / losers from CoinGecko overview."""
    try:
        data = await md.coingecko_markets(per_page=100)
    except Exception:
        raise HTTPException(status_code=502, detail="Market data unavailable")
    sorted_data = sorted(
        [d for d in data if d.get("price_change_percentage_24h") is not None],
        key=lambda x: x["price_change_percentage_24h"],
        reverse=(direction == "gainers"),
    )
    return {"direction": direction, "coins": sorted_data[:limit]}


@router.get("/depth")
async def order_book_depth(
    symbol: str = Query(..., description="Trading pair e.g. BTCUSDT or BTCINR"),
    limit: int = Query(15, ge=5, le=50),
):
    """Real exchange order book depth (no simulated data)."""
    return await md.get_order_book(symbol, limit=limit)


@router.get("/trades")
async def recent_trades(
    symbol: str = Query(..., description="Trading pair e.g. BTCUSDT or BTCINR"),
    limit: int = Query(25, ge=5, le=50),
):
    """Real exchange recent trades tape (no simulated data)."""
    return await md.get_recent_trades(symbol, limit=limit)


@router.websocket("/ws/live")
async def ws_live_market(
    websocket: WebSocket,
    scope: str = "all",
    limit: int = 120,
    search: str = "",
):
    """Real-time WebSocket push stream for live tickers with clean disconnect handling."""
    await websocket.accept()
    safe_limit = max(1, min(int(limit or 120), 600))
    safe_scope = scope if scope in ("all", "international", "national") else "all"
    try:
        while True:
            try:
                cat = await md.get_all_coins_catalog(
                    scope=safe_scope,
                    search=search.strip() or None,
                    limit=safe_limit,
                    ttl=2.5,
                )
                usdt_inr = await md.get_usdt_inr_rate()
                await websocket.send_json({
                    "type": "tickers",
                    "source": "signalforge_unified",
                    "timestamp": int(time.time() * 1000),
                    "usdt_inr_rate": usdt_inr,
                    "tickers": cat["coins"],
                    "filtered_count": cat["filtered_count"],
                    "total_count": cat["total_count"],
                    "international_count": cat["international_count"],
                    "national_count": cat["national_count"],
                    "breadth": cat.get("breadth"),
                })
            except Exception as exc:
                await websocket.send_json({
                    "type": "error",
                    "timestamp": int(time.time() * 1000),
                    "detail": str(exc)[:180],
                })
            await asyncio.sleep(4.0)
    except (WebSocketDisconnect, RuntimeError, Exception):
        pass
