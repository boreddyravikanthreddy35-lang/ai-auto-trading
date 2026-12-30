"""Standalone 24/7 SignalForge AI Auto Trading Worker.

Runs independently of the FastAPI HTTP server and user browser sessions.
Deploy as a cloud Background Worker alongside `uvicorn server:app` (with WORKER_MODE=api on the web service).

Usage:
    python worker.py
"""
import asyncio
import logging
import os
import signal
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - [WORKER] - %(levelname)s - %(message)s",
)
logger = logging.getLogger("signalforge.worker")


def _init_db():
    if os.environ.get("USE_SUPABASE", "false").lower() == "true":
        from services.supabase_db import create_db as _create_supabase_db
        logger.info("Worker database: Supabase (PostgreSQL)")
        return _create_supabase_db(), None

    if os.environ.get("USE_FIREBASE", "false").lower() == "true":
        from services.firebase_db import create_db as _create_firebase_db
        logger.info("Worker database: Firebase Firestore")
        return _create_firebase_db(), None

    from motor.motor_asyncio import AsyncIOMotorClient
    mongo_url = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
    client = AsyncIOMotorClient(mongo_url)
    db = client[os.environ.get("DB_NAME", "signalforge")]
    logger.info("Worker database: MongoDB")
    return db, client


async def main() -> None:
    os.environ.setdefault("WORKER_MODE", "worker")
    db, mongo_client = _init_db()

    from services import scheduler as sched
    stop_event = asyncio.Event()

    def _request_stop(*_args):
        logger.info("Shutdown signal received; stopping 24/7 AI trading worker...")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _request_stop)
        except Exception:
            pass

    await sched.start(db, worker_mode="worker")
    logger.info("24/7 SignalForge AI Auto Trading Worker is running independently of user browsers.")

    try:
        while not stop_event.is_set():
            await asyncio.sleep(5)
    finally:
        try:
            sched.shutdown()
        except Exception:
            pass
        if mongo_client is not None:
            mongo_client.close()
        logger.info("24/7 Worker exited cleanly.")


if __name__ == "__main__":
    asyncio.run(main())
