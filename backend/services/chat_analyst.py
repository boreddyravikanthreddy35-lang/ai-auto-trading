"""AI Analyst — Intent-Aware Human-Like Crypto Strategist & Doubt-Clarifier.

Fixes:
- Strict intent detection (`greeting`, `thanks`, `concept`, `coin`, `risk`, `market`, `signal`):
  - Simple greetings ("hi", "hello", "hey") get a warm, brief 1-2 sentence reply — NO unprompted
    market dumps or hit-rate lectures!
  - Only injects the live market snapshot when the user actually asks about today's market,
    coins, gainers/losers, or macro conditions (never pollutes concept doubts or greetings).
  - Never repeats SignalForge's hit-rate stat unless the user asks about accuracy/calibration.
  - Strips stray LaTeX `$...$` math (e.g. `$n=137$` -> `n=137`).
- Smart offline `SignalForge Desk Analyst`: actually reads `user_message` and responds
  appropriately to greetings, trading concepts (RSI, MACD, EMA/SMA, Stop-Loss, DCA, Leverage,
  Support/Resistance, Risk Sizing), specific coins, risk scenarios, signal doubts, AND live
  market snapshots — NEVER returns the same copy-pasted block for every question!
"""
import asyncio
import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from services import ai_signals as ai_sig
from services import market_data as md
from services import signal_learning as sl

_CHAT_TIMEOUT_SECS = 24.0
_MARKET_CTX_CACHE: Tuple[float, str, List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], float] = (
    0.0, "", [], {}, {}, 88.0
)
_MARKET_CTX_TTL = 45.0

CHAT_MODEL_MAP: Dict[str, Tuple[str, str, str, str]] = {
    "gemini": ("gemini", "models/gemini-2.5-pro", "Gemini 2.5 Pro", "Deep human-like reasoning (recommended)"),
    "gemini_flash": ("gemini", "models/gemini-2.5-flash", "Gemini 2.5 Flash", "Fast conversational replies"),
    "gemini_next": ("gemini", "models/gemini-3.1-pro-preview", "Gemini 3.1 Pro", "Flagship multi-angle reasoning"),
    "gemma_quant": ("gemini", "models/gemma-4-31b-it", "Gemma 4 31B", "Open-weights second opinion"),
    "claude": ("anthropic", "claude-sonnet-4-5-20250929", "Claude Sonnet 4.5", "Optional API key"),
    "openai": ("openai", "gpt-4.1", "GPT-4.1", "Optional API key"),
    "deepseek": ("deepseek", "deepseek-reasoner", "DeepSeek R1", "Optional API key"),
    "quant_analyst": ("quant_ml", "sf-desk-analyst-v2", "Offline Quick Analyst", "No-LLM deterministic helper"),
}

MARKET_SYSTEM_PROMPT = """You are SignalForge AI Analyst — a sharp, warm, natural human-like crypto trading mentor.

CRITICAL RULES (follow strictly every single turn):
1. ANSWER ONLY WHAT THE USER ACTUALLY ASKED.
   - If the user says "hi", "hello", "hey", "how are you": reply warmly in 1-2 short natural sentences and ask what they'd like help with. DO NOT dump market stats, Fear & Greed, prices, or hit rates unprompted!
   - If the user asks "thanks" / "ok" / "got it": acknowledge warmly in 1 sentence.
   - If the user asks a concept doubt ("what is RSI?", "what is stop loss?", "explain MACD"): teach THAT exact concept clearly in plain everyday English with a short concrete example. Do NOT drift into unrelated market recaps.
   - If the user asks about a specific coin ("how is SOL?", "compare BTC and ETH"): focus directly on those coin(s) using ONLY verified live data if provided.
   - If the user asks "what's today's market?" / "how is it growing?": give a rich, clear multi-angle breakdown (**Market Pulse**, **What's Moving**, **Bull Case vs Bear Case**, **Risk & Next Steps**).
   - If discussing a specific trading signal: answer their exact angle using the exact native quote currency (₹ for INR pairs, $ for USDT pairs — never mix currencies).
2. NEVER mention SignalForge's historical hit rate or calibration stats UNLESS the user explicitly asks about accuracy, win rate, calibration, or model performance.
3. NEVER use LaTeX math formatting like `$n=137$` or `$x$`. Write plain text like `n=137`.
4. NEVER invent live prices, headlines, or guaranteed profits. If live data is not in context, say so honestly.
5. Vary your phrasing naturally — never repeat the same canned opening across messages.
6. End every substantive answer (except casual greetings/thanks) with:

FOLLOW_UPS:
- <short natural follow-up question 1>
- <short natural follow-up question 2>
- <short natural follow-up question 3>
"""

