"""AI Analyst Chat endpoints — signal follow-ups & live global market mentor."""
import uuid
from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from services import chat_analyst
from services.auth import current_user

router = APIRouter(prefix="/chat", tags=["chat"])

GLOBAL_MARKET_ID = "global-market"


def _db():
    from server import db as _database
    return _database


class ChatMessageRequest(BaseModel):
    signal_id: str = Field(GLOBAL_MARKET_ID, description="Signal ID or 'global-market'")
    model: str = Field(
        "gemini",
        description="gemini | gemini_flash | gemini_next | gemma_quant | claude | openai | deepseek | quant_analyst",
    )
    message: str = Field(..., min_length=1, max_length=2500)


@router.get("/models")
async def list_chat_models():
    """Return available AI Analyst models with live status booleans (no secrets)."""
    return {"status": "ok", "models": chat_analyst.get_chat_models_catalog()}


@router.get("/market")
async def get_market_conversation(user: Dict[str, Any] = Depends(current_user)):
    conv = await _db().chat_conversations.find_one(
        {"signal_id": GLOBAL_MARKET_ID, "user_id": user["id"]}, {"_id": 0}
    )
    return {
        "mode": "market",
        "conversation": conv or {"signal_id": GLOBAL_MARKET_ID, "user_id": user["id"], "messages": []},
    }


@router.post("/market/message")
async def send_market_message(req: ChatMessageRequest, user: Dict[str, Any] = Depends(current_user)):
    if req.model not in chat_analyst.CHAT_MODEL_MAP:
        raise HTTPException(
            status_code=400,
            detail=f"model must be one of: {', '.join(chat_analyst.CHAT_MODEL_MAP.keys())}",
        )
    db = _db()
    conv = await db.chat_conversations.find_one({"signal_id": GLOBAL_MARKET_ID, "user_id": user["id"]}, {"_id": 0})
    if not conv:
        conv = {
            "id": str(uuid.uuid4()),
            "signal_id": GLOBAL_MARKET_ID,
            "user_id": user["id"],
            "messages": [],
            "created_at": datetime.now(tz=timezone.utc).isoformat(),
        }
    history = conv.get("messages", [])
    try:
        res = await chat_analyst.chat_reply_detailed(
            model_key=req.model,
            signal_doc=None,
            history=history,
            user_message=req.message,
            db=db,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"AI Analyst failed: {e}")

    now = datetime.now(tz=timezone.utc).isoformat()
    new_messages = history + [
        {"role": "user", "content": req.message, "created_at": now},
        {
            "role": "assistant",
            "model": res["model_used"],
            "model_display": res["model_display"],
            "model_mode": res["model_mode"],
            "content": res["reply"],
            "suggested_questions": res["suggested_questions"],
            "live_market_included": res["live_market_included"],
            "created_at": now,
        },
    ]
    conv["messages"] = new_messages[-60:]
    conv["updated_at"] = now
    await db.chat_conversations.update_one(
        {"signal_id": GLOBAL_MARKET_ID, "user_id": user["id"]},
        {"$set": conv},
        upsert=True,
    )
    return {"messages": conv["messages"], **res}


@router.get("/{signal_id}")
async def get_conversation(signal_id: str, user: Dict[str, Any] = Depends(current_user)):
    if signal_id == GLOBAL_MARKET_ID or signal_id == "market":
        return await get_market_conversation(user)
    signal = await _db().signal_runs.find_one({"id": signal_id, "user_id": user["id"]}, {"_id": 0})
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")
    conv = await _db().chat_conversations.find_one({"signal_id": signal_id, "user_id": user["id"]}, {"_id": 0})
    return {"signal": signal, "conversation": conv or {"signal_id": signal_id, "user_id": user["id"], "messages": []}}


@router.delete("/{signal_id}")
async def clear_conversation(signal_id: str, user: Dict[str, Any] = Depends(current_user)):
    target = GLOBAL_MARKET_ID if signal_id == "market" else signal_id
    await _db().chat_conversations.delete_many({"signal_id": target, "user_id": user["id"]})
    return {"status": "ok", "cleared": target}


@router.post("/{signal_id}/message")
async def send_message(signal_id: str, req: ChatMessageRequest, user: Dict[str, Any] = Depends(current_user)):
    if signal_id == GLOBAL_MARKET_ID or signal_id == "market":
        return await send_market_message(req, user)
    if req.model not in chat_analyst.CHAT_MODEL_MAP:
        raise HTTPException(
            status_code=400,
            detail=f"model must be one of: {', '.join(chat_analyst.CHAT_MODEL_MAP.keys())}",
        )

    db = _db()
    signal = await db.signal_runs.find_one({"id": signal_id, "user_id": user["id"]}, {"_id": 0})
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")

    conv = await db.chat_conversations.find_one({"signal_id": signal_id, "user_id": user["id"]}, {"_id": 0})
    if not conv:
        conv = {
            "id": str(uuid.uuid4()),
            "signal_id": signal_id,
            "user_id": user["id"],
            "messages": [],
            "created_at": datetime.now(tz=timezone.utc).isoformat(),
        }

    history = conv.get("messages", [])
    try:
        res = await chat_analyst.chat_reply_detailed(
            model_key=req.model,
            signal_doc=signal,
            history=history,
            user_message=req.message,
            db=db,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"AI Analyst failed: {e}")

    now = datetime.now(tz=timezone.utc).isoformat()
    new_messages = history + [
        {"role": "user", "content": req.message, "created_at": now},
        {
            "role": "assistant",
            "model": res["model_used"],
            "model_display": res["model_display"],
            "model_mode": res["model_mode"],
            "content": res["reply"],
            "suggested_questions": res["suggested_questions"],
            "live_market_included": res["live_market_included"],
            "created_at": now,
        },
    ]
    conv["messages"] = new_messages[-60:]
    conv["updated_at"] = now

    await db.chat_conversations.update_one(
        {"signal_id": signal_id, "user_id": user["id"]},
        {"$set": conv},
        upsert=True,
    )
    return {"messages": conv["messages"], **res}
