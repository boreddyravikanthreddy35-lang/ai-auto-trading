"""
FastAPI server for the AI Crypto Trading platform.
Wires all sub-routers under the /api prefix.
"""
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter, FastAPI
from starlette.middleware.cors import CORSMiddleware

try:
    from motor.motor_asyncio import AsyncIOMotorClient
except Exception:  # pragma: no cover - optional dependency for Firebase-only setups
    AsyncIOMotorClient = None

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

# ── Database ─────────────────────────────────────────────────────────────
if os.environ.get("USE_SUPABASE", "false").lower() == "true":
    # ── Supabase (PostgreSQL) — primary database ──────────────────────────
    from services.supabase_db import create_db as _create_supabase_db
    db = _create_supabase_db()
    client = None
    import logging as _log
    _log.getLogger(__name__).info("Database: Supabase (PostgreSQL)")

elif os.environ.get("USE_FIREBASE", "false").lower() == "true":
    # ── Firebase / Firestore ──────────────────────────────────────────────
    from services.firebase_db import create_db as _create_firebase_db
    db = _create_firebase_db()
    client = None

else:
    # ── MongoDB (legacy fallback) ─────────────────────────────────────────
    mongo_url = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
    if AsyncIOMotorClient is None:
        raise RuntimeError(
            "No database configured. Set USE_SUPABASE=true in backend/.env "
            "or install motor for MongoDB."
        )
    client = AsyncIOMotorClient(mongo_url)
    db = client[os.environ.get("DB_NAME", "signalforge")]

# ── App ────────────────────────────────────────────────────────────────────
app = FastAPI(title="SignalForge — AI Crypto Trading Platform", version="1.1.0")

@app.get("/")
async def app_root():
    return {
        "name": "SignalForge — AI Crypto Trading Platform API",
        "status": "online",
        "version": "1.1.0",
        "docs_url": "/docs",
        "api_health": "/api/health"
    }


api_router = APIRouter(prefix="/api")


@api_router.get("/")
async def root():
    return {"name": "SignalForge API", "status": "ok", "version": "1.1.0"}


@api_router.get("/health")
async def health():
    return {"status": "ok"}


@api_router.get("/platform/status")
async def public_platform_status():
    """Non-secret platform flags & owner announcement banner for all clients."""
    defaults = {
        "maintenance_mode": False,
        "registrations_enabled": True,
        "ai_signals_enabled": True,
        "paper_trading_enabled": True,
        "live_trading_enabled": True,
        "spot_trading_enabled": True,
        "default_ai_model": "gemini_flash",
        "global_max_open_positions": 15,
        "banner_enabled": False,
        "banner_message": "",
        "banner_severity": "info",
        "updated_at": None,
    }
    try:
        doc = await db.platform_config.find_one({"id": "global"}, {"_id": 0}) or {}
    except Exception:
        doc = {}
    return {k: doc.get(k, v) for k, v in defaults.items()}


# Import routers after `db` is defined (they reference `server.db` lazily)
from api.market import router as market_router  # noqa: E402
from api.ai import router as ai_router  # noqa: E402
from api.backtest import router as backtest_router  # noqa: E402
from api.paper import router as paper_router  # noqa: E402
from api.watch import router as watch_router  # noqa: E402
from api.auth_routes import router as auth_router  # noqa: E402
from api.settings import router as settings_router  # noqa: E402
from api.chat import router as chat_router  # noqa: E402
from api.notifications import router as notif_router  # noqa: E402
from api.presets import router as presets_router  # noqa: E402
from api.bots import router as bots_router  # noqa: E402
from api.payments import router as payments_router, webhook_router as stripe_webhook_router  # noqa: E402
from api.auto_trader import router as auto_trader_router  # noqa: E402
from api.continuous_trader import router as continuous_trader_router  # noqa: E402
from api.wallet import router as wallet_router  # noqa: E402
from api.orders_api import router as orders_router  # noqa: E402
from api.ai_decisions_api import router as ai_decisions_router  # noqa: E402
from api.reconciliation_api import router as reconciliation_router  # noqa: E402
from api.custody_api import router as custody_router  # noqa: E402
from api.withdrawal_api import router as withdrawal_router  # noqa: E402
from api.razorpay_api import router as payment_gateway_router  # noqa: E402
from api.support_api import router as support_router  # noqa: E402
from api.admin_api import router as admin_router  # noqa: E402
from api.enterprise_api import router as enterprise_router  # noqa: E402
from api.trading_account_api import router as trading_account_router  # noqa: E402
from api.spot import router as spot_router  # noqa: E402
from api.trading_dashboard import router as trading_dashboard_router  # noqa: E402

api_router.include_router(market_router)
api_router.include_router(ai_router)
api_router.include_router(backtest_router)
api_router.include_router(paper_router)
api_router.include_router(watch_router)
api_router.include_router(auth_router)
api_router.include_router(settings_router)
api_router.include_router(chat_router)
api_router.include_router(notif_router)
api_router.include_router(presets_router)
api_router.include_router(bots_router)
api_router.include_router(payments_router)
api_router.include_router(auto_trader_router)
api_router.include_router(continuous_trader_router)
api_router.include_router(wallet_router)
api_router.include_router(orders_router)
api_router.include_router(ai_decisions_router)
api_router.include_router(reconciliation_router)
api_router.include_router(custody_router)
api_router.include_router(withdrawal_router)
api_router.include_router(payment_gateway_router)
api_router.include_router(support_router)
api_router.include_router(admin_router)
api_router.include_router(enterprise_router)
api_router.include_router(trading_account_router)
api_router.include_router(spot_router)
api_router.include_router(trading_dashboard_router)
api_router.include_router(stripe_webhook_router)  # /webhook/stripe → /api/webhook/stripe

app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


# ── Background scheduler (auto-trading bots + alert checks) ────────────────
from services import scheduler as sched  # noqa: E402

WORKER_MODE = os.environ.get("WORKER_MODE", "combined").strip().lower() or "combined"


@api_router.get("/health/worker")
async def worker_health():
    from services.ai_trading_engine import get_worker_status
    return await get_worker_status(db)


@app.on_event("startup")
async def start_scheduler():
    if os.environ.get("SIGNALFORGE_CLOUD_HOSTED", "false").lower() == "true":
        jwt_s = os.environ.get("JWT_SECRET", "")
        if not jwt_s or jwt_s == "crypto-ai-signal-forge-super-secret-key-change-me":
            logger.critical(
                "SECURITY WARNING: SIGNALFORGE_CLOUD_HOSTED=true is running with the default/empty JWT_SECRET. Set a strong unique JWT_SECRET and ENCRYPTION_KEY in environment variables."
            )
    try:
        from services import plans as _plans
        cfg = await db.platform_config.find_one({"id": "global"}, {"_id": 0}) or {}
        if isinstance(cfg.get("plan_overrides"), dict):
            _plans.set_runtime_overrides(cfg["plan_overrides"])
    except Exception as e:
        logger.warning("Failed to hydrate plan_overrides on startup: %s", e)
    if WORKER_MODE == "api":
        logger.info("WORKER_MODE=api -> Skipping in-process scheduler (handled by standalone worker.py)")
        return
    try:
        await sched.start(db, worker_mode=WORKER_MODE)
        logger.info("Background scheduler started (WORKER_MODE=%s)", WORKER_MODE)
    except Exception as e:
        logger.exception("Scheduler start failed: %s", e)


@app.on_event("shutdown")
async def shutdown_db_client():
    try:
        sched.shutdown()
    except Exception:
        pass
    if client is not None:
        client.close()
