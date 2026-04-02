"""
API v1 Router — Aggregates all endpoint routers
"""
from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.profile import router as profile_router
from app.api.v1.transactions import router as transactions_router
from app.api.v1.import_bank import router as import_router
from app.api.v1.tax import router as tax_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.ledger import router as ledger_router
from app.api.v1.ai import router as ai_router
from app.api.v1.webhooks import router as webhooks_router
from app.api.v1.scan import router as scan_router

router = APIRouter(prefix="/api/v1")

router.include_router(auth_router)
router.include_router(profile_router)       # Business profile + onboarding
router.include_router(transactions_router)
router.include_router(import_router)
router.include_router(tax_router)
router.include_router(dashboard_router)
router.include_router(ledger_router)
router.include_router(ai_router)
router.include_router(webhooks_router)
router.include_router(scan_router)
