"""Support, Help Center & Public Policy Metadata API (`/api/support/*`)."""
import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field

from api.auth_routes import CURRENT_POLICY_VERSION

router = APIRouter(prefix="/support", tags=["support"])


def _db():
    from server import db as _database
    return _database


class ContactInquiryRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    category: Literal["general", "billing", "exchange_api", "security", "bug_report", "legal"] = "general"
    subject: str = Field(..., min_length=3, max_length=160)
    message: str = Field(..., min_length=10, max_length=4000)


@router.get("/policies")
async def get_policy_metadata():
    return {
        "policy_version": CURRENT_POLICY_VERSION,
        "effective_date": CURRENT_POLICY_VERSION,
        "documents": [
            {"id": "terms", "path": "/terms", "title": "Terms of Service"},
            {"id": "privacy", "path": "/privacy", "title": "Privacy Policy"},
            {"id": "security", "path": "/security", "title": "Security Policy"},
            {"id": "risk", "path": "/risk-disclosure", "title": "Risk Disclosure"},
            {"id": "refund", "path": "/refund-policy", "title": "Refund & Billing Policy"},
        ],
        "no_liability_summary": (
            "SignalForge provides market analytics and automation software only. "
            "SignalForge is not responsible for trading profits, losses, slippage, "
            "exchange outages, API failures, or user financial decisions."
        ),
    }


@router.post("/contact")
async def submit_contact_inquiry(req: ContactInquiryRequest, request: Request):
    if not req.name.strip() or not req.subject.strip() or not req.message.strip():
        raise HTTPException(status_code=400, detail="All fields are required.")
    ticket_id = f"SF-{uuid.uuid4().hex[:8].upper()}"
    now_iso = datetime.now(tz=timezone.utc).isoformat()
    doc = {
        "id": str(uuid.uuid4()),
        "ticket_id": ticket_id,
        "name": req.name.strip(),
        "email": str(req.email).lower().strip(),
        "category": req.category,
        "subject": req.subject.strip(),
        "message": req.message.strip(),
        "status": "received",
        "ip": request.client.host if request and request.client else "unknown",
        "created_at": now_iso,
    }
    try:
        await _db().support_inquiries.insert_one(doc)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Unable to record inquiry: {e}")
    return {
        "status": "ok",
        "ticket_id": ticket_id,
        "created_at": now_iso,
        "message": f"Your inquiry ({ticket_id}) has been logged. Never share API secrets or passwords with support.",
    }
