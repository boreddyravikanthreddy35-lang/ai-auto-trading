"""Tests for upgraded human-like AI Analyst chat models, follow-ups, and INR context."""
from fastapi.testclient import TestClient

from server import app
from services import chat_analyst as ca


def test_chat_models_and_auth_guards():
    client = TestClient(app)
    m = client.get("/api/chat/models")
    assert m.status_code == 200, m.text
    keys = {row["key"] for row in m.json()["models"]}
    for k in ("gemini", "gemini_flash", "gemini_next", "gemma_quant", "claude", "openai", "deepseek", "quant_analyst"):
        assert k in keys
    import re
    assert "aiza" not in m.text.lower()
    assert not re.search(r"\bsk-[a-z0-9_-]{16,}", m.text, re.IGNORECASE)

    assert client.get("/api/chat/market").status_code == 401
    assert client.post("/api/chat/market/message", json={"model": "gemini", "message": "Hi"}).status_code == 401


def test_followup_parser_and_inr_context():
    raw = (
        "**Market Pulse**\nBTC is stable.\n\n"
        "FOLLOW_UPS:\n"
        "- What if BTC breaks down?\n"
        "- Compare ETH vs SOL risk\n"
        "- Explain RSI simply\n"
    )
    body, fups = ca._extract_followups(raw)
    assert "FOLLOW_UPS" not in body
    assert body.startswith("**Market Pulse**")
    assert len(fups) == 3

    ctx = ca.build_context({
        "symbol": "SOLINR",
        "timeframe": "1h",
        "indicators": {"price": 6038.0, "sma20": 5967.0},
        "results": [{
            "model_key": "gemini",
            "model_display": "Gemini 2.5 Pro",
            "model_mode": "LIVE_LLM",
            "signal": {
                "action": "HOLD",
                "confidence": 0.62,
                "risk_level": "medium",
                "entry_price": 6038.0,
                "stop_loss": 5940.0,
                "take_profit": 6250.0,
                "reasons_to_buy": ["Above SMA20"],
                "reasons_to_hold": ["Thin volume"],
                "reasons_to_sell": ["Near upper BB"],
            },
        }],
    }, "gemini")
    assert "₹6,038.00" in ctx
    assert "INR" in ctx
    assert "Reasons to BUY" in ctx
    assert "Reasons to HOLD" in ctx
    assert "Reasons to SELL" in ctx


def test_intent_routing_and_distinct_offline_replies():
    assert ca._classify_intent("HI") == "greeting"
    assert ca._classify_intent("hello there") == "greeting"
    assert ca._classify_intent("what is RSI?") == "concept"
    assert ca._classify_intent("what's today's crypto market and how is it growing?") == "market"
    assert ca._classify_intent("how much should I risk if market drops 5%?") == "risk"
    assert ca._classify_intent("how is SOL doing?") == "coin"
    assert ca._classify_intent("what is your hit rate accuracy?") == "calibration"

    r_hi = ca._smart_desk_reply("greeting", "HI", None, "", [], 88.0)
    r_rsi = ca._smart_desk_reply("concept", "what is RSI?", None, "", [], 88.0)
    r_risk = ca._smart_desk_reply("risk", "what if market drops 5%?", None, "", [], 88.0)
    r_mkt = ca._smart_desk_reply("market", "today market?", None, "LIVE VERIFIED MARKET SNAPSHOT:\n- BTC $50,000", [], 88.0)
    assert len({r_hi, r_rsi, r_risk, r_mkt}) == 4
    assert "Extreme Fear" not in r_hi
    assert "RSI" in r_rsi and "70" in r_rsi
    assert "1% Rule" in r_risk
    assert "$50,000" in r_mkt
    assert ca._clean_latex("hit rate ($n=137$) and BTC $49,570") == "hit rate (n=137) and BTC $49,570"