_COIN_ALIASES = {
    "btc": "BTC", "bitcoin": "BTC",
    "eth": "ETH", "ethereum": "ETH",
    "sol": "SOL", "solana": "SOL",
    "bnb": "BNB", "binance": "BNB",
    "xrp": "XRP", "ripple": "XRP",
    "ada": "ADA", "cardano": "ADA",
    "doge": "DOGE", "dogecoin": "DOGE",
    "trx": "TRX", "tron": "TRX",
    "dot": "DOT", "polkadot": "DOT",
    "ltc": "LTC", "litecoin": "LTC",
    "pol": "POL", "matic": "POL", "polygon": "POL",
    "avax": "AVAX", "avalanche": "AVAX",
    "link": "LINK", "chainlink": "LINK",
    "uni": "UNI", "uniswap": "UNI",
    "sui": "SUI", "apt": "APT", "near": "NEAR",
    "pepe": "PEPE", "shib": "SHIB", "xmr": "XMR", "zec": "ZEC",
}

_CONCEPT_KB: List[Tuple[Tuple[str, ...], str, str]] = [
    (
        ("rsi", "relative strength"),
        "RSI (Relative Strength Index)",
        "**RSI** measures how fast price has been moving up or down on a scale of **0 to 100**.\n\n"
        "- **Above 70 (Overbought):** Buyers pushed price hard — like a rubber band stretched far up. It can still climb, but pullback risk rises.\n"
        "- **Below 30 (Oversold):** Sellers pushed price hard — bounce odds improve once selling slows down.\n"
        "- **45–65 (Balanced/Bullish):** Healthy trend momentum without extreme overheating.\n\n"
        "**Tip:** Never buy/sell on RSI alone — pair it with trend (SMA/EMA) and volume.",
    ),
    (
        ("macd",),
        "MACD (Moving Average Convergence Divergence)",
        "**MACD** compares a fast average (EMA 12) and a slow average (EMA 26) to spot momentum shifts.\n\n"
        "- **Positive Histogram:** Short-term momentum is pulling **ahead** (bullish impulse building).\n"
        "- **Negative Histogram:** Momentum is slipping **below** the signal line (bearish pressure).\n"
        "- **Crossovers:** Most reliable when paired with trend direction and above-average volume — choppy sideways markets cause fake crossovers.",
    ),
    (
        ("stop loss", "stop-loss", "stoploss", " sl "),
        "Stop-Loss",
        "A **Stop-Loss** is your automatic safety exit if a trade goes against you — like a seatbelt before you drive.\n\n"
        "**Simple example:** With ₹10,000 capital and 1% max risk (₹100), if your stop-loss is 2% below entry, your position size is ₹5,000 (`₹5,000 × 2% = ₹100 max loss`).\n"
        "Set stop-losses at **technical invalidation levels** (below support or ATR distance), never random round numbers.",
    ),
    (
        ("ema", "sma", "moving average"),
        "SMA & EMA (Moving Averages)",
        "Moving averages smooth out noisy candles to reveal the true trend direction:\n\n"
        "- **SMA (Simple Moving Average):** Treats every candle equally — great for big-picture support/resistance (SMA20, SMA50).\n"
        "- **EMA (Exponential Moving Average):** Reacts faster to recent candles (EMA12, EMA26) — great for early trend shifts.\n\n"
        "When **price > SMA20** and **EMA12 > EMA26**, buyers generally hold short-term control.",
    ),
    (
        ("bollinger", "bb"),
        "Bollinger Bands",
        "**Bollinger Bands** draw a dynamic volatility channel around SMA20 (typically ±2 standard deviations).\n\n"
        "- **Near Upper Band (>85%B):** Price is stretched high — watch for mean-reversion pullback or strong breakout volume.\n"
        "- **Near Lower Band (<18%B):** Price is stretched low — potential support/bounce zone.\n"
        "- **Squeeze (tight bands):** Quiet consolidation that often precedes a sharp move either direction.",
    ),
    (
        ("dca", "dollar cost", "sip"),
        "DCA (Dollar-Cost Averaging)",
        "**DCA** means investing fixed amounts on a regular schedule (weekly/monthly) instead of guessing the exact bottom.\n\n"
        "- **Benefit:** Removes emotional FOMO and lowers your average entry during dips.\n"
        "- **Watch out:** Only suits assets you have long-term conviction in — don't blindly DCA weak speculative coins falling structurally.",
    ),
    (
        ("leverage", "margin", "futures"),
        "Leverage & Futures Risk",
        "**Leverage** borrows capital to amplify both gains AND losses — a 10x long loses **100%** (liquidation) on just a ~10% drop (even less with fees).\n\n"
        "For beginners and volatile crypto markets, **spot trading without leverage** and strict position sizing protects your capital far better.",
    ),
    (
        ("support", "resistance"),
        "Support & Resistance",
        "- **Support:** A price floor where buyers have repeatedly stepped in to pause drops.\n"
        "- **Resistance:** A price ceiling where sellers repeatedly took profits.\n\n"
        "Think of them as **zones**, not exact single numbers. When strong volume breaks resistance, that old ceiling often flips into new support.",
    ),
    (
        ("fear", "greed"),
        "Fear & Greed Index",
        "The **Fear & Greed Index (0–100)** summarizes crowd psychology using volatility, momentum, dominance, and sentiment:\n\n"
        "- **0–24 (Extreme Fear):** Crowd is panicked — historically near oversold bottoms, though fear can stay elevated longer than expected.\n"
        "- **45–55 (Neutral):** No extreme emotion.\n"
        "- **75–100 (Extreme Greed):** Heavy FOMO — higher pullback risk.",
    ),
    (
        ("inr", "usdt", "tax", "tds", "india"),
        "INR vs USDT Pairs & Risk Notes",
        "- **INR pairs (e.g. BTCINR)** trade directly in rupees (`₹`), matching local fiat liquidity.\n"
        "- **USDT pairs (e.g. BTCUSDT)** trade against dollar-pegged stablecoins (`$`), usually with deeper global order books.\n\n"
        "Remember: Indian crypto taxation/TDS rules apply to realized gains and trades — verify current rules with a qualified tax advisor.",
    ),
]


