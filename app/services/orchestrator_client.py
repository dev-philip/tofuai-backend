import os, json, httpx

ORCH_URL = os.getenv("ORCH_URL", "http://localhost:8000/api/v1/orchestrator/ingest")

async def call_orchestrator(case_event_json: dict) -> dict:
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(ORCH_URL, json=case_event_json)
        r.raise_for_status()
        return r.json()

        # return {"status": "success", "detail": "Orchestrator called successfully (mocked response)"}
