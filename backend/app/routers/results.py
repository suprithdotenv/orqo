import csv
import io
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..access import exam_for
from ..db import get_db
from ..deps import staff
from ..models import (
    Assignment,
    CodeSubmission,
    Enrollment,
    ExaminationResult,
    MarkOverride,
    Question,
    QuestionResult,
    Student,
    User,
)
from ..services.audit import audit
from ..services.grading import add_override, effective_marks, latest_answer

router = APIRouter(tags=["results"])


@router.get("/exams/{exam_id}/results")
def results(exam_id: uuid.UUID, user: User = Depends(staff), db: Session = Depends(get_db)):
    e = exam_for(db, user, exam_id)
    rows = (db.query(Enrollment, Student, ExaminationResult).join(Student, Student.id == Enrollment.student_id)
            .outerjoin(ExaminationResult, ExaminationResult.enrollment_id == Enrollment.id)
            .filter(Enrollment.examination_id == e.id).order_by(Student.usn).all())
    return {"released": e.results_released, "items": [
        {"enrollment_id": en.id, "usn": st.usn, "name": st.user.full_name, "status": en.status.value,
         "submitted_at": en.submitted_at, "auto_total": er.auto_total if er else None,
         "final_total": er.final_total if er else None, "max_total": er.max_total if er else None,
         "pending": er is None and en.submitted_at is not None} for en, st, er in rows]}


@router.get("/enrollments/{enrollment_id}/review")
def review(enrollment_id: uuid.UUID, user: User = Depends(staff), db: Session = Depends(get_db)):
    en = db.get(Enrollment, enrollment_id)
    if not en:
        raise HTTPException(404, "Not found")
    exam_for(db, user, en.examination_id)
    st = db.get(Student, en.student_id)
    out = []
    for a in db.query(Assignment).filter(Assignment.enrollment_id == en.id).order_by(Assignment.position).all():
        q = db.get(Question, a.question_id)
        qr = db.get(QuestionResult, a.id)
        ans = latest_answer(db, a.id)
        subs = (db.query(CodeSubmission).filter(CodeSubmission.assignment_id == a.id)
                .order_by(CodeSubmission.created_at).all())
        ovs = db.query(MarkOverride).filter(MarkOverride.assignment_id == a.id).order_by(MarkOverride.created_at).all()
        out.append({"assignment_id": a.id, "position": a.position, "title": q.title, "qtype": q.qtype.value,
                    "max": a.marks, "answer": ans.answer if ans else None,
                    "auto_marks": qr.auto_marks if qr else None, "needs_review": qr.needs_review if qr else False,
                    "detail": qr.detail if qr else None,
                    "final_marks": effective_marks(db, a.id, qr.auto_marks) if qr else None,
                    "overrides": [{"previous": o.previous_marks, "new": o.new_marks, "reason": o.reason,
                                   "by": str(o.overridden_by), "at": o.created_at} for o in ovs],
                    "submissions": [{"id": s.id, "kind": s.kind, "language": s.language, "status": s.status,
                                     "passed": s.passed, "total": s.total, "created_at": s.created_at,
                                     "source": s.source} for s in subs]})
    return {"student": {"usn": st.usn, "name": st.user.full_name}, "status": en.status.value,
            "seed": en.seed_hex, "questions": out}


class OverrideIn(BaseModel):
    new_marks: float = Field(ge=0)
    reason: str = Field(min_length=5, max_length=1000)


@router.post("/assignments/{assignment_id}/override")
def override(assignment_id: uuid.UUID, body: OverrideIn, request: Request, user: User = Depends(staff),
             db: Session = Depends(get_db)):
    a = db.get(Assignment, assignment_id)
    if not a:
        raise HTTPException(404, "Not found")
    en = db.get(Enrollment, a.enrollment_id)
    exam_for(db, user, en.examination_id, write=True)
    if db.get(QuestionResult, a.id) is None:
        raise HTTPException(409, "This answer has not been auto-graded yet")
    if body.new_marks > a.marks:
        raise HTTPException(422, f"Marks cannot exceed {a.marks}")
    ov = add_override(db, a.id, body.new_marks, body.reason, user.id)
    audit(db, user.id, "mark_override", "assignment", a.id,
          {"previous": ov.previous_marks, "new": ov.new_marks, "reason": body.reason}, request)
    db.commit()
    return {"previous": ov.previous_marks, "new": ov.new_marks}


@router.post("/exams/{exam_id}/release-results")
def release(exam_id: uuid.UUID, release: bool, request: Request, user: User = Depends(staff), db: Session = Depends(get_db)):
    e = exam_for(db, user, exam_id, write=True)
    e.results_released = release
    audit(db, user.id, "results_released" if release else "results_withdrawn", "examination", e.id, request=request)
    db.commit()
    return {"released": e.results_released}


def _csv_safe(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s   # CSV/formula-injection guard


@router.get("/exams/{exam_id}/results.csv")
def export_csv(exam_id: uuid.UUID, request: Request, user: User = Depends(staff), db: Session = Depends(get_db)):
    e = exam_for(db, user, exam_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    enrollments = (db.query(Enrollment, Student, ExaminationResult).join(Student, Student.id == Enrollment.student_id)
                   .outerjoin(ExaminationResult, ExaminationResult.enrollment_id == Enrollment.id)
                   .filter(Enrollment.examination_id == e.id).order_by(Student.usn).all())
    w.writerow(["usn", "name", "status", "submitted_at", "auto_total", "final_total", "max_total", "overridden"])
    for en, st, er in enrollments:
        ids = [a.id for a in db.query(Assignment).filter(Assignment.enrollment_id == en.id).all()]
        ovr = bool(ids and db.query(MarkOverride).filter(MarkOverride.assignment_id.in_(ids)).first())
        w.writerow([_csv_safe(x) for x in (st.usn, st.user.full_name, en.status.value, en.submitted_at,
                                           er.auto_total if er else "", er.final_total if er else "",
                                           er.max_total if er else "", "yes" if ovr else "no")])
    audit(db, user.id, "results_exported", "examination", e.id, request=request)
    db.commit()
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="results-{e.id}.csv"'})