def get_chat_models_catalog() -> List[Dict[str, Any]]:
    out = []
    for key, (provider, model_id, display, desc) in CHAT_MODEL_MAP.items():
        conf = ai_sig._provider_configured(provider)
        out.append({
            "key": key,
            "display_name": display,
            "provider": provider,
            "model_id": model_id,
            "description": desc,
            "configured": conf,
            "mode_label": "LIVE LLM" if (conf and provider != "quant_ml") else ("OFFLINE" if provider == "quant_ml" else "FALLBACK → GEMINI"),
        })
    return out


def _detect_coins(text: str) -> List[str]:
    low = re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower())
    words = set(low.split())
    found: List[str] = []
    for alias, sym in _COIN_ALIASES.items():
        if alias in words and sym not in found:
            found.append(sym)
    return found


def _classify_intent(text: str, has_signal: bool = False) -> str:
    clean = re.sub(r"[^a-z0-9\s%]", " ", str(text or "").lower()).strip()
    words = clean.split()
    if not clean:
        return "greeting"
    # Casual greetings
    if len(words) <= 4 and re.fullmatch(
        r"(hi+|he+y+|hello+|hlo|hola|namaste|yo|sup|good\s+(morning|afternoon|evening|night)|how\s+are\s+you(\s+doing)?)(\s+(there|ai|bot|bro|sir|friend|analyst))?",
        clean,
    ):
        return "greeting"
    if len(words) <= 4 and re.fullmatch(r"(thanks?|thank\s+you|thx|ok+|okay|cool|nice|got\s+it|bye+|good)", clean):
        return "thanks"
    # Explicit accuracy / calibration questions
    if any(k in clean for k in ("hit rate", "accuracy", "calibration", "win rate", "track record", "how accurate")):
        return "calibration"
    # Pure concept doubts (prioritize before broad market keywords)
    if any(k in clean for k in ("what is", "what are", "explain", "meaning of", "how does", "how do i use", "define ", "difference between")):
        return "concept"
    # Risk / scenario sizing (prioritize before "market" when asking "if market drops 5%")
    if any(k in clean for k in ("drop", "drops", "crash", "size", "sizing", "how much", "risk", "safe", "buy now", "stop loss", "stop-loss", "lose", "invest")):
        return "risk"
    # Market overview questions
    if any(k in clean for k in ("today", "market", "grow", "growing", "growth", "macro", "overall", "gainer", "loser", "dominance", "cap", "trending", "news", "pulse", "which coin", "best coin")):
        return "market"
    if _detect_coins(clean):
        return "coin"
    return "signal" if has_signal else "general"


