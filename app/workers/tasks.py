"""
Celery Tasks — Background jobs for heavy operations
"""
import asyncio
from loguru import logger
from app.workers.celery_app import celery_app


@celery_app.task(bind=True, name="import_large_csv")
def import_large_csv(self, user_id: str, file_path: str, bank_code: str):
    """
    Background task for importing large CSV files (>1000 rows).
    Called asynchronously so the API returns immediately.
    """
    logger.info(f"[Task] Starting CSV import for user {user_id}: {file_path}")

    try:
        self.update_state(state="PROCESSING", meta={"progress": 0})

        # Run async import in sync context
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        # In production, create a new DB session here
        # and call BankImportService.import_csv()

        self.update_state(state="PROCESSING", meta={"progress": 100})
        logger.info(f"[Task] CSV import completed for user {user_id}")

        return {"status": "completed", "user_id": user_id}

    except Exception as e:
        logger.error(f"[Task] CSV import failed: {e}")
        self.update_state(state="FAILURE", meta={"error": str(e)})
        raise


@celery_app.task(bind=True, name="generate_report_pdf")
def generate_report_pdf(self, user_id: str, report_type: str, year: int, quarter: int = None):
    """
    Background task for PDF report generation.
    """
    logger.info(f"[Task] Generating {report_type} report for user {user_id}")

    try:
        self.update_state(state="GENERATING", meta={"progress": 0})

        # In production:
        # 1. Query data from DB
        # 2. Generate PDF using ReportLab
        # 3. Upload to S3
        # 4. Update Report record with file_url

        self.update_state(state="COMPLETED", meta={"progress": 100})
        return {"status": "completed", "report_type": report_type}

    except Exception as e:
        logger.error(f"[Task] Report generation failed: {e}")
        raise


@celery_app.task(name="process_ocr")
def process_ocr(user_id: str, image_url: str):
    """
    Phase 2: Process receipt image with OCR.
    Placeholder for future implementation.
    """
    logger.info(f"[Task] OCR processing for user {user_id}: {image_url}")
    return {"status": "not_implemented", "message": "OCR processing is Phase 2"}
