"""AI Trading Signal service — Multi-Model Live REST + Adaptive Quant ML Ensemble.

Fixes & Upgrades:
- Direct httpx REST integration for Gemini (2.5 Pro, 2.5 Flash, 3.1 Pro Preview, Gemma 4 31B),
  Anthropic (Claude Sonnet 4.5), OpenAI (GPT-4.1), and DeepSeek (Reasoner) — no fragile SDK imports.
- Built-in Adaptive Quant ML Ensemble (`quant_ml`) powered by real NumPy walk-forward logistic
  regression + Trade Intelligence 5-Agent + EMA-calibrated factor weights.
- Strict native quote-currency protection: NEVER mixes USD CoinGecko prices with INR kline
  indicators (`indicators["price"]` is authoritative when quote units differ).
- Full structured explanations for every call: `reasons_to_buy`, `reasons_to_hold`,
  `reasons_to_sell`, `invalidation_triggers`, `trade_plan`, and `detailed_explanation`.
- Honest `model_mode`: `LIVE_LLM` | `CALIBRATED_QUANT_ML` | `QUANT_FALLBACK`.
"""
import asyncio
import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx
from pydantic import BaseModel, Field, ValidationError

# ── Provider Cooldowns (referenced by admin_api.py) ──────────────────────────
_LLM_COOLDOWNS: Dict[str, float] = {}
_LLM_COOLDOWN_SECS = 120.0
_LLM_TIMEOUT_SECS = 18.0


def _is_llm_cooling(provider: str) -> bool:
    exp = _LLM_COOLDOWNS.get(provider, 0.0)
    if exp <= time.time():
        _LLM_COOLDOWNS.pop(provider, None)
        return False
    return True


def _mark_llm_cooldown(provider: str, secs: float = _LLM_COOLDOWN_SECS) -> None:
    _LLM_COOLDOWNS[provider] = time.time() + secs


def _get_key(*names: str) -> str:
    for n in names:
        val = os.environ.get(n, "").strip()
        if val:
            return val
    return ""


def _fmt_quote_price(price: float, symbol: str) -> str:
    qsym = "₹" if str(symbol or "").upper().endswith("INR") else "$"
    p = float(price or 0.0)
    ap = abs(p)
    if 0 < ap < 0.0001:
        return f"{qsym}{p:,.10f}"
    if 0 < ap < 0.01:
        return f"{qsym}{p:,.8f}"
    if 0 < ap < 1.0:
        return f"{qsym}{p:,.6f}"
    return f"{qsym}{p:,.2f}"


def _round_px(v: float) -> float:
    f = float(v or 0.0)
    af = abs(f)
    if af == 0:
        return 0.0
    if af < 0.0001:
        return round(f, 10)
    if af < 0.01:
        return round(f, 8)
    if af < 1.0:
        return round(f, 6)
    if af < 100.0:
        return round(f, 4)
    return round(f, 2)


def _resolve_native_price(symbol: str, coin_meta: Dict[str, Any], indicators: Dict[str, Any]) -> float:
    """Guarantee entry/SL/TP/comparisons share the EXACT quote currency of `indicators`."""
    ind_px = float(indicators.get("price") or indicators.get("close") or 0.0)
    meta_px = float(coin_meta.get("current_price") or 0.0)
    if ind_px > 0:
        # Never mix USD meta price with INR indicator arrays (88x mismatch guard!)
        if meta_px > 0 and 0.65 <= (meta_px / ind_px) <= 1.55 and not str(symbol or "").upper().endswith("INR"):
            return ind_px
        return ind_px
    return meta_px if meta_px > 0 else 1.0


# ── Model Roster (backwards-compatible keys + new live models) ───────────────
# Tuple: (provider, api_model_id, display_name, category, description, env_key_label)
MODEL_MAP: Dict[str, Tuple[str, str, str, str, str, str]] = {
    "gemini": (
        "gemini",
        "models/gemini-2.5-pro",
        "Gemini 2.5 Pro",
        "LLM Reasoning",
        "Deep quantitative multi-factor analysis grounded in live candles & Trade Intelligence.",
        "GEMINI_API_KEY",
    ),
    "gemini_flash": (
        "gemini",
        "models/gemini-2.5-flash",
        "Gemini 2.5 Flash",
        "Fast LLM",
        "Low-latency real-time signal generation with structured BUY/HOLD/SELL reasoning.",
        "GEMINI_API_KEY",
    ),
    "gemini_next": (
        "gemini",
        "models/gemini-3.1-pro-preview",
        "Gemini 3.1 Pro",
        "Next-Gen LLM",
        "Advanced multi-step reasoning model (auto-falls back to Gemini 2.5 Pro if preview throttles).",
        "GEMINI_API_KEY",
    ),
    "gemma_quant": (
        "gemini",
        "models/gemma-4-31b-it",
        "Gemma 4 31B",
        "Open-Weights LLM",
        "Independent second-opinion reasoning from Google's open-weights Gemma 4 31B model.",
        "GEMINI_API_KEY",
    ),
    "quant_ml": (
        "quant_ml",
        "sf-walkforward-l2-v2",
        "Adaptive Quant ML",
        "Calibrated ML",
        "Pure NumPy walk-forward Logistic Regression + EMA-adapted 5-Agent Trade Intelligence.",
        "",
    ),
    "claude": (
        "anthropic",
        "claude-sonnet-4-5-20250929",
        "Claude Sonnet 4.5",
        "LLM Reasoning",
        "Anthropic Claude Sonnet 4.5 technical & risk strategist (optional API key).",
        "ANTHROPIC_API_KEY",
    ),
    "openai": (
        "openai",
        "gpt-4.1",
        "GPT-4.1",
        "LLM Reasoning",
        "OpenAI GPT-4.1 structured quantitative analyst (optional API key).",
        "OPENAI_API_KEY",
    ),
    "deepseek": (
        "deepseek",
        "deepseek-reasoner",
        "DeepSeek R1",
        "Reasoning LLM",
        "DeepSeek reasoning model focused on R:R and invalidation logic (optional API key).",
        "DEEPSEEK_API_KEY",
    ),
}