def _fmt_price_sym(val: Any, sym: str) -> str:
    try:
        return ai_sig._fmt_quote_price(float(val), sym)
    except Exception:
        return "—"


def _clean_latex(text: str) -> str:
    """Strip accidental inline LaTeX like `$n=137$` while preserving real prices like `$49,570`."""
    return re.sub(r"\$([A-Za-z][A-Za-z0-9_]*\s*[=<>≤≥]\s*[^$\n]{1,20})\$", r"\1", str(text or ""))


async def _fetch_live_market_bundle(db=None, include_calibration: bool = False) -> Tuple[str, List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], float]:
    global _MARKET_CTX_CACHE
    now = time.time()
    if _MARKET_CTX_CACHE[1] and now - _MARKET_CTX_CACHE[0] < _MARKET_CTX_TTL and not include_calibration:
        return _MARKET_CTX_CACHE[1], _MARKET_CTX_CACHE[2], _MARKET_CTX_CACHE[3], _MARKET_CTX_CACHE[4], _MARKET_CTX_CACHE[5]

    g_res, fg_res, mk_res, fx_res = await asyncio.gather(
        md.coingecko_global(),
        md.fear_and_greed_index(),
        md.coingecko_markets(vs_currency="usd", per_page=30),
        md.get_usdt_inr_rate(),
        return_exceptions=True,
    )
    g_data = g_res if isinstance(g_res, dict) else {}
    fg_data = fg_res if isinstance(fg_res, dict) else {}
    markets = mk_res if isinstance(mk_res, list) else []
    fx = float(fx_res) if isinstance(fx_res, (int, float)) and fx_res > 0 else 88.0

    lines: List[str] = ["LIVE VERIFIED MARKET SNAPSHOT:"]
    mcap = g_data.get("total_market_cap_usd") or g_data.get("total_market_cap")
    vol = g_data.get("total_volume_24h_usd") or g_data.get("total_volume")
    chg = g_data.get("market_cap_change_percentage_24h_usd") or g_data.get("market_cap_change_24h")
    if mcap:
        lines.append(f"- Total Crypto Market Cap: ${float(mcap)/1e12:.2f}T (24h change: {float(chg or 0):+.2f}%)")
    if vol:
        lines.append(f"- Global 24h Trading Volume: ${float(vol)/1e9:.1f}B")
    if g_data.get("btc_dominance") is not None:
        lines.append(f"- Dominance: BTC {float(g_data['btc_dominance']):.1f}% | ETH {float(g_data.get('eth_dominance') or 0):.1f}%")
    if fg_data.get("value") is not None:
        lines.append(f"- Fear & Greed Index: {fg_data['value']}/100 ({fg_data.get('classification') or fg_data.get('value_classification') or '—'})")
    lines.append(f"- Reference FX: 1 USDT ≈ ₹{fx:.2f}")

    if markets:
        top8 = [
            f"{m.get('symbol','').upper()} ${float(m.get('current_price') or 0):,.4g} ({float(m.get('price_change_percentage_24h') or 0):+.2f}%)"
            for m in markets[:8]
        ]
        lines.append("- Major Live Coins: " + " | ".join(top8))
        ranked = [m for m in markets if m.get("price_change_percentage_24h") is not None]
        gainers = sorted(ranked, key=lambda x: float(x.get("price_change_percentage_24h") or 0), reverse=True)[:4]
        losers = sorted(ranked, key=lambda x: float(x.get("price_change_percentage_24h") or 0))[:4]
        lines.append("- Top 24h Gainers: " + ", ".join(f"{x.get('symbol','').upper()} {float(x.get('price_change_percentage_24h') or 0):+.2f}%" for x in gainers))
        lines.append("- Top 24h Losers: " + ", ".join(f"{x.get('symbol','').upper()} {float(x.get('price_change_percentage_24h') or 0):+.2f}%" for x in losers))

    ctx = "\n".join(lines)
    _MARKET_CTX_CACHE = (now, ctx, markets, g_data, fg_data, fx)

    if include_calibration and db is not None:
        try:
            cal = await sl.get_calibration_snapshot(db)
            if cal and (cal.get("total_graded") or 0) > 0:
                ctx += (
                    f"\n- SignalForge Real Graded Calibration: n={cal['total_graded']}, "
                    f"overall_hit_rate={cal.get('overall_hit_rate_pct')}%, "
                    f"best_model={cal.get('best_model') or 'collecting'}."
                )
        except Exception:
            pass
    return ctx, markets, g_data, fg_data, fx


