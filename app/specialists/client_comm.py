from typing import List, Literal
from pydantic import BaseModel
from datetime import datetime
from app.orchestrator.types import CaseEvent, ProposedAction
from app.config import settings
import httpx, json

# Optional knobs you can pass via CaseEvent.meta
# meta: {"tone":"warm|neutral|direct", "reading_level":"6|8|10", "channel":"sms|email|portal"}
DEFAULT_TONE = "warm"
DEFAULT_LEVEL = "8"
DEFAULT_CHANNEL = "email"

SYSTEM = (
    "You draft client-facing messages for a plaintiff law firm. "
    "Be clear, empathetic, and practical. Avoid legalese. Short sentences. "
    "Reading level should match the requested grade."
)

def _build_prompt(event: CaseEvent, tone: str, level: str, channel: str) -> list[dict]:
    content = (
        f"Channel: {channel}\n"
        f"Tone: {tone}\n"
        f"Reading level (grade): {level}\n"
        f"Context from client/record: {event.text}\n\n"
        "Write ONE message body ready to send. If channel is email, include a short subject line too."
    )
    return [{"role":"system","content":SYSTEM}, {"role":"user","content":content}]

async def _draft_with_openai(event: CaseEvent, tone: str, level: str, channel: str) -> dict:
    """Returns {'subject': str|None, 'body': str}"""
    # Fallback no-LLM message
    fallback = {
        "subject": None if channel != "email" else "Quick update received",
        "body": "Thanks for the update. We noted the new time. "
                "Please keep any receipts and paperwork. We’ll request records and follow up."
    }
    if not settings.OPENAI_API_KEY:
        return fallback

    headers = {"Authorization": f"Bearer {settings.OPENAI_API_KEY}", "Content-Type": "application/json"}
    body = {
        "model": "gpt-4o-mini",
        "temperature": 0.2,
        "messages": _build_prompt(event, tone, level, channel)
    }
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            r = await client.post("https://api.openai.com/v1/chat/completions", headers=headers, json=body)
            r.raise_for_status()
            msg = r.json()["choices"][0]["message"]["content"].strip()

        # Very light parsing: if first line starts with "Subject:" use it
        subject = None
        if channel == "email" and msg.lower().startswith("subject:"):
            first, _, rest = msg.partition("\n")
            subject = first.split(":", 1)[1].strip() or "Update received"
            body_text = rest.strip()
        else:
            body_text = msg

        return {"subject": subject, "body": body_text}
    except Exception:
        return fallback

async def plan_client_comm(event: CaseEvent) -> List[ProposedAction]:
    tone = str(event.meta.get("tone", DEFAULT_TONE)).lower()
    level = str(event.meta.get("reading_level", DEFAULT_LEVEL))
    channel = str(event.meta.get("channel", DEFAULT_CHANNEL)).lower()

    draft = await _draft_with_openai(event, tone, level, channel)

    bullets = [
        "Acknowledged the update clearly",
        "Asked client to keep receipts/paperwork",
        "Promised follow-up and records request"
    ]
    preview = (f"**Channel:** {channel}  \n**Tone:** {tone}  \n**Grade:** {level}\n\n"
               f"**Subject:** {draft['subject']}\n\n{draft['body']}" if channel=="email"
               else f"**Channel:** {channel}  \n**Tone:** {tone}  \n**Grade:** {level}\n\n{draft['body']}")

    payload = {
    "channel": "email",                # default channel now email
    # "to": event.meta.get("client_email"),  # if your ingestion populates it
    "to": "olamideawobusuyi2001@gmail.com",  # if your ingestion populates it
    "subject": draft["subject"] or "Quick update",
    "body": draft["body"],
    "bullets_explained": bullets
    }

    return [ProposedAction(
        specialist="client_comm_guru",
        task_type="client_comm",
        preview_markdown=preview,
        payload=payload,
        rationale={"tone": tone, "reading_level": level, "model": "gpt-4o-mini" if settings.OPENAI_API_KEY else "fallback"}
    )]