def _provider_configured(provider: str) -> bool:
    if provider == "quant_ml":
        return True
    if provider == "gemini":
        return bool(_get_key("GEMINI_API_KEY", "GOOGLE_API_KEY"))
    if provider == "anthropic":
        return bool(_get_key("ANTHROPIC_API_KEY"))
    if provider == "openai":
        return bool(_get_key("OPENAI_API_KEY"))
    if provider == "deepseek":
        return bool(_get_key("DEEPSEEK_API_KEY"))
    return False


def get_models_catalog() -> List[Dict[str, Any]]:
    """Return strictly non-secret model catalog with live availability status."""
    out: List[Dict[str, Any]] = [
        {
            "key": "consensus",
            "display_name": "Multi-Model Consensus (Recommended)",
            "provider": "ensemble",
            "category": "Ensemble",
            "description": "Runs active live models + Adaptive Quant ML in parallel, tallies BUY/HOLD/SELL votes, and flags disagreement.",
            "configured": True,
            "mode_label": "ENSEMBLE",
            "cooling_down": False,
        },
        {
            "key": "both",
            "display_name": "Compare Claude vs Gemini (Side-by-Side)",
            "provider": "ensemble",
            "category": "Comparison",
            "description": "Legacy side-by-side comparison mode between Claude Sonnet 4.5 and Gemini 2.5 Pro.",
            "configured": True,
            "mode_label": "COMPARE",
            "cooling_down": False,
        },
    ]
    for key, (provider, model_id, display, cat, desc, _env_label) in MODEL_MAP.items():
        conf = _provider_configured(provider)
        out.append({
            "key": key,
            "display_name": display,
            "provider": provider,
            "model_id": model_id,
            "category": cat,
            "description": desc,
            "configured": conf,
            "mode_label": "CALIBRATED ML" if provider == "quant_ml" else ("LIVE LLM" if conf else "QUANT FALLBACK"),
            "cooling_down": _is_llm_cooling(f"{provider}:{model_id}") if conf and provider != "quant_ml" else False,
        })
    return out


def get_active_consensus_models() -> List[str]:
    """Select the strongest distinct LIVE models currently configured (+ Adaptive Quant ML)."""
    chosen: List[str] = ["quant_ml"]
    if _provider_configured("gemini"):
        chosen.extend(["gemini", "gemini_flash", "gemma_quant"])
    if _provider_configured("anthropic"):
        chosen.append("claude")
    if _provider_configured("openai"):
        chosen.append("openai")
    if _provider_configured("deepseek"):
        chosen.append("deepseek")
    return chosen


# ── Pydantic Signal Schema ───────────────────────────────────────────────────
class ConfidenceBreakdown(BaseModel):
    technical_analysis: float = Field(..., ge=0.0, le=1.0)
    market_structure: float = Field(..., ge=0.0, le=1.0)
    volume: float = Field(..., ge=0.0, le=1.0)
    smart_money: float = Field(..., ge=0.0, le=1.0)
    news_sentiment: float = Field(..., ge=0.0, le=1.0)
    ai_ml_prediction: float = Field(..., ge=0.0, le=1.0)


class TradingSignal(BaseModel):
    action: str = Field(..., description="BUY | SELL | HOLD")
    confidence: float = Field(..., ge=0.0, le=1.0)
    confidence_breakdown: Optional[ConfidenceBreakdown] = None
    time_horizon: str = "short"
    reasoning: str
    detailed_explanation: Optional[str] = None
    reasons_to_buy: List[str] = Field(default_factory=list)
    reasons_to_hold: List[str] = Field(default_factory=list)
    reasons_to_sell: List[str] = Field(default_factory=list)
    invalidation_triggers: List[str] = Field(default_factory=list)
    trade_plan: Optional[Dict[str, Any]] = None
    key_factors: List[str] = Field(default_factory=list)
    indicator_summary: str = ""
    risk_level: str = "medium"
    entry_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None


SYSTEM_PROMPT = """You are an institutional crypto quantitative strategist on SignalForge.
You are given REAL live OHLCV technical indicators (in the EXACT quote currency of the pair),
5-Agent Trade Intelligence preview, walk-forward ML out-of-sample calibration metrics, and
verified historical signal track-record data.

Respond with ONE valid JSON object (no markdown, no code fences, no commentary outside JSON):

{
  "action": "BUY" | "SELL" | "HOLD",
  "confidence": 0.0-1.0,
  "confidence_breakdown": {
    "technical_analysis": 0.0-1.0,
    "market_structure": 0.0-1.0,
    "volume": 0.0-1.0,
    "smart_money": 0.0-1.0,
    "news_sentiment": 0.0-1.0,
    "ai_ml_prediction": 0.0-1.0
  },
  "time_horizon": "short" | "medium" | "long",
  "reasoning": "3-5 concise sentences citing exact indicator numbers and native quote price.",
  "detailed_explanation": "Thorough 1-2 paragraph analyst breakdown covering trend, momentum, volume, structure, risk/reward, ML odds, and why competing actions are weaker.",
  "reasons_to_buy": ["specific bullish point with numbers", "point 2", "point 3"],
  "reasons_to_hold": ["specific reason to wait / mixed signal / uncertainty", "point 2"],
  "reasons_to_sell": ["specific bearish / overbought / downside risk point", "point 2"],
  "invalidation_triggers": ["exact price or indicator condition that invalidates this call", "trigger 2"],
  "trade_plan": {
    "entry_zone": "e.g. exact price or range in native quote currency",
    "stop_loss_rule": "exact SL level & why",
    "tp1": "conservative target",
    "tp2": "extended target",
    "risk_sizing": "position sizing guidance matching risk_level"
  },
  "key_factors": ["factor 1", "factor 2", "factor 3", "factor 4"],
  "indicator_summary": "compact single-line technical summary",
  "risk_level": "low" | "medium" | "high",
  "entry_price": <number>,
  "stop_loss": <number>,
  "take_profit": <number>
}

Strict rules:
- Use the EXACT native quote currency provided (`indicators.price`). NEVER mix USD and INR values.
- Overall confidence MUST equal 0.25*TA + 0.20*MS + 0.15*Vol + 0.15*SM + 0.10*NS + 0.15*AI_ML.
- Confidence is analytical model strength, NOT a guaranteed profit probability.
- Be intellectually honest: if RSI > 70 avoid chasing BUY; if signals conflict, prefer HOLD with clear breakout/breakdown confirmation levels.
- Always supply real reasons for ALL THREE sides (BUY, HOLD, SELL) so the user understands trade-offs.
- Output plain numeric values for entry_price, stop_loss, take_profit (no symbols or commas).
"""