async def build_live_market_context(db=None) -> str:
    ctx, *_ = await _fetch_live_market_bundle(db=db, include_calibration=False)
    return ctx


def build_context(signal_doc: Dict[str, Any], model_key: str) -> str:
    sym = str(signal_doc.get("symbol") or "BTCUSDT").upper()
    results = signal_doc.get("results") or []
    target = next((r for r in results if r.get("model_key") == model_key), results[0] if results else {})
    sig = target.get("signal") or {}
    intel = target.get("trade_intelligence") or {}
    decision = intel.get("decision_engine") or {}
    agents = intel.get("five_agents") or {}
    ind = signal_doc.get("indicators") or {}
    ml = target.get("ml_calibration") or signal_doc.get("ml_calibration") or {}
    cs = signal_doc.get("consensus_summary") or {}

    lines = [
        f"ACTIVE SIGNAL CONTEXT ({sym} · {signal_doc.get('timeframe', '1h')}):",
        f"- Model: {target.get('model_display', model_key)} ({target.get('model_mode', 'QUANT')})",
        f"- Action: {sig.get('action')} | Confidence: {round(float(sig.get('confidence') or 0)*100, 1)}% | Risk: {sig.get('risk_level')}",
        f"- Quote Currency: {'INR (₹)' if sym.endswith('INR') else 'USDT ($)'}",
        f"- Entry: {_fmt_price_sym(sig.get('entry_price'), sym)} | Stop Loss: {_fmt_price_sym(sig.get('stop_loss'), sym)} | Take Profit: {_fmt_price_sym(sig.get('take_profit'), sym)}",
        f"- Trade Intelligence Verdict: {decision.get('verdict')} ({decision.get('trade_score')}/100) — {decision.get('reason')}",
        f"- 5 Agents: Trend={agents.get('trend',{}).get('score','—')}/100, Liquidity={agents.get('liquidity',{}).get('score','—')}/100, Volume={agents.get('volume',{}).get('score','—')}/100, Sentiment={agents.get('sentiment',{}).get('score','—')}/100, Risk={agents.get('risk',{}).get('score','—')}/100 (R:R 1:{agents.get('risk',{}).get('rr_ratio','—')})",
        f"- Thesis: {sig.get('detailed_explanation') or sig.get('reasoning')}",
        f"- Reasons to BUY: {sig.get('reasons_to_buy') or []}",
        f"- Reasons to HOLD: {sig.get('reasons_to_hold') or []}",
        f"- Reasons to SELL: {sig.get('reasons_to_sell') or []}",
        f"- Invalidation Triggers: {sig.get('invalidation_triggers') or []}",
        f"- Indicators (native quote): {json.dumps(ind)}",
    ]
    if ml and ml.get("status") == "CALIBRATED":
        lines.append(
            f"- Walk-Forward ML: action={ml.get('ml_action')}, P(up)={round(float(ml.get('prob_up',0.5))*100,1)}%, "
            f"OOS_accuracy={ml.get('oos_accuracy')}%, split={ml.get('train_samples')}/{ml.get('oos_samples')}"
        )
    if cs:
        lines.append(f"- Multi-Model Consensus: {cs.get('winning_action')} | votes={cs.get('votes')} | {cs.get('agreement_pct')}% agreement")
    return "\n".join(lines)


def _extract_followups(text: str) -> Tuple[str, List[str]]:
    raw = str(text or "").strip()
    m = re.search(r"\n\s*\*{0,2}FOLLOW_UPS:?\*{0,2}\s*\n((?:[-•*]\s+.+\n?)+)\s*$", raw, re.IGNORECASE)
    if not m:
        return raw, []
    body = raw[: m.start()].strip()
    fups = [re.sub(r"^[-•*]\s+", "", ln).strip() for ln in m.group(1).splitlines() if ln.strip()]
    return body, [q for q in fups if 5 <= len(q) <= 120][:3]


