import hashlib
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from ..access import subject_for
from ..config import get_settings
from ..db import get_db
from ..deps import staff
from ..models import AIExtractionJob, Question, UploadedDocument, User
from ..services import storage
from ..services.audit import audit
from ..services.extraction import get_provider
from ..services.uploads import validate_document

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("/ai-status")
def ai_status(user: User = Depends(staff)):
    p = get_provider()
    return {"llm_configured": p is not None, "provider": p.name if p else None,
            "note": None if p else "No AI provider configured: PDF/DOCX are parsed with a rule-based extractor "
                                   "(lower accuracy). Generating new questions is unavailable."}


@router.post("", status_code=202)
async def upload(request: Request, subject_id: uuid.UUID = Form(...), mode: str = Form("reconstruct"),
                 file: UploadFile = File(...), user: User = Depends(staff), db: Session = Depends(get_db)):
    if mode not in ("reconstruct", "generate"):
        raise HTTPException(422, "mode must be 'reconstruct' or 'generate'")
    subject_for(db, user, subject_id)
    s = get_settings()
    limit = s.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    ext, mime = validate_document(data, file.filename or "", limit)
    key = storage.new_key(user.id, ext)
    storage.put(key, data)
    doc = UploadedDocument(uploader_id=user.id, filename=(file.filename or "upload")[:300].replace("/", "_"),
                           mime=mime, size=len(data), sha256=hashlib.sha256(data).hexdigest(), storage_key=key)
    db.add(doc)
    db.flush()
    job = AIExtractionJob(document_id=doc.id, subject_id=subject_id, requested_by=user.id, mode=mode)
    db.add(job)
    audit(db, user.id, "document_uploaded", "document", doc.id, {"mode": mode, "size": len(data)}, request)
    db.commit()
    return {"job_id": job.id, "document_id": doc.id, "status": job.status}


def _job_dict(job: AIExtractionJob, db: Session) -> dict:
    qs = db.query(Question).filter(Question.source_job_id == job.id).order_by(Question.created_at).all()
    doc = db.get(UploadedDocument, job.document_id)
    return {"id": job.id, "filename": doc.filename, "mode": job.mode, "status": job.status, "provider": job.provider,
            "error": job.error, "warnings": job.warnings or [], "ocr_used": job.ocr_used,
            "created_at": job.created_at, "finished_at": job.finished_at, "question_ids": [q.id for q in qs],
            "counts": {s: sum(1 for q in qs if q.status.value == s) for s in ("draft", "approved", "rejected")}}


@router.get("/jobs")
def list_jobs(user: User = Depends(staff), db: Session = Depends(get_db)):
    rows = (db.query(AIExtractionJob).filter(AIExtractionJob.requested_by == user.id)
            .order_by(AIExtractionJob.created_at.desc()).limit(50).all())
    return [_job_dict(j, db) for j in rows]


@router.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID, user: User = Depends(staff), db: Session = Depends(get_db)):
    job = db.get(AIExtractionJob, job_id)
    if not job or (job.requested_by != user.id and user.role.value != "admin"):
        raise HTTPException(404, "Job not found")
    return _job_dict(job, db)
