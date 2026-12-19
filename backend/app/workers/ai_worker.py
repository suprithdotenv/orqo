"""AI document-processing worker (separate from the exam path and the code sandbox).
Run:  python -m app.workers.ai_worker"""
import logging
import time
from datetime import UTC, datetime

from sqlalchemy import select

from ..db import SessionLocal
from ..models import AIExtractionJob, QStatus, QType, Question, QuestionOption, UploadedDocument
from ..services import storage
from ..services.extraction import OCRUnavailable, extract_text, run_extraction, sanitize_for_db

log = logging.getLogger("orqo.ai")


def process(db, job: AIExtractionJob) -> None:
    doc = db.get(UploadedDocument, job.document_id)
    ext = "pdf" if doc.mime == "application/pdf" else "docx"
    try:
        ex = extract_text(storage.get(doc.storage_key), ext)
        job.ocr_used = ex.ocr_used
        qs, provider = run_extraction(ex.text, job.mode)
        qs = sanitize_for_db(qs, job.mode)
        job.provider = provider
        warnings = list(ex.warnings)
        if not qs:
            warnings.append("No questions were detected. Check the document format or create questions manually.")
        for eq in qs:
            q = Question(subject_id=job.subject_id, created_by=job.requested_by, qtype=QType(eq.qtype),
                         title=eq.title, description=eq.description or "", marks=eq.marks or 1.0,
                         difficulty=eq.difficulty if eq.difficulty in ("easy", "medium", "hard") else "medium",
                         topic=eq.topic or "general", status=QStatus.draft, source_job_id=job.id,
                         confidence=eq.confidence, extraction_notes=eq.notes)
            if eq.qtype in ("mcq", "multi_select"):
                for i, o in enumerate(eq.options):
                    q.options.append(QuestionOption(position=i, text=o.text, is_correct=bool(o.is_correct)))
            if eq.qtype == "short_answer":
                q.eval_spec = {"accepted": eq.accepted_answers, "case_sensitive": False}
            if eq.qtype == "coding":
                q.eval_spec = {"languages": ["c", "cpp", "python", "java"]}
            db.add(q)
        job.warnings = warnings
        job.status = "done"
    except OCRUnavailable as e:
        job.status, job.error = "failed", str(e)
    except Exception as e:
        log.exception("extraction failed")
        job.status, job.error = "failed", f"{type(e).__name__}: {str(e)[:400]}"
    job.finished_at = datetime.now(UTC)


def run_one(db) -> bool:
    stmt = select(AIExtractionJob).where(AIExtractionJob.status == "queued").order_by(AIExtractionJob.created_at).limit(1)
    if db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    job = db.scalars(stmt).first()
    if not job:
        return False
    job.status, job.locked_at = "running", datetime.now(UTC)
    db.commit()
    process(db, job)
    db.commit()
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    while True:
        db = SessionLocal()
        try:
            busy = run_one(db)
        except Exception:
            log.exception("loop error")
            db.rollback()
            busy = False
        finally:
            db.close()
        if not busy:
            time.sleep(1)


if __name__ == "__main__":
    main()
