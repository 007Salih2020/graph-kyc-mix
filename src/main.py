"""
KYC Autopilot — FastAPI application entry point.
"""
import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes_applications import router as applications_router
from src.api.routes_audit import router as audit_router
from src.api.routes_documents import router as documents_router
from src.api.routes_reviews import router as reviews_router
from src.config import get_settings
from src.storage.db import init_db

logger = structlog.get_logger(__name__)

settings = get_settings()

app = FastAPI(
    title="KYC Autopilot",
    description=(
        "AI-assisted KYC/AML onboarding platform. "
        "Decision support system — not an autonomous approval engine. "
        "All high-risk and low-confidence cases require human review."
    ),
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if not settings.is_production else ["https://your-domain.com"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(applications_router)
app.include_router(documents_router)
app.include_router(reviews_router)
app.include_router(audit_router)


@app.on_event("startup")
async def startup():
    logger.info("kyc_autopilot_starting", env=settings.app_env, offline_mode=settings.offline_demo_mode)
    await init_db()
    logger.info("database_initialised")


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "ok", "service": "kyc-autopilot", "version": "0.1.0"}


@app.get("/", tags=["Health"])
async def root():
    return {
        "service": "kyc-autopilot",
        "docs": "/docs",
        "health": "/health",
        "note": "This is a decision support system. Human review is required for high-risk cases.",
    }
