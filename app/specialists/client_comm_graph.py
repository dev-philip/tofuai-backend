# app/specialists/client_comm_graph.py
from langgraph.graph import StateGraph, END
from pydantic import BaseModel

from app.models.case_event import CaseEvent
from app.orchestrator.types import ProposedAction

class CommState(BaseModel):
    case_id: str
    input_text: str
    channel: str
    tone: str = "warm"
    draft: str | None = None

def draft_node(state: CommState):
    # call your LLM here…
    state.draft = (
        "Thanks for the update. We noted your new time. "
        "Please keep receipts; we'll request records after your visit."
    )
    return state

_graph = StateGraph(CommState)
_graph.add_node("draft", draft_node)
_graph.set_entry_point("draft")
_graph.add_edge("draft", END)
client_comm_app = _graph.compile()

def plan_client_comm_langgraph(event: CaseEvent) -> list[ProposedAction]:
    out = client_comm_app.invoke({"case_id": event.case_id, "input_text": event.text, "channel":"sms"})
    body = out.draft or ""
    return [ProposedAction(
        specialist="client_comm_guru",
        task_type="client_comm",
        preview_markdown=f"**Draft**\n\n{body}",
        payload={"channel":"sms","subject":None,"body":body,"bullets_explained":[
            "Acknowledged update","Asked to keep receipts","We will request records"
        ]},
        rationale={"langgraph":"v1"}
    )]