def _intent_followups(intent: str, symbol: str = "BTCUSDT") -> List[str]:
    if intent in ("greeting", "thanks"):
        return [
            "What's today's crypto market & how is it growing?",
            "Explain RSI and stop-loss in simple words",
            "How much should I risk per trade?",
        ]
    if intent == "concept":
        return [
            "Give me a real trade example with numbers",
            "What's the biggest mistake beginners make with this?",
            "How's today's live market looking?",
        ]
    if intent == "market":
        return [
            "Compare BTC vs ETH vs SOL risk right now",
            "Should I buy now or wait for a pullback?",
            "Explain today's Fear & Greed reading simply",
        ]
    return [
        f"What if {symbol} drops 5% — what is the game plan?",
        f"What are the main risks before entering {symbol}?",
        f"Explain this {symbol} view in beginner terms",
    ]


async def _call_gemini_chat_rest(model_id: str, context: str, history: List[Dict[str, Any]], user_message: str) -> str:
    key = ai_sig._get_key("GEMINI_API_KEY", "GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY not configured")

    candidates = [model_id]
    if model_id == "models/gemini-3.1-pro-preview":
        candidates.extend(["models/gemini-2.5-pro", "models/gemini-2.5-flash"])
    elif model_id == "models/gemini-2.5-pro":
        candidates.append("models/gemini-2.5-flash")
    elif model_id == "models/gemma-4-31b-it":
        candidates.append("models/gemini-2.5-flash")

    contents: List[Dict[str, Any]] = []
    if context:
        contents.append({"role": "user", "parts": [{"text": f"Reference context (use ONLY if relevant to what the user asks):\n{context}"}]})
        contents.append({"role": "model", "parts": [{"text": "Understood. I will answer strictly what the user asks and only pull in numbers when relevant."}]})
    for h in history[-10:]:
        role = "user" if h.get("role") == "user" else "model"
        txt = str(h.get("content") or "").strip()
        if txt:
            contents.append({"role": role, "parts": [{"text": txt}]})
    contents.append({"role": "user", "parts": [{"text": user_message}]})

    last_err = ""
    async with httpx.AsyncClient(timeout=_CHAT_TIMEOUT_SECS) as client:
        for cid in candidates:
            if ai_sig._is_llm_cooling(f"gemini:{cid}"):
                continue
            url = f"https://generativelanguage.googleapis.com/v1beta/{cid}:generateContent"
            payload: Dict[str, Any] = {
                "contents": contents,
                "generationConfig": {"temperature": 0.5, "maxOutputTokens": 1800},
            }
            if "gemma" in cid:
                hist_txt = "\n".join(f"{'User' if h.get('role')=='user' else 'Assistant'}: {h.get('content','')}" for h in history[-6:])
                payload["contents"] = [
                    {"role": "user", "parts": [{"text": f"{MARKET_SYSTEM_PROMPT}\n\n{context}\n\n{hist_txt}\n\nUser: {user_message}"}]}
                ]
            else:
                payload["systemInstruction"] = {"parts": [{"text": MARKET_SYSTEM_PROMPT}]}
            try:
                resp = await client.post(url, params={"key": key}, json=payload)
                if resp.status_code != 200:
                    last_err = f"{cid} HTTP {resp.status_code}"
                    if resp.status_code == 429:
                        ai_sig._mark_llm_cooldown(f"gemini:{cid}", 45.0)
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
                last_err = f"{cid}: {type(e).__name__}"
                continue
    raise RuntimeError(last_err or "Gemini chat failed")


async def _call_other_llm_chat(provider: str, model_id: str, context: str, history: List[Dict[str, Any]], user_message: str) -> str:
    sys_msg = MARKET_SYSTEM_PROMPT + (f"\n\n{context}" if context else "")
    msgs = [{"role": "user" if h.get("role") == "user" else "assistant", "content": str(h.get("content") or "")} for h in history[-10:] if h.get("content")]
    msgs.append({"role": "user", "content": user_message})

    async with httpx.AsyncClient(timeout=_CHAT_TIMEOUT_SECS) as client:
        if provider == "anthropic":
            key = ai_sig._get_key("ANTHROPIC_API_KEY")
            if not key:
                raise RuntimeError("ANTHROPIC_API_KEY missing")
            r = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": model_id, "max_tokens": 1600, "system": sys_msg, "messages": msgs},
            )
            r.raise_for_status()
            return "".join(str(b.get("text") or "") for b in (r.json().get("content") or []) if b.get("type") == "text")

        if provider in ("openai", "deepseek"):
            url = "https://api.openai.com/v1/chat/completions" if provider == "openai" else "https://api.deepseek.com/chat/completions"
            key = ai_sig._get_key("OPENAI_API_KEY" if provider == "openai" else "DEEPSEEK_API_KEY")
            if not key:
                raise RuntimeError(f"{provider} key missing")
            r = await client.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": model_id, "messages": [{"role": "system", "content": sys_msg}, *msgs], "max_tokens": 1600, "temperature": 0.5},
            )
            r.raise_for_status()
            return str((((r.json().get("choices") or [{}])[0].get("message") or {}).get("content")) or "")

    raise RuntimeError(f"Unsupported provider {provider}")


