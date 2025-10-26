# app/specialists/legal_research.py
from __future__ import annotations

from typing import List, Dict, Any
from pydantic import BaseModel, Field
from app.orchestrator.types import CaseEvent, ProposedAction
from app.config import settings
import httpx
import json

SYSTEM = (
    "You are a legal research assistant for a plaintiff-side law firm. "
    "Produce a concise, practical memo structure. DO NOT fabricate exact citations. "
    "If you cannot provide a verified citation, mark it NEEDS_VERIFICATION. "
    "Prefer plain English parentheticals that explain the rule in context."
)

# We’ll ask the model for structured JSON so the UI can render it safely.
JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "intro": {"type": "string"},
        "authorities": {
            "type": "array",
            "minItems": 3,
            "maxItems": 5,
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},              # e.g., “Policy-limits tenders and bad faith”
                    "proposition": {"type": "string"},        # What rule/idea does it support?
                    "quote": {"type": "string"},              # Key quote (paraphrase if unsure)
                    "tentative_citation": {"type": "string"}, # e.g., “NEEDS_VERIFICATION” or a short pointer
                    "risk_note": {"type": "string"}           # Why it could cut against us / uncertainties
                },
                "required": ["title", "proposition", "quote", "tentative_citation", "risk_note"]
            }
        },
        "risk_notes": {"type": "array", "items": {"type": "string"}},
        "search_strings": {"type": "array", "items": {"type": "string"}}  # for real database follow-up
    },
    "required": ["intro", "authorities", "risk_notes", "search_strings"]
}

MODEL = "gpt-4o-mini"  # change if you prefer

async def _draft_memo(issue_text: str, venue: str | None, fact_pattern: str | None) -> Dict[str, Any]:
    """
    Ask OpenAI for a structured memo. No real citations to avoid hallucinations.
    """
    if not settings.OPENAI_API_KEY:
        # Fallback that returns a static but useful structure
        return {
            "intro": "This memo frames potential arguments around policy-limits tenders and response timing. "
                     "All authorities below need verification before filing.",
            "authorities": [
                {
                    "title": "Policy-limits tender timing and insurer duties",
                    "proposition": "Courts scrutinize delays in tender response where liability is clear and damages exceed limits.",
                    "quote": "Insurer’s failure to reasonably respond to a clear policy-limits demand can evidence bad faith.",
                    "tentative_citation": "NEEDS_VERIFICATION",
                    "risk_note": "Some jurisdictions give insurers more time if medical treatment is ongoing."
                }
            ] * 3,  # simple filler to hit min 3
            "risk_notes": [
                "Venue-specific bad faith standards vary widely.",
                "Ongoing treatment may justify delay in settlement."
            ],
            "search_strings": [
                "policy limits tender response time bad faith <STATE>",
                "insurer duty to settle when liability clear <STATE>",
                "third-party bad faith tender time to respond <STATE>"
            ],
        }

    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content":
            f"VENUE: {venue or 'unspecified'}\n"
            f"ISSUE: {issue_text}\n"
            f"FACTS: {fact_pattern or 'n/a'}\n\n"
            "Return a short memo per schema. Do NOT invent exact case citations; if unsure, write 'NEEDS_VERIFICATION'."
        }
    ]
    body = {
        "model": MODEL,
        "temperature": 0.2,
        "response_format": {"type": "json_schema", "json_schema": {"name": "legal_memo", "schema": JSON_SCHEMA}},
        "messages": messages
    }
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            r = await client.post("https://api.openai.com/v1/chat/completions",
                                  headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}",
                                           "Content-Type": "application/json"},
                                  json=body)
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
            js = json.loads(content)
            return js
    except Exception:
        # Safe fallback
        return {
            "intro": "Automated draft memo (LLM fallback). Validate before use.",
            "authorities": [
                {
                    "title": "Duty to settle where liability clear",
                    "proposition": "Insurer should accept policy-limits demand when liability is reasonably clear and damages exceed limits.",
                    "quote": "When liability is clear, delay/refusal to tender may show bad faith.",
                    "tentative_citation": "NEEDS_VERIFICATION",
                    "risk_note": "If fault/apportionment is disputed, timing standards loosen."
                }
            ] * 3,
            "risk_notes": ["Verify jurisdiction-specific standards before sending demand."],
            "search_strings": ["policy limits demand response time bad faith <STATE>"]
        }

async def plan_legal_research(event: CaseEvent) -> List[ProposedAction]:
    # Pull optional hints from meta
    venue = (event.meta or {}).get("venue")
    fact_pattern = (event.meta or {}).get("fact_pattern") or event.text

    memo = await _draft_memo(issue_text=event.text, venue=venue, fact_pattern=fact_pattern)

    # Build a nice preview for your review UI
    lines = [f"### Legal Research Memo (Draft)\n",
             f"**Venue:** {venue or 'unspecified'}\n",
             memo.get("intro", "").strip(), "\n",
             "#### Authorities (verify citations):"]
    for i, a in enumerate(memo.get("authorities", []), 1):
        lines.append(
            f"- **{i}. {a.get('title','(untitled)')}** — {a.get('proposition','')}\n"
            f"  - Quote: _{a.get('quote','')}_\n"
            f"  - Citation: `{a.get('tentative_citation','NEEDS_VERIFICATION')}`\n"
            f"  - Risk: {a.get('risk_note','')}"
        )
    if memo.get("risk_notes"):
        lines.append("\n#### Risks")
        for r in memo["risk_notes"]:
            lines.append(f"- {r}")
    if memo.get("search_strings"):
        lines.append("\n#### Follow-up Search Strings")
        for s in memo["search_strings"]:
            lines.append(f"- `{s}`")

    preview_md = "\n".join(lines)

    payload = {
        "venue": venue,
        "issue": event.text,
        "fact_pattern": fact_pattern,
        "memo": memo,
        "notes": "All citations marked NEEDS_VERIFICATION until confirmed via case-law API."
    }

    return [ProposedAction(
        specialist="legal_researcher",
        task_type="legal_research",
        preview_markdown=preview_md,
        payload=payload,
        rationale={"model": MODEL, "schema": "legal_memo_v1", "verified": False}
    )]
