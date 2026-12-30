"""
Subscription plans catalog + entitlements.
All amounts defined SERVER-SIDE only. Client sends only a plan_id.
"""
import copy
from typing import Any, Dict, List, Optional


_RUNTIME_OVERRIDES: Dict[str, Dict[str, Any]] = {}


PLANS: Dict[str, Dict[str, Any]] = {
    "free": {
        "id": "free",
        "name": "Free",
        "description": "Get started with core signals",
        "price_monthly": 0.0,
        "currency": "usd",
        "features": [
            "5 AI signals / day",
            "Claude OR Gemini per signal",
            "$10,000 paper trading account",
            "Trading Activity & alerts",
            "Basic backtesting",
        ],
        "limits": {
            "signals_per_day": 5,
            "max_bots": 0,
            "testnet": False,
        },
    },
    "pro": {
        "id": "pro",
        "name": "Pro",
        "description": "For active traders who want AI at scale",
        "price_monthly": 19.0,
        "currency": "usd",
        "features": [
            "100 AI signals / day",
            "Both Claude & Gemini side-by-side",
            "3 AI trading bots",
            "Chat with AI Analyst (unlimited)",
            "Backtesting + saved strategy presets",
        ],
        "limits": {
            "signals_per_day": 100,
            "max_bots": 3,
            "testnet": False,
        },
    },
    "elite": {
        "id": "elite",
        "name": "Elite",
        "description": "For power users — unlimited AI + testnet execution",
        "price_monthly": 49.0,
        "currency": "usd",
        "features": [
            "Unlimited AI signals",
            "Unlimited AI trading bots",
            "Binance testnet execution",
            "Priority chat with AI Analyst",
            "All future features included",
        ],
        "limits": {
            "signals_per_day": -1,  # -1 = unlimited
            "max_bots": -1,
            "testnet": True,
        },
    },
}

# Only paid plans are checkout-able
PAID_PLAN_IDS = [pid for pid, p in PLANS.items() if p["price_monthly"] > 0]


def set_runtime_overrides(overrides: Optional[Dict[str, Any]]) -> None:
    """Apply owner-configured plan pricing/limits dynamically without mutating base constants."""
    global _RUNTIME_OVERRIDES
    cleaned: Dict[str, Dict[str, Any]] = {}
    if isinstance(overrides, dict):
        for pid, patch in overrides.items():
            if pid not in PLANS or not isinstance(patch, dict):
                continue
            entry: Dict[str, Any] = {}
            if "name" in patch and str(patch["name"]).strip():
                entry["name"] = str(patch["name"]).strip()[:40]
            if "description" in patch and str(patch["description"]).strip():
                entry["description"] = str(patch["description"]).strip()[:140]
            if "price_monthly" in patch and patch["price_monthly"] is not None:
                try:
                    pm = max(0.0, round(float(patch["price_monthly"]), 2))
                    if pid == "free":
                        pm = 0.0
                    entry["price_monthly"] = pm
                except (TypeError, ValueError):
                    pass
            if isinstance(patch.get("limits"), dict):
                lim: Dict[str, Any] = {}
                if "signals_per_day" in patch["limits"] and patch["limits"]["signals_per_day"] is not None:
                    lim["signals_per_day"] = int(patch["limits"]["signals_per_day"])
                if "max_bots" in patch["limits"] and patch["limits"]["max_bots"] is not None:
                    lim["max_bots"] = int(patch["limits"]["max_bots"])
                if "testnet" in patch["limits"] and patch["limits"]["testnet"] is not None:
                    lim["testnet"] = bool(patch["limits"]["testnet"])
                if lim:
                    entry["limits"] = lim
            if entry:
                cleaned[pid] = entry
    _RUNTIME_OVERRIDES = cleaned


def get_runtime_overrides() -> Dict[str, Dict[str, Any]]:
    return copy.deepcopy(_RUNTIME_OVERRIDES)


def apply_plan_overrides(base: Dict[str, Any], overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    ov_map = _RUNTIME_OVERRIDES if overrides is None else (overrides or {})
    ov = ov_map.get(out.get("id", "")) if isinstance(ov_map, dict) else None
    if not isinstance(ov, dict):
        return out
    for k in ("name", "description", "price_monthly"):
        if k in ov and ov[k] is not None:
            out[k] = ov[k]
    if isinstance(ov.get("limits"), dict):
        out["limits"] = {**out.get("limits", {}), **ov["limits"]}
    return out


def get_plan(plan_id: str) -> Optional[Dict[str, Any]]:
    base = PLANS.get(plan_id)
    if not base:
        return None
    return apply_plan_overrides(base)


def default_plan_id() -> str:
    return "free"


def public_plan(plan: Dict[str, Any]) -> Dict[str, Any]:
    resolved = apply_plan_overrides(plan)
    return {
        "id": resolved["id"],
        "name": resolved["name"],
        "description": resolved["description"],
        "price_monthly": resolved["price_monthly"],
        "currency": resolved["currency"],
        "features": resolved["features"],
        "limits": resolved["limits"],
    }


def public_all() -> List[Dict[str, Any]]:
    order = ["free", "pro", "elite"]
    return [public_plan(PLANS[k]) for k in order if k in PLANS]