def _extract_json(text: str) -> Optional[str]:
    if not text:
        return None
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        return fenced.group(1)
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return match.group(0)
    return None


def _build_prompt(
    symbol: str,
    meta: Dict[str, Any],
    indicators: Dict[str, Any],
    timeframe: str,
    learning_context: str = "",
) -> str:
    qsym = "INR (₹)" if str(symbol).upper().endswith("INR") else "USDT ($)"
    native_px = _resolve_native_price(symbol, meta, indicators)
    ctx_block = f"\n\nTrade Intelligence & Continuous Calibration Context:\n{learning_context}" if learning_context else ""
    return (
        f"Analyze {symbol} on the {timeframe} timeframe.\n"
        f"AUTHORITATIVE QUOTE CURRENCY: {qsym}. Current price = {native_px}.\n"
        f"ALL entry_price / stop_loss / take_profit numbers MUST be in {qsym}.\n\n"
        f"Coin metadata:\n"
        f"- name: {meta.get('name')}\n"
        f"- symbol: {meta.get('symbol')}\n"
        f"- market_cap_rank: {meta.get('market_cap_rank')}\n"
        f"- current_price_native: {native_px}\n"
        f"- 24h_change_pct: {meta.get('price_change_percentage_24h')}\n"
        f"- 24h_volume_native: {indicators.get('volume_24h')}\n\n"
        f"Technical indicators (last close, native quote currency):\n"
        f"{json.dumps(indicators, indent=2)}"
        f"{ctx_block}\n\n"
        f"Return ONLY the valid JSON object."
    )


# ── Live HTTP REST Provider Calls (zero brittle SDK imports) ─────────────────
async def _call_gemini_rest(model_id: str, prompt: str) -> str:
    key = _get_key("GEMINI_API_KEY", "GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY not configured")
    cool_key = f"gemini:{model_id}"
    if _is_llm_cooling(cool_key):
        raise RuntimeError(f"{model_id} cooling down")

    # Fallback chain inside Gemini family when a preview model hits quota/throttle
    candidates = [model_id]
    if model_id == "models/gemini-3.1-pro-preview":
        candidates.extend(["models/gemini-2.5-pro", "models/gemini-2.5-flash"])
    elif model_id == "models/gemini-2.5-pro":
        candidates.append("models/gemini-2.5-flash")

    last_err = ""
    async with httpx.AsyncClient(timeout=_LLM_TIMEOUT_SECS) as client:
        for cid in candidates:
            if _is_llm_cooling(f"gemini:{cid}"):
                continue
            url = f"https://generativelanguage.googleapis.com/v1beta/{cid}:generateContent"
            payload: Dict[str, Any] = {
                "contents": [{"role": "user", "parts": [{"text": SYSTEM_PROMPT + "\n\n" + prompt}]}],
                "generationConfig": {
                    "temperature": 0.25,
                    "maxOutputTokens": 1800,
                },
            }
            # Enable native JSON mode for Gemini 2.x/3.x (gemma handles prompt JSON cleanly)
            if "gemma" not in cid:
                payload["generationConfig"]["responseMimeType"] = "application/json"
            try:
                resp = await client.post(url, params={"key": key}, json=payload)
                if resp.status_code != 200:
                    err_txt = resp.text[:300]
                    last_err = f"{cid} HTTP {resp.status_code}: {err_txt}"
                    if resp.status_code in (401, 403):
                        _mark_llm_cooldown(f"gemini:{cid}", 180.0)
                    elif resp.status_code == 404:
                        # Avoid repeatedly stalling every AI signal call on deprecated/missing models
                        _mark_llm_cooldown(f"gemini:{cid}", 3600.0)
                    elif resp.status_code == 429:
                        _mark_llm_cooldown(f"gemini:{cid}", 60.0)
                    continue
                body = resp.json()
                cands = body.get("candidates") or []
                parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
                text = "".join(str(p.get("text") or "") for p in parts if not p.get("thought"))
                if not text:
                    text = "".join(str(p.get("text") or "") for p in parts)
                if text.strip():
                    return text
            except Exception as e:
                last_err = f"{cid}: {type(e).__name__}: {e}"
                continue
    _mark_llm_cooldown(cool_key, 45.0)
    raise RuntimeError(last_err or f"Gemini call failed for {model_id}")


async def _call_anthropic_rest(model_id: str, prompt: str) -> str:
    key = _get_key("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError("ANTHROPIC_API_KEY not configured")
    cool_key = f"anthropic:{model_id}"
    if _is_llm_cooling(cool_key):
        raise RuntimeError("Claude cooling down")
    try:
        async with httpx.AsyncClient(timeout=_LLM_TIMEOUT_SECS) as client:
            resp = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": model_id,
                    "max_tokens": 1800,
                    "system": SYSTEM_PROMPT,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            if resp.status_code != 200:
                _mark_llm_cooldown(cool_key, 90.0)
                raise RuntimeError(f"Anthropic HTTP {resp.status_code}: {resp.text[:250]}")
            body = resp.json()
            blocks = body.get("content") or []
            return "".join(str(b.get("text") or "") for b in blocks if b.get("type") == "text")
    except Exception:
        _mark_llm_cooldown(cool_key, 60.0)
        raise


async def _call_openai_compat_rest(provider: str, url: str, key: str, model_id: str, prompt: str) -> str:
    cool_key = f"{provider}:{model_id}"
    if _is_llm_cooling(cool_key):
        raise RuntimeError(f"{provider} cooling down")
    try:
        async with httpx.AsyncClient(timeout=_LLM_TIMEOUT_SECS) as client:
            payload: Dict[str, Any] = {
                "model": model_id,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                "max_tokens": 1800,
            }
            if "reasoner" not in model_id:
                payload["temperature"] = 0.25
                payload["response_format"] = {"type": "json_object"}
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json=payload,
            )
            if resp.status_code != 200:
                _mark_llm_cooldown(cool_key, 90.0)
                raise RuntimeError(f"{provider} HTTP {resp.status_code}: {resp.text[:250]}")
            body = resp.json()
            choices = body.get("choices") or []
            return str(((choices[0].get("message") or {}).get("content") or "")) if choices else ""
    except Exception:
        _mark_llm_cooldown(cool_key, 60.0)
        raise


