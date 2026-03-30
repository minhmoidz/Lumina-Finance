"""
╔══════════════════════════════════════════════════════════════╗
║  LUMINA FINANCE BACKEND — FastAPI Application Entry Point   ║
╚══════════════════════════════════════════════════════════════╝
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger

from app.core.config import get_settings
from app.core.database import engine, Base
from app.core.exceptions import AppException
from app.api.v1.router import router as api_v1_router

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup/shutdown lifecycle."""
    logger.info(f"🚀 Starting {settings.app_name} v{settings.app_version}")

    # Create tables if they don't exist (idempotent — safe for production)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("📦 Database tables verified")

    yield

    # Shutdown
    await engine.dispose()
    logger.info("🛑 Application shutdown complete")


# ─── App Instance ─────────────────────────────────────────
app = FastAPI(
    title="Lumina Finance API",
    description=(
        "Backend API for Lumina Finance — "
        "Household tax management for Vietnamese small businesses. "
        "Supports transaction management, dynamic tax calculation, "
        "automated ledger generation (S1/S6/S7), and bank CSV import."
    ),
    version=settings.app_version,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ─── CORS Middleware ──────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins + ["*"],  # Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── Global Exception Handler ────────────────────────────
@app.exception_handler(AppException)
async def app_exception_handler(request: Request, exc: AppException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "message": exc.detail.get("message", "Unknown error") if isinstance(exc.detail, dict) else str(exc.detail),
            "error_code": exc.detail.get("error_code", "UNKNOWN") if isinstance(exc.detail, dict) else "UNKNOWN",
        },
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception(f"Unhandled error: {exc}")
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "message": "Internal server error",
            "error_code": "INTERNAL_ERROR",
        },
    )


# ─── Include API Routers ─────────────────────────────────
app.include_router(api_v1_router)


# ─── Health Check ─────────────────────────────────────────
@app.get("/health", tags=["System"])
async def health_check():
    return {
        "status": "healthy",
        "service": settings.app_name,
        "version": settings.app_version,
    }


@app.get("/", tags=["System"])
async def root():
    return {
        "message": "Lumina Finance API",
        "version": settings.app_version,
        "docs": "/docs",
    }