def _smart_desk_reply(
    intent: str,
    user_message: str,
    signal_doc: Optional[Dict[str, Any]],
    market_ctx: str,
    markets: List[Dict[str, Any]],
    fx: float,
) -> str:
    """Intent-aware offline quick analyst — answers the SPECIFIC question asked (never copy-paste)."""
    low = str(user_message or "").lower()

    if intent == "greeting":
        return (
            "Hey! Good to see you. What's on your mind — today's crypto market, "
            "a specific coin like BTC/ETH/SOL, a trading concept (RSI, MACD, stop-loss), or a signal breakdown?"
        )
    if intent == "thanks":
        return "You're welcome! Ask anytime if another doubt comes up."

    if intent == "concept":
        for keys, title, body in _CONCEPT_KB:
            if any(k in low for k in keys):
                return f"### {title}\n\n{body}"

    if intent == "risk":
        return (
            "### Risk & Scenario Framework\n\n"
            "- **1% Rule:** Keep potential loss per trade at **1% of capital** (or 0.5% during high volatility).\n"
            "- **Position Sizing Formula:** `Position Size = Max Loss ÷ Stop-Loss Distance %`. "
            "Example: On ₹10,000 capital risking ₹100 (1%) with a 5% stop, size = `₹100 ÷ 0.05 = ₹2,000`.\n"
            "- **If market drops 5%:** Check whether your invalidation/stop level broke. Never double down emotionally or remove a stop-loss hoping for a bounce.\n"
            "- **Before buying:** Ask if Risk:Reward is at least 1:1.5 and whether volume confirms direction. If signals conflict, waiting beats forcing a trade."
        )

    if intent == "coin":
        coins = _detect_coins(low)
        rows = []
        for sym in coins:
            m = next((x for x in markets if str(x.get("symbol") or "").upper() == sym), None)
            if m:
                px_u = float(m.get("current_price") or 0.0)
                chg = float(m.get("price_change_percentage_24h") or 0.0)
                rows.append(f"- **{sym}:** ${px_u:,.4g} (≈ ₹{px_u*fx:,.2f}) | 24h: **{chg:+.2f}%**")
        if rows:
            return (
                "### Live Coin Snapshot\n\n"
                + "\n".join(rows)
                + "\n\nSwitch to **Gemini 2.5 Pro** above for a deeper multi-angle thesis, bull vs bear case, and scenario breakdown."
            )

    if intent == "market" and market_ctx:
        return (
            "### Live Market Snapshot\n\n"
            + market_ctx.replace("LIVE VERIFIED MARKET SNAPSHOT:\n", "")
            + "\n\nSwitch to **Gemini 2.5 Pro** above for nuanced macro analysis, bull vs bear reasoning, and tailored next steps."
        )

    if signal_doc:
        sym = str(signal_doc.get("symbol") or "BTCUSDT").upper()
        r0 = (signal_doc.get("results") or [{}])[0]
        s = r0.get("signal") or {}
        if any(k in low for k in ("buy", "bull", "upside")):
            pts = "\n".join(f"- {x}" for x in (s.get("reasons_to_buy") or ["No strong bullish triggers recorded."]))
            return f"### Bull Case for {sym}\n\n{pts}"
        if any(k in low for k in ("sell", "bear", "downside", "risk")):
            pts = "\n".join(f"- {x}" for x in (s.get("reasons_to_sell") or ["No major bearish triggers recorded."]))
            return f"### Bear / Risk Case for {sym}\n\n{pts}"
        if any(k in low for k in ("hold", "wait")):
            pts = "\n".join(f"- {x}" for x in (s.get("reasons_to_hold") or ["Mixed conditions favor patience."]))
            return f"### Why Hold / Wait on {sym}\n\n{pts}"
        return (
            f"### {sym} ({s.get('action', 'HOLD')}) Summary\n\n"
            f"{s.get('reasoning') or s.get('detailed_explanation') or 'Signal context ready.'}\n\n"
            f"- Entry: {_fmt_price_sym(s.get('entry_price'), sym)} | Stop-Loss: {_fmt_price_sym(s.get('stop_loss'), sym)} | Take-Profit: {_fmt_price_sym(s.get('take_profit'), sym)}"
        )

    return (
        f"You asked: *\"{user_message.strip()[:120]}\"*\n\n"
        "You're currently on **Offline Quick Analyst**, which only handles preset lookups (market pulse, specific coins, RSI/MACD/stop-loss concepts, and risk math). "
        "Switch the Model selector above to **Gemini 2.5 Pro** or **Gemini 2.5 Flash** for a full, natural, human-like answer to any custom question!"
    )


