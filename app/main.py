# app/main.py
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request, APIRouter
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.shared.errors import AppError
from app.db import tidb_engine as engine, Base
from app import models  # 👈 this pulls in everything under app/models
from app.routers import (
    health,
    tidb_router,
    auth_router,
    portal_ingest,
)

from app.orchestrator.api import api as orchestrator_api
from app.routers import evidence as evidence_router

# -------- Lifespan (startup/shutdown) --------
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: create tables (quick start; use Alembic in prod)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print(">>> TiDB startup complete (tables ensured)")

    try:
        yield  # ---- App runs ----
    finally:
        # Shutdown: dispose engine
        await engine.dispose()
        print(">>> TiDB engine disposed")


# -------- App --------
app = FastAPI(
    title="Tofu AI > The Agentic Contract & SLA Copilot",
    description=(
        "Tofu AI is an agentic copilot that ingests contracts, tags clauses, "
        "compares them to company policy & past negotiations (via TiDB Serverless + vector search), "
        "auto-scores risk, drafts redlines, alerts stakeholders, and tracks obligations—end-to-end"
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# CORS (tighten in prod)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # e.g., ["https://www.devphilip.com"]
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Error handlers
@app.exception_handler(AppError)
async def app_exception_handler(_: Request, err: AppError):
    return JSONResponse(status_code=err.status_code, content={"detail": err.message})


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    logger.error(f"Error occurred on path {request.url.path}: {str(exc)}")
    return JSONResponse(status_code=500, content={"detail": "An unexpected error occurred. Please try again later."})


# Root
@app.get("/")
def read_root():
    return {"message": "Welcome to Tofu AI🚀"}


# API router
api_router = APIRouter(prefix="/api/v1")
app.include_router(health.router, prefix="/system", tags=["System Health"])
api_router.include_router(auth_router.router, prefix="/auth", tags=["Auth"])
api_router.include_router(tidb_router.router, prefix="/tidb", tags=["Test TIDB Database"])

api_router.include_router(portal_ingest.router, prefix="/webhooks", tags=["Ingestion: Portal"])
api_router.include_router(orchestrator_api)
api_router.include_router(evidence_router.router) 

app.include_router(api_router)
