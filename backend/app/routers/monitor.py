import asyncio
import json
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..access import exam_for
from ..db import SessionLocal, get_db
from ..deps import admin_only, staff
from ..models import (
    AuditLog,
    BatchStatus,
    Department,
    Enrollment,
    EnrollStatus,
    Examination,
    ExaminationBatch,
    ExaminationEvent,
    ExamStatus,
    ExecutionJob,
    Student,
    User,
)
from ..services.timing import _aware, effective_batch_status, enrollment_state, utcnow

router = APIRouter(prefix="/monitor", tags=["monitor"])
DISCONNECT_AFTER = timedelta(seconds=45)


def snapshot(db: Session, institution_id) -> dict:
    now = utcnow()
    exams = (db.query(Examination).join(Department, Department.id == Examination.department_id)
             .filter(Department.institution_id == institution_id, Examination.status == ExamStatus.published).all())
    out = []
    for e in exams:
        for b in db.query(ExaminationBatch).filter(ExaminationBatch.examination_id == e.id).all():
            eff = effective_batch_status(b, e, now)
            ens = db.query(Enrollment).filter(Enrollment.batch_id == b.id).all()
            c = {"total": len(ens), "not_started": 0, "connected": 0, "disconnected": 0, "submitted": 0,
                 "expired": 0, "pending_results": 0}
            for en in ens:
                if en.status == EnrollStatus.submitted:
                    c["submitted"] += 1
                elif en.status == EnrollStatus.expired:
                    c["expired"] += 1
                elif en.status == EnrollStatus.assigned:
                    c["not_started"] += 1
                else:
                    seen = _aware(en.last_seen_at) if en.last_seen_at else None
                    if seen and now - seen <= DISCONNECT_AFTER:
                        c["connected"] += 1
                    else:
                        c["disconnected"] += 1
            if eff in (BatchStatus.active, BatchStatus.paused) or eff == BatchStatus.scheduled:
                out.append({"exam_id": e.id, "title": e.title, "batch_id": b.id, "batch": b.name,
                            "status": eff.value, "start_at": b.start_at, "end_at": b.end_at, **c})
    q = dict(db.query(ExecutionJob.status, func.count(ExecutionJob.id))
             .filter(ExecutionJob.status.in_(["queued", "running"])).group_by(ExecutionJob.status).all())
    recent = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(10).all()
    return {"server_time": now, "batches": out, "execution_queue": {"queued": q.get("queued", 0),
                                                                    "running": q.get("running", 0)},
            "recent_actions": [{"action": a.action, "entity_type": a.entity_type, "at": a.created_at,
                                "detail": a.detail} for a in recent]}


@router.get("/overview")
def overview(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    return snapshot(db, user.institution_id)


@router.get("/stream")
async def stream(user: User = Depends(admin_only)):
    """Server-Sent Events: a fresh snapshot every 3 s. (Client uses fetch + Authorization header.)"""
    inst = user.institution_id

    async def gen():
        while True:
            def work():
                db = SessionLocal()
                try:
                    return snapshot(db, inst)
                finally:
                    db.close()
            data = await asyncio.get_running_loop().run_in_executor(None, work)
            yield f"data: {json.dumps(jsonable_encoder(data))}\n\n"
            await asyncio.sleep(3)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/exams/{exam_id}/students")
def students(exam_id: uuid.UUID, user: User = Depends(staff), db: Session = Depends(get_db)):
    e = exam_for(db, user, exam_id)
    now = utcnow()
    rows = (db.query(Enrollment, Student, ExaminationBatch).join(Student, Student.id == Enrollment.student_id)
            .join(ExaminationBatch, ExaminationBatch.id == Enrollment.batch_id)
            .filter(Enrollment.examination_id == e.id).order_by(Student.usn).all())
    out = []
    for en, st, b in rows:
        seen = _aware(en.last_seen_at) if en.last_seen_at else None
        out.append({"enrollment_id": en.id, "usn": st.usn, "name": st.user.full_name, "batch": b.name,
                    "state": enrollment_state(en, b, e, now), "status": en.status.value,
                    "connected": bool(seen and now - seen <= DISCONNECT_AFTER and en.status == EnrollStatus.started),
                    "last_seen_at": en.last_seen_at, "extra_time_seconds": en.extra_time_seconds})
    return out


@router.get("/exams/{exam_id}/events")
def events(exam_id: uuid.UUID, enrollment_id: uuid.UUID | None = None, limit: int = Query(200, le=1000),
           user: User = Depends(staff), db: Session = Depends(get_db)):
    e = exam_for(db, user, exam_id)
    qs = (db.query(ExaminationEvent, Student).outerjoin(Enrollment, Enrollment.id == ExaminationEvent.enrollment_id)
          .outerjoin(Student, Student.id == Enrollment.student_id).filter(ExaminationEvent.examination_id == e.id))
    if enrollment_id:
        qs = qs.filter(ExaminationEvent.enrollment_id == enrollment_id)
    rows = qs.order_by(ExaminationEvent.id.desc()).limit(limit).all()
    return [{"id": ev.id, "type": ev.event_type, "usn": st.usn if st else None, "payload": ev.payload,
             "at": ev.created_at, "optional": ev.event_type.startswith("opt_")} for ev, st in rows]