def _normalize_confidence_signal(
    data: Dict[str, Any],
    symbol: str = "",
    native_price: float = 0.0,
) -> TradingSignal:
    action_raw = str(data.get("action") or "HOLD").strip().upper()
    if action_raw not in ("BUY", "SELL", "HOLD"):
        action_raw = "HOLD"
    data["action"] = action_raw

    rl = str(data.get("risk_level") or "medium").strip().lower()
    data["risk_level"] = rl if rl in ("low", "medium", "high") else "medium"

    cb_data = data.get("confidence_breakdown")
    if isinstance(cb_data, dict):
        ta = float(cb_data.get("technical_analysis", 0.65))
        ms = float(cb_data.get("market_structure", 0.65))
        vol = float(cb_data.get("volume", 0.60))
        sm = float(cb_data.get("smart_money", 0.60))
        ns = float(cb_data.get("news_sentiment", 0.60))
        ai_m = float(cb_data.get("ai_ml_prediction", 0.65))
        calculated_conf = round(
            0.25 * ta + 0.20 * ms + 0.15 * vol + 0.15 * sm + 0.10 * ns + 0.15 * ai_m, 4
        )
        data["confidence"] = max(0.0, min(1.0, calculated_conf))
        data["confidence_breakdown"] = {
            "technical_analysis": max(0.0, min(1.0, ta)),
            "market_structure": max(0.0, min(1.0, ms)),
            "volume": max(0.0, min(1.0, vol)),
            "smart_money": max(0.0, min(1.0, sm)),
            "news_sentiment": max(0.0, min(1.0, ns)),
            "ai_ml_prediction": max(0.0, min(1.0, ai_m)),
        }
    else:
        c = max(0.0, min(1.0, float(data.get("confidence", 0.65))))
        data["confidence"] = c
        data["confidence_breakdown"] = {
            "technical_analysis": c,
            "market_structure": c,
            "volume": c,
            "smart_money": c,
            "news_sentiment": c,
            "ai_ml_prediction": c,
        }

    # Unit safety check: if LLM hallucinated a price > 3x away from native live price, snap to native!
    if native_price > 0:
        ep = float(data.get("entry_price") or 0.0)
        if ep <= 0 or ep / native_price > 3.0 or native_price / ep > 3.0:
            data["entry_price"] = _round_px(native_price)
            if action_raw == "SELL":
                data["stop_loss"] = _round_px(native_price * 1.025)
                data["take_profit"] = _round_px(native_price * 0.95)
            else:
                data["stop_loss"] = _round_px(native_price * 0.975)
                data["take_profit"] = _round_px(native_price * 1.05)

    for k in ("reasons_to_buy", "reasons_to_hold", "reasons_to_sell", "invalidation_triggers", "key_factors"):
        v = data.get(k)
        if not isinstance(v, list):
            data[k] = [str(v)] if v else []
        else:
            data[k] = [str(x).strip() for x in v if str(x).strip()][:6]

    return TradingSignal(**data)


