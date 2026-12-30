"""
Binance Spot & Testnet signed REST client.
Endpoints:
  - Testnet: https://testnet.binance.vision
  - Live Spot: https://api.binance.com

Usage:
    client = BinanceClient(api_key, api_secret, base_url=BINANCE_TESTNET_BASE)
    await client.ping()
    await client.account()
    await client.market_order("BTCUSDT", "BUY", quote_amount=50.0, new_client_order_id="...")

Note: Binance/Testnet may be geo-restricted (HTTP 451). Consumers should
catch GeoRestrictedError and never fabricate a live fill when exchange execution fails.
"""
import hmac
import hashlib
import time
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import httpx

BINANCE_TESTNET_BASE = "https://testnet.binance.vision"
BINANCE_SPOT_BASE = "https://api.binance.com"


class BinanceError(Exception):
    pass


class GeoRestrictedError(BinanceError):
    pass


class BinanceClient:
    def __init__(self, api_key: str, api_secret: str, base_url: str = BINANCE_TESTNET_BASE):
        self.api_key = api_key
        self.api_secret = api_secret
        self.base = base_url.rstrip("/")

    @property
    def is_live_spot(self) -> bool:
        return "api.binance.com" in self.base

    def _sign(self, params: Dict[str, Any]) -> str:
        query = urlencode(params, doseq=True)
        return hmac.new(
            self.api_secret.encode("utf-8"),
            query.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    async def _request(self, method: str, path: str, params: Optional[Dict[str, Any]] = None, signed: bool = False) -> Any:
        url = f"{self.base}{path}"
        headers = {"X-MBX-APIKEY": self.api_key} if self.api_key else {}
        params = dict(params or {})
        if signed:
            params["timestamp"] = int(time.time() * 1000)
            params["recvWindow"] = 5000
            params["signature"] = self._sign(params)
        try:
            async with httpx.AsyncClient(timeout=15.0, headers=headers) as client:
                r = await client.request(method, url, params=params)
        except httpx.HTTPError as e:
            raise BinanceError(f"Network error: {e}")
        if r.status_code == 451:
            label = "Binance Spot" if self.is_live_spot else "Binance Testnet"
            raise GeoRestrictedError(f"{label} is geo-restricted from this environment")
        if r.status_code >= 400:
            try:
                detail = r.json()
            except Exception:
                detail = r.text
            raise BinanceError(f"HTTP {r.status_code}: {detail}")
        return r.json()

    # ---- Public
    async def ping(self) -> Dict[str, Any]:
        return await self._request("GET", "/api/v3/ping")

    async def server_time(self) -> Dict[str, Any]:
        return await self._request("GET", "/api/v3/time")

    async def exchange_info(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        params = {"symbol": symbol} if symbol else None
        return await self._request("GET", "/api/v3/exchangeInfo", params=params)

    async def ticker_price(self, symbol: str) -> float:
        data = await self._request("GET", "/api/v3/ticker/price", params={"symbol": symbol})
        return float(data["price"])

    async def klines(self, symbol: str, interval: str = "1h", limit: int = 200) -> Any:
        return await self._request("GET", "/api/v3/klines", params={"symbol": symbol, "interval": interval, "limit": limit})

    # ---- Private (signed)
    async def account(self) -> Dict[str, Any]:
        """Get account balances."""
        return await self._request("GET", "/api/v3/account", signed=True)

    async def get_asset_balance(self, asset: str) -> Dict[str, float]:
        acc = await self.account()
        for b in acc.get("balances") or []:
            if b.get("asset") == asset.upper():
                return {"free": float(b.get("free", 0)), "locked": float(b.get("locked", 0))}
        return {"free": 0.0, "locked": 0.0}

    async def market_order(
        self,
        symbol: str,
        side: str,
        quantity: Optional[float] = None,
        quote_amount: Optional[float] = None,
        new_client_order_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Place a market order with optional idempotent newClientOrderId."""
        params: Dict[str, Any] = {
            "symbol": symbol,
            "side": side.upper(),
            "type": "MARKET",
            "newOrderRespType": "FULL",
        }
        if new_client_order_id:
            params["newClientOrderId"] = new_client_order_id[:36]
        if quantity is not None:
            params["quantity"] = f"{float(quantity):.6f}".rstrip("0").rstrip(".") or "0"
        elif quote_amount is not None:
            params["quoteOrderQty"] = f"{float(quote_amount):.2f}"
        else:
            raise BinanceError("quantity or quote_amount required")
        return await self._request("POST", "/api/v3/order", params=params, signed=True)

    async def limit_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        price: float,
        time_in_force: str = "GTC",
        new_client_order_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Place a Spot LIMIT order with optional idempotent newClientOrderId."""
        if float(quantity) <= 0 or float(price) <= 0:
            raise BinanceError("quantity and price must be positive for LIMIT order")
        qty_str = f"{float(quantity):.6f}".rstrip("0").rstrip(".") or "0"
        px_str = f"{float(price):.8f}".rstrip("0").rstrip(".") or "0"
        params: Dict[str, Any] = {
            "symbol": symbol,
            "side": side.upper(),
            "type": "LIMIT",
            "timeInForce": time_in_force.upper(),
            "quantity": qty_str,
            "price": px_str,
            "newOrderRespType": "FULL",
        }
        if new_client_order_id:
            params["newClientOrderId"] = new_client_order_id[:36]
        return await self._request("POST", "/api/v3/order", params=params, signed=True)

    async def cancel_order(
        self,
        symbol: str,
        order_id: Optional[int] = None,
        orig_client_order_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Cancel an active Spot order on Binance Spot / Testnet."""
        params: Dict[str, Any] = {"symbol": symbol}
        if order_id is not None:
            params["orderId"] = int(order_id)
        elif orig_client_order_id:
            params["origClientOrderId"] = orig_client_order_id
        else:
            raise BinanceError("order_id or orig_client_order_id required")
        return await self._request("DELETE", "/api/v3/order", params=params, signed=True)

    async def get_order(
        self,
        symbol: str,
        order_id: Optional[int] = None,
        orig_client_order_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {"symbol": symbol}
        if order_id is not None:
            params["orderId"] = order_id
        elif orig_client_order_id:
            params["origClientOrderId"] = orig_client_order_id
        else:
            raise BinanceError("order_id or orig_client_order_id required")
        return await self._request("GET", "/api/v3/order", params=params, signed=True)

    async def verify_order_execution(self, symbol: str, order_resp: Dict[str, Any]) -> Dict[str, Any]:
        """Verify order fill state against exchange API and normalize fill metrics."""
        status = str(order_resp.get("status", "")).upper()
        order_id = order_resp.get("orderId")
        verified = order_resp
        if order_id is not None and status in {"NEW", "PENDING_NEW", "PARTIALLY_FILLED", ""}:
            try:
                verified = await self.get_order(symbol, order_id=int(order_id))
                status = str(verified.get("status", "")).upper()
            except BinanceError:
                pass

        executed_qty = float(verified.get("executedQty") or 0.0)
        cum_quote = float(verified.get("cummulativeQuoteQty") or 0.0)
        fills = verified.get("fills") or order_resp.get("fills") or []

        total_fee_usdt = 0.0
        weighted_notional = 0.0
        fill_qty_sum = 0.0
        for f in fills:
            fp = float(f.get("price") or 0.0)
            fq = float(f.get("qty") or 0.0)
            comm = float(f.get("commission") or 0.0)
            comm_asset = str(f.get("commissionAsset") or "").upper()
            if fq > 0 and fp > 0:
                weighted_notional += fp * fq
                fill_qty_sum += fq
            if comm_asset == "USDT":
                total_fee_usdt += comm
            elif comm_asset == symbol.replace("USDT", "") and fp > 0:
                total_fee_usdt += comm * fp

        avg_price = (
            (cum_quote / executed_qty)
            if executed_qty > 0 and cum_quote > 0
            else (weighted_notional / fill_qty_sum if fill_qty_sum > 0 else 0.0)
        )
        return {
            "verified": status in {"FILLED", "PARTIALLY_FILLED"} and executed_qty > 0,
            "status": status or "UNKNOWN",
            "exchange_order_id": str(verified.get("orderId") or ""),
            "client_order_id": str(verified.get("clientOrderId") or ""),
            "executed_qty": round(executed_qty, 8),
            "cummulative_quote_qty": round(cum_quote, 8),
            "avg_price": round(avg_price, 8),
            "fee_usdt": round(total_fee_usdt, 8),
            "raw": verified,
        }

    async def open_orders(self, symbol: Optional[str] = None) -> Any:
        params = {"symbol": symbol} if symbol else None
        return await self._request("GET", "/api/v3/openOrders", params=params, signed=True)

    async def my_trades(self, symbol: str, limit: int = 50) -> Any:
        return await self._request("GET", "/api/v3/myTrades", params={"symbol": symbol, "limit": limit}, signed=True)


class BinanceTestnetClient(BinanceClient):
    """Backward-compatible alias defaulting to Binance Testnet."""
    def __init__(self, api_key: str, api_secret: str, base_url: str = BINANCE_TESTNET_BASE):
        super().__init__(api_key, api_secret, base_url=base_url)