async def chat_reply_detailed(
    model_key: str,
    signal_doc: Optional[Dict[str, Any]],
    history: List[Dict[str, Any]],
    user_message: str,
    db=None,
) -> Dict[str, Any]:
    if model_key not in CHAT_MODEL_MAP:
        model_key = "gemini"
    provider, model_id, display_name, _desc = CHAT_MODEL_MAP[model_key]
    intent = _classify_intent(user_message, has_signal=signal_doc is not None)

    include_market = intent in ("market", "coin", "calibration")
    include_cal = intent == "calibration"

    ctx_parts: List[str] = []
    if signal_doc and intent not in ("greeting", "thanks"):
        ctx_parts.append(build_context(signal_doc, model_key))

    market_ctx = ""
    markets: List[Dict[str, Any]] = []
    fx = 88.0
    if include_market:
        market_ctx, markets, _g, _fg, fx = await _fetch_live_market_bundle(db=db, include_calibration=include_cal)
        ctx_parts.append(market_ctx)

    full_context = "\n\n".join(ctx_parts)

    raw = ""
    used_model = model_key
    used_display = display_name
    used_mode = "LIVE_LLM"

    try:
        if provider == "quant_ml":
            raw = _smart_desk_reply(intent, user_message, signal_doc, market_ctx, markets, fx)
            used_mode = "DESK_ANALYST"
        elif provider == "gemini" and ai_sig._provider_configured("gemini"):
            raw = await _call_gemini_chat_rest(model_id, full_context, history, user_message)
        elif provider in ("anthropic", "openai", "deepseek") and ai_sig._provider_configured(provider):
            raw = await _call_other_llm_chat(provider, model_id, full_context, history, user_message)
        elif ai_sig._provider_configured("gemini"):
            raw = await _call_gemini_chat_rest("models/gemini-2.5-flash", full_context, history, user_message)
            used_model = "gemini_flash"
            used_display = f"Gemini 2.5 Flash (for {display_name})"
        else:
            raw = _smart_desk_reply(intent, user_message, signal_doc, market_ctx, markets, fx)
            used_mode = "DESK_ANALYST"
    except Exception:
        if used_model != "gemini_flash" and ai_sig._provider_configured("gemini"):
            try:
                raw = await _call_gemini_chat_rest("models/gemini-2.5-flash", full_context, history, user_message)
                used_model = "gemini_flash"
                used_display = f"Gemini 2.5 Flash (fallback from {display_name})"
            except Exception:
                raw = _smart_desk_reply(intent, user_message, signal_doc, market_ctx, markets, fx)
                used_mode = "DESK_ANALYST"
        else:
            raw = _smart_desk_reply(intent, user_message, signal_doc, market_ctx, markets, fx)
            used_mode = "DESK_ANALYST"

    clean_text, follow_ups = _extract_followups(_clean_latex(raw))
    sym = str((signal_doc or {}).get("symbol") or "BTCUSDT")
    if not follow_ups:
        follow_ups = _intent_followups(intent, sym)

    return {
        "reply": clean_text,
        "model_used": used_model,
        "model_display": used_display,
        "model_mode": used_mode,
        "suggested_questions": follow_ups,
        "live_market_included": include_market,
        "intent": intent,
    }


async def chat_reply(
    model_key: str,
    signal_doc: Dict[str, Any],
    history: List[Dict[str, Any]],
    user_message: str,
) -> str:
    res = await chat_reply_detailed(model_key, signal_doc, history, user_message)
    return res["reply"]