def _build_detailed_reasons(
    symbol: str,
    action: str,
    price: float,
    indicators: Dict[str, Any],
    stop_loss: float,
    take_profit: float,
    risk_level: str,
    edge: float,
    ml_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Generate genuine, indicator-grounded reasons for ALL three actions (BUY, HOLD, SELL)."""
    rsi = float(indicators.get("rsi") if indicators.get("rsi") is not None else 50.0)
    sma20 = float(indicators.get("sma20") or indicators.get("sma_20") or price)
    sma50 = float(indicators.get("sma50") or indicators.get("sma_50") or sma20)
    ema12 = float(indicators.get("ema12") or indicators.get("ema_12") or price)
    ema26 = float(indicators.get("ema26") or indicators.get("ema_26") or price)
    macd_h = float(indicators.get("macd_hist") or 0.0)
    bb_u = float(indicators.get("bb_upper") or price * 1.04)
    bb_l = float(indicators.get("bb_lower") or price * 0.96)
    vwap = float(indicators.get("vwap") or price)
    adx = float(indicators.get("adx_14") or indicators.get("adx") or 0.0)
    pdi = float(indicators.get("plus_di") or 0.0)
    mdi = float(indicators.get("minus_di") or 0.0)
    vol_r = float(indicators.get("volume_ratio") or 1.0)
    atr_pct = float(indicators.get("atr_pct") or 1.8)
    bb_pos = (price - bb_l) / max(bb_u - bb_l, 1e-9)

    ps = lambda v: _fmt_quote_price(v, symbol)

    buy_reasons: List[str] = []
    hold_reasons: List[str] = []
    sell_reasons: List[str] = []
    invalidation: List[str] = []

    if price > sma20:
        buy_reasons.append(f"Price {ps(price)} holds above SMA20 ({ps(sma20)}), keeping short-term trend constructive.")
    else:
        sell_reasons.append(f"Price {ps(price)} trades below SMA20 ({ps(sma20)}), showing short-term selling pressure.")

    if price > sma50:
        buy_reasons.append(f"Price stays above SMA50 ({ps(sma50)}), confirming broader upward structure.")
    else:
        sell_reasons.append(f"Price sits below SMA50 ({ps(sma50)}), signaling overhead medium-term supply.")

    if ema12 > ema26:
        buy_reasons.append(f"EMA12 ({ps(ema12)}) is above EMA26 ({ps(ema26)}) — active bullish moving-average spread.")
    elif ema12 < ema26:
        sell_reasons.append(f"EMA12 ({ps(ema12)}) is below EMA26 ({ps(ema26)}) — bearish momentum crossover.")

    if macd_h > 0:
        buy_reasons.append(f"MACD histogram is positive ({macd_h:+.6g}), showing accelerating upside impulse.")
    elif macd_h < 0:
        sell_reasons.append(f"MACD histogram is negative ({macd_h:+.6g}), showing fading momentum / downside bias.")
    else:
        hold_reasons.append("MACD histogram is flat near zero — directional momentum is undecided.")

    if rsi < 30:
        buy_reasons.append(f"RSI is deeply oversold ({rsi:.1f} < 30), historically raising mean-reversion bounce odds.")
        hold_reasons.append("Oversold dips can extend further in strong downtrends — confirm a green reversal candle first.")
    elif 45 <= rsi <= 64:
        buy_reasons.append(f"RSI sits in a healthy bullish zone ({rsi:.1f}) without being overbought.")
    elif rsi > 70:
        sell_reasons.append(f"RSI is overbought ({rsi:.1f} > 70) — high pullback / profit-taking risk.")
    else:
        hold_reasons.append(f"RSI ({rsi:.1f}) is neutral/transitional — wait for decisive break above 55 or dip bounce.")

    if bb_pos >= 0.90:
        sell_reasons.append(f"Price hugs the upper Bollinger Band ({bb_pos*100:.0f}%B at {ps(bb_u)}), indicating stretched upside.")
    elif bb_pos <= 0.18:
        buy_reasons.append(f"Price is near the lower Bollinger Band ({bb_pos*100:.0f}%B at {ps(bb_l)}), favorable for support buyers.")
    else:
        hold_reasons.append(f"Price rests mid-band ({bb_pos*100:.0f}%B between {ps(bb_l)} and {ps(bb_u)}), lacking extreme band edge.")

    if vol_r >= 1.25:
        if edge >= 0:
            buy_reasons.append(f"Volume expanded to {vol_r:.2f}x the 20-bar average, backing buyer participation.")
        else:
            sell_reasons.append(f"Volume surged to {vol_r:.2f}x avg during weakness, confirming active distribution.")
    elif vol_r < 0.85:
        hold_reasons.append(f"Below-average volume ({vol_r:.2f}x 20-bar avg) raises false-breakout risk.")

    if adx > 0:
        if adx < 20:
            hold_reasons.append(f"ADX is weak ({adx:.1f} < 20), pointing to a choppy range-bound tape.")
        elif pdi > mdi:
            buy_reasons.append(f"ADX trend strength is {adx:.1f} with +DI ({pdi:.1f}) leading -DI ({mdi:.1f}).")
        else:
            sell_reasons.append(f"ADX trend strength is {adx:.1f} with -DI ({mdi:.1f}) leading +DI ({pdi:.1f}).")

    if price > vwap:
        buy_reasons.append(f"Trading above window VWAP ({ps(vwap)}), showing buyers control average cost.")
    elif price < vwap:
        sell_reasons.append(f"Trading below window VWAP ({ps(vwap)}), leaving recent buyers underwater.")

    if ml_result and ml_result.get("status") == "CALIBRATED":
        pu = ml_result["prob_up"] * 100.0
        oa = ml_result["oos_accuracy"]
        if pu >= 55:
            buy_reasons.append(f"Walk-Forward ML assigns {pu:.1f}% upside odds (OOS accuracy {oa}%, n={ml_result['oos_samples']}).")
        elif pu <= 45:
            sell_reasons.append(f"Walk-Forward ML assigns {100-pu:.1f}% downside odds (OOS accuracy {oa}%, n={ml_result['oos_samples']}).")
        else:
            hold_reasons.append(f"Walk-Forward ML odds are near coin-flip ({pu:.1f}% up vs {100-pu:.1f}% down).")

    if atr_pct > 3.5:
        hold_reasons.append(f"High ATR volatility ({atr_pct:.2f}% per bar) warrants smaller size or waiting for calm.")

    if not buy_reasons:
        buy_reasons.append(f"A decisive close back above SMA20 ({ps(sma20)}) with volume > 1.2x would restore bullish bias.")
    if not sell_reasons:
        sell_reasons.append(f"A close below Stop-Loss zone ({ps(stop_loss)}) or bearish MACD flip signals downside risk.")
    if not hold_reasons:
        hold_reasons.append("Risk-reward is acceptable only with strict Stop-Loss execution; avoid chasing sharp candles.")

    # Exact invalidation triggers & trade plan
    tp_dist = abs(take_profit - price)
    tp1 = _round_px(price + tp_dist * 0.55) if action != "SELL" else _round_px(price - tp_dist * 0.55)
    invalidation.append(
        f"Candle close {'above' if action == 'SELL' else 'below'} {ps(stop_loss)} invalidates this {action} thesis."
    )
    invalidation.append(
        f"{'Bullish' if action == 'SELL' else 'Bearish'} EMA12/26 crossover or MACD histogram reversal across zero."
    )
    if rsi > 65:
        invalidation.append(f"RSI rejection from >70 zone while price stalls under {ps(bb_u)}.")
    elif rsi < 38:
        invalidation.append(f"Failure to reclaim {ps(sma20)} after oversold bounce.")

    sizing = (
        "Max 0.5–1% account risk (high volatility)." if risk_level == "high"
        else ("Up to 1.5–2% account risk (calm regime)." if risk_level == "low" else "Standard 1% account risk with hard stop-loss.")
    )

    trade_plan = {
        "entry_zone": f"{ps(price * 0.997)} – {ps(price * 1.003)}",
        "stop_loss_rule": f"{ps(stop_loss)} (ATR-calibrated invalidation level, {atr_pct:.2f}% bar ATR)",
        "tp1": ps(tp1),
        "tp2": ps(take_profit),
        "risk_sizing": sizing,
    }

    return {
        "reasons_to_buy": buy_reasons[:5],
        "reasons_to_hold": hold_reasons[:5],
        "reasons_to_sell": sell_reasons[:5],
        "invalidation_triggers": invalidation[:4],
        "trade_plan": trade_plan,
    }


def _build_technical_fallback_signal(
    model_key: str,
    symbol: str,
    coin_meta: Dict[str, Any],
    indicators: Dict[str, Any],
    timeframe: str = "1h",
    ml_result: Optional[Dict[str, Any]] = None,
    adaptive_weights: Optional[Dict[str, float]] = None,
    model_mode: str = "QUANT_FALLBACK",
) -> Dict[str, Any]:
    """Deterministic multi-factor quantitative engine (EMA/SMA/MACD/RSI/BB/ADX/Volume/ATR + Walk-Forward ML)."""
    sym_u = str(symbol or coin_meta.get("symbol") or "").upper()
    price = _resolve_native_price(sym_u, coin_meta, indicators)

    w = adaptive_weights or {}
    wt_trend = float(w.get("trend", 1.0))
    wt_macd = float(w.get("macd", 1.0))
    wt_rsi = float(w.get("rsi", 1.0))
    wt_bb = float(w.get("bollinger", 1.0))
    wt_vol = float(w.get("volume", 1.0))
    wt_adx = float(w.get("adx", 1.0))

    rsi = float(indicators.get("rsi") if indicators.get("rsi") is not None else (indicators.get("rsi_14") if indicators.get("rsi_14") is not None else 50.0))
    sma20 = float(indicators.get("sma20") or indicators.get("sma_20") or price)
    sma50 = float(indicators.get("sma50") or indicators.get("sma_50") or sma20)
    ema12 = float(indicators.get("ema12") or indicators.get("ema_12") or price)
    ema26 = float(indicators.get("ema26") or indicators.get("ema_26") or price)
    macd_hist = float(indicators.get("macd_hist") or 0.0)
    bb_upper = float(indicators.get("bb_upper") or price * 1.04)
    bb_lower = float(indicators.get("bb_lower") or price * 0.96)
    vol_ratio = float(indicators.get("volume_ratio") or 1.0)
    adx = float(indicators.get("adx_14") or indicators.get("adx") or 0.0)
    pdi = float(indicators.get("plus_di") or 0.0)
    mdi = float(indicators.get("minus_di") or 0.0)
    atr_pct_raw = indicators.get("atr_pct")
    atr_pct = float(atr_pct_raw) if atr_pct_raw is not None and float(atr_pct_raw) > 0 else 1.8
    volatility = float(indicators.get("volatility") or 0.03)
    pct_24h = float(coin_meta.get("price_change_percentage_24h") or indicators.get("pct_change_24h") or 0.0)

    edge = 0.0
    factors: List[str] = []

    # 1. Trend alignment (calibrated weight)
    if price > sma20:
        edge += 12 * wt_trend
        factors.append(f"Price above SMA20 ({_fmt_quote_price(price, sym_u)} > {_fmt_quote_price(sma20, sym_u)})")
    else:
        edge -= 12 * wt_trend
        factors.append(f"Price below SMA20 ({_fmt_quote_price(price, sym_u)} < {_fmt_quote_price(sma20, sym_u)})")
    edge += (10 if price > sma50 else -10) * wt_trend

    if ema12 > ema26:
        edge += 13 * wt_trend
        factors.append("EMA12 > EMA26 bullish crossover")
    elif ema12 < ema26:
        edge -= 13 * wt_trend
        factors.append("EMA12 < EMA26 bearish crossover")

    # 2. MACD momentum
    if macd_hist > 0:
        edge += 18 * wt_macd
        factors.append("MACD histogram positive")
    elif macd_hist < 0:
        edge -= 18 * wt_macd
        factors.append("MACD histogram negative")

    # 3. RSI guardrails — NEVER trigger BUY when overbought (>70)
    if rsi > 72:
        edge -= 32 * wt_rsi
        factors.append(f"Overbought RSI ({rsi:.1f} > 72) — caution against chasing")
    elif rsi > 66:
        edge -= 10 * wt_rsi
        factors.append(f"Elevated RSI ({rsi:.1f})")
    elif 45 <= rsi <= 64:
        edge += 14 * wt_rsi
        factors.append(f"Constructive RSI momentum ({rsi:.1f})")
    elif 30 <= rsi < 45:
        edge -= 4 * wt_rsi
        factors.append(f"Weak/recovering RSI ({rsi:.1f})")
    elif rsi < 30:
        edge += 12 * wt_rsi
        factors.append(f"Oversold RSI bounce zone ({rsi:.1f} < 30)")

    # 4. Bollinger %B
    bb_span = bb_upper - bb_lower
    bb_pos = (price - bb_lower) / bb_span if bb_span > 0 else 0.5
    if bb_pos >= 0.95:
        edge -= 12 * wt_bb
    elif bb_pos <= 0.15:
        edge += 10 * wt_bb
    elif 0.35 <= bb_pos <= 0.72 and ema12 > ema26:
        edge += 6 * wt_bb

    # 5. ADX Directional Bias
    if adx >= 20:
        if pdi > mdi + 2:
            edge += 8 * wt_adx
            factors.append(f"ADX {adx:.1f} confirms +DI directional control")
        elif mdi > pdi + 2:
            edge -= 8 * wt_adx
            factors.append(f"ADX {adx:.1f} confirms -DI selling control")

    # 6. Volume & 24h confirmation
    if vol_ratio >= 1.25:
        edge += (10 if edge >= 0 else -10) * wt_vol
        factors.append(f"Volume expansion ({vol_ratio:.2f}x 20-bar avg)")
    if pct_24h >= 1.5 and rsi <= 68:
        edge += 5
    elif pct_24h <= -3.0:
        edge -= 5

    # 7. Blend Walk-Forward ML calibrated edge when available (up to ±22 pts)
    if ml_result and ml_result.get("status") == "CALIBRATED":
        ml_edge = float(ml_result.get("ml_edge_score") or 0.0)
        ml_rel = float(ml_result.get("reliability_factor") or 0.3)
        edge += max(-22.0, min(22.0, (ml_edge / 100.0) * 24.0 * ml_rel))
        factors.append(f"Walk-Forward ML: P(up)={ml_result['prob_up']*100:.1f}% (OOS {ml_result['oos_accuracy']}%)")

    edge = max(-100.0, min(100.0, edge))

    if rsi > 70 and edge < 35:
        action = "SELL" if edge <= -15 else "HOLD"
    elif edge >= 26 and rsi <= 68:
        action = "BUY"
    elif edge <= -26:
        action = "SELL"
    else:
        action = "HOLD"

    def _clamp(v: float, lo: float = 0.30, hi: float = 0.95) -> float:
        return round(max(lo, min(hi, v)), 3)

    ta_score = _clamp(0.50 + abs(edge) / 140.0)
    ms_score = _clamp(0.45 + (0.28 if (price > sma20) == (price > sma50) else 0.0) + (0.14 if (ema12 > ema26) == (macd_hist >= 0) else -0.06))
    vol_score = _clamp(0.52 + min(0.32, (vol_ratio - 0.7) * 0.28))
    sm_score = _clamp(0.50 + (0.22 if vol_ratio >= 1.2 and (pct_24h > 0) == (action == "BUY") else 0.06) + (-0.10 if rsi > 72 else 0.0))
    ns_score = _clamp(0.50 + max(-0.20, min(0.25, pct_24h / 20.0)) - (0.15 if volatility > 0.07 else 0.0))
    ml_prob_mag = abs((ml_result or {}).get("prob_up", 0.5) - 0.5) * 2.0 if ml_result and ml_result.get("status") == "CALIBRATED" else (abs(edge) / 130.0)
    ai_ml_score = _clamp(0.48 + ml_prob_mag * 0.42)

    cb = {
        "technical_analysis": ta_score,
        "market_structure": ms_score,
        "volume": vol_score,
        "smart_money": sm_score,
        "news_sentiment": ns_score,
        "ai_ml_prediction": ai_ml_score,
    }
    conf = round(
        0.25 * ta_score + 0.20 * ms_score + 0.15 * vol_score
        + 0.15 * sm_score + 0.10 * ns_score + 0.15 * ai_ml_score,
        4,
    )

    # ATR-based dynamic stop-loss & take-profit (R:R >= 1:1.95)
    sl_pct = max(0.014, min(0.065, (atr_pct / 100.0) * 1.4))
    tp_pct = max(sl_pct * 1.95, min(0.14, (atr_pct / 100.0) * 2.8))
    if action == "SELL":
        stop_loss = _round_px(price * (1.0 + sl_pct))
        take_profit = _round_px(price * (1.0 - tp_pct))
    else:
        stop_loss = _round_px(price * (1.0 - sl_pct))
        take_profit = _round_px(price * (1.0 + tp_pct))

    risk_level = "high" if (volatility > 0.065 or rsi > 74 or rsi < 24) else ("low" if volatility < 0.032 and 40 <= rsi <= 62 else "medium")
    p_str = _fmt_quote_price(price, sym_u)
    s20_str = _fmt_quote_price(sma20, sym_u)
    sl_str = _fmt_quote_price(stop_loss, sym_u)
    tp_str = _fmt_quote_price(take_profit, sym_u)

    reasons_bundle = _build_detailed_reasons(
        sym_u, action, price, indicators, stop_loss, take_profit, risk_level, edge, ml_result
    )

    ml_sentence = ""
    if ml_result and ml_result.get("status") == "CALIBRATED":
        ml_sentence = (
            f" Walk-Forward L2 ML calibrated on {ml_result['train_samples']} candles "
            f"(OOS accuracy {ml_result['oos_accuracy']}% across {ml_result['oos_samples']} bars) "
            f"assigns {ml_result['prob_up']*100:.1f}% upside / {ml_result['prob_down']*100:.1f}% downside probability."
        )

    signal_dict: Dict[str, Any] = {
        "action": action,
        "confidence": conf,
        "confidence_breakdown": cb,
        "time_horizon": "short",
        "reasoning": (
            f"Adaptive Quant Engine scored {sym_u} at {edge:+.0f}/100 ({action}) using "
            f"RSI {rsi:.1f}, price {p_str} vs SMA20 {s20_str}, EMA12/26 trend, MACD histogram, "
            f"Bollinger %B ({bb_pos:.2f}), and volume ratio {vol_ratio:.2f}x. "
            f"ATR-sized risk bounds: SL {sl_str} / TP {tp_str}."
        ),
        "detailed_explanation": (
            f"{sym_u} ({timeframe}) currently trades at {p_str} with an overall calibrated score of {edge:+.0f}/100 "
            f"favoring {action}. Trend structure places price {'above' if price > sma20 else 'below'} SMA20 ({s20_str}) "
            f"and EMA12 {'above' if ema12 >= ema26 else 'below'} EMA26, while MACD histogram reads {macd_hist:+.6g} "
            f"and RSI(14) is {rsi:.1f} ({'overbought' if rsi > 70 else 'oversold' if rsi < 30 else 'balanced'}). "
            f"Volume participation sits at {vol_ratio:.2f}x its 20-bar average inside a {atr_pct:.2f}% ATR volatility profile."
            f"{ml_sentence} Remember: analytical confidence is not a guaranteed probability of profit — respect SL {sl_str}."
        ),
        **reasons_bundle,
        "key_factors": factors[:5] or [f"RSI at {rsi:.1f}", f"Price {p_str} vs SMA20 {s20_str}"],
        "indicator_summary": (
            f"RSI {rsi:.1f} | SMA20 {s20_str} | EMA12 {'>' if ema12 >= ema26 else '<'} EMA26 | "
            f"MACD Hist {macd_hist:+.6g} | Vol {vol_ratio:.2f}x"
        ),
        "risk_level": risk_level,
        "entry_price": _round_px(price),
        "stop_loss": stop_loss,
        "take_profit": take_profit,
    }

    from services.trade_intelligence import build_full_trade_intelligence
    trade_intel = build_full_trade_intelligence(signal_dict, indicators, coin_meta)

    display_name = MODEL_MAP.get(model_key, ("quant_ml", "", model_key, "", "", ""))[2]
    is_native_ml = model_key == "quant_ml"
    return {
        "model_key": model_key,
        "model_display": display_name if is_native_ml else f"{display_name} (Quant Technical Engine)",
        "model_mode": "CALIBRATED_QUANT_ML" if is_native_ml else model_mode,
        "symbol": symbol,
        "timeframe": timeframe,
        "signal": signal_dict,
        "trade_intelligence": trade_intel,
        "ml_calibration": ml_result,
        "notice": (
            "Adaptive Walk-Forward ML + Trade Intelligence Engine active"
            if is_native_ml
            else "Quant Technical Engine fallback active (API key not configured or provider throttled)"
        ),
    }


def build_consensus_summary(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Combine multiple model verdicts into one transparent weighted consensus summary."""
    valid = [r for r in results if isinstance(r, dict) and r.get("signal")]
    if not valid:
        return {}
    votes = {"BUY": 0, "HOLD": 0, "SELL": 0}
    weighted = {"BUY": 0.0, "HOLD": 0.0, "SELL": 0.0}
    live_count = 0
    for r in valid:
        sig = r["signal"]
        act = str(sig.get("action") or "HOLD").upper()
        if act not in votes:
            act = "HOLD"
        conf = float(sig.get("confidence") or 0.5)
        mode_bonus = 1.25 if r.get("model_mode") == "LIVE_LLM" else (1.1 if r.get("model_mode") == "CALIBRATED_QUANT_ML" else 0.9)
        if r.get("model_mode") == "LIVE_LLM":
            live_count += 1
        votes[act] += 1
        weighted[act] += conf * mode_bonus

    total_w = sum(weighted.values()) or 1.0
    winner = max(weighted.items(), key=lambda kv: kv[1])[0]
    agreement_pct = round((votes[winner] / len(valid)) * 100.0, 1)
    weighted_share_pct = round((weighted[winner] / total_w) * 100.0, 1)
    disagreement = votes["BUY"] > 0 and votes["SELL"] > 0

    if disagreement:
        note = "Models actively disagree (both BUY and SELL votes present) — favor reduced size or wait for confirmation."
    elif agreement_pct >= 75:
        note = f"Strong {agreement_pct:.0f}% multi-model alignment behind {winner}."
    else:
        note = f"Mixed consensus ({votes['BUY']} BUY / {votes['HOLD']} HOLD / {votes['SELL']} SELL) — verify Trade Intelligence Risk Gate."

    return {
        "winning_action": winner,
        "votes": votes,
        "total_models": len(valid),
        "live_llm_models": live_count,
        "agreement_pct": agreement_pct,
        "weighted_conviction_pct": weighted_share_pct,
        "has_disagreement": disagreement,
        "summary": note,
    }


async def generate_signal(
    model_key: str,
    symbol: str,
    coin_meta: Dict[str, Any],
    indicators: Dict[str, Any],
    timeframe: str,
    session_id: str,
    ml_result: Optional[Dict[str, Any]] = None,
    learning_context: str = "",
    adaptive_weights: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Call the selected model and return validated TradingSignal + Trade Intelligence."""
    if model_key not in MODEL_MAP:
        raise ValueError(f"Unknown model_key: {model_key}")

    provider, api_model_id, display_name, _cat, _desc, _env = MODEL_MAP[model_key]
    if provider == "quant_ml":
        return _build_technical_fallback_signal(
            model_key, symbol, coin_meta, indicators, timeframe,
            ml_result=ml_result, adaptive_weights=adaptive_weights, model_mode="CALIBRATED_QUANT_ML",
        )

    if not _provider_configured(provider):
        return _build_technical_fallback_signal(
            model_key, symbol, coin_meta, indicators, timeframe,
            ml_result=ml_result, adaptive_weights=adaptive_weights, model_mode="QUANT_FALLBACK",
        )

    native_price = _resolve_native_price(symbol, coin_meta, indicators)
    prompt = _build_prompt(symbol, coin_meta, indicators, timeframe, learning_context=learning_context)
    last_err: Optional[str] = None

    for attempt in range(2):
        call_prompt = prompt if attempt == 0 else (
            f"Your previous reply was not valid JSON ({last_err}). Return ONLY a single JSON object.\n\n{prompt}"
        )
        try:
            if provider == "gemini":
                raw = await _call_gemini_rest(api_model_id, call_prompt)
            elif provider == "anthropic":
                raw = await _call_anthropic_rest(api_model_id, call_prompt)
            elif provider == "openai":
                raw = await _call_openai_compat_rest(
                    "openai", "https://api.openai.com/v1/chat/completions", _get_key("OPENAI_API_KEY"), api_model_id, call_prompt
                )
            elif provider == "deepseek":
                raw = await _call_openai_compat_rest(
                    "deepseek", "https://api.deepseek.com/chat/completions", _get_key("DEEPSEEK_API_KEY"), api_model_id, call_prompt
                )
            else:
                return _build_technical_fallback_signal(
                    model_key, symbol, coin_meta, indicators, timeframe,
                    ml_result=ml_result, adaptive_weights=adaptive_weights,
                )

            block = _extract_json(raw) or raw
            data = json.loads(block)
            signal = _normalize_confidence_signal(data, symbol=symbol, native_price=native_price)
            signal_dict = signal.model_dump()

            # Fill any missing BUY/HOLD/SELL comparison fields using real indicator facts
            fallback_bundle = _build_detailed_reasons(
                symbol,
                signal_dict["action"],
                float(signal_dict.get("entry_price") or native_price),
                indicators,
                float(signal_dict.get("stop_loss") or native_price * 0.97),
                float(signal_dict.get("take_profit") or native_price * 1.05),
                signal_dict.get("risk_level") or "medium",
                25.0 if signal_dict["action"] == "BUY" else (-25.0 if signal_dict["action"] == "SELL" else 0.0),
                ml_result,
            )
            for key in ("reasons_to_buy", "reasons_to_hold", "reasons_to_sell", "invalidation_triggers"):
                if not signal_dict.get(key):
                    signal_dict[key] = fallback_bundle[key]
            if not signal_dict.get("trade_plan"):
                signal_dict["trade_plan"] = fallback_bundle["trade_plan"]
            if not signal_dict.get("detailed_explanation"):
                signal_dict["detailed_explanation"] = signal_dict.get("reasoning", "")

            from services.trade_intelligence import build_full_trade_intelligence
            trade_intel = build_full_trade_intelligence(signal_dict, indicators, coin_meta)

            return {
                "model_key": model_key,
                "model_display": display_name,
                "model_mode": "LIVE_LLM",
                "symbol": symbol,
                "timeframe": timeframe,
                "signal": signal_dict,
                "trade_intelligence": trade_intel,
                "ml_calibration": ml_result,
            }
        except (json.JSONDecodeError, ValidationError) as e:
            last_err = f"{type(e).__name__}: {e}"
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
            return _build_technical_fallback_signal(
                model_key, symbol, coin_meta, indicators, timeframe,
                ml_result=ml_result, adaptive_weights=adaptive_weights,
            )

    return _build_technical_fallback_signal(
        model_key, symbol, coin_meta, indicators, timeframe,
        ml_result=ml_result, adaptive_weights=adaptive_weights,
    )
