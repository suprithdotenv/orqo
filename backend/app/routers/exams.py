import hashlib
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from ..access import batch_for, exam_for, lab_for, subject_for
from ..db import get_db
from ..deps import admin_only, faculty_profile, staff
from ..models import (
    BatchStatus,
    Enrollment,
    EnrollStatus,
    Examination,
    ExaminationBatch,
    ExamStatus,
    Faculty,
    Laboratory,
    PoolQuestion,
    QuestionPool,
    Role,
    Student,
    User,
)
from ..services import scheduling as sch
from ..services.audit import audit, exam_event
from ..services.grading import finalize_enrollment
from ..services.papers import ensure_paper, load_pool_questions, validate_exam
from ..services.timing import _aware, effective_batch_status, utcnow

router = APIRouter(tags=["exams"])


class PoolIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    pick_count: int = Field(ge=1, le=100)
    quota: dict[str, int] | None = None
    question_ids: list[uuid.UUID] = Field(min_length=1)

    @model_validator(mode="after")
    def _q(self):
        if self.quota and set(self.quota) - {"easy", "medium", "hard"}:
            raise ValueError("quota keys must be easy/medium/hard")
        return self


class ExamIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    subject_id: uuid.UUID
    semester_number: int = Field(ge=1, le=12)
    faculty_id: uuid.UUID | None = None
    duration_minutes: int = Field(ge=5, le=480)
    late_entry_minutes: int = Field(default=10, ge=0, le=120)
    grace_minutes: int = Field(default=0, ge=0, le=60)
    instructions: str = Field(default="", max_length=10_000)
    shuffle_questions: bool = True
    shuffle_options: bool = True
    allow_back_navigation: bool = True
    track_focus_events: bool = False
    pools: list[PoolIn] = Field(min_length=1)


def _lock_labs(db: Session, lab_ids) -> None:
    """Serialise schedule changes touching the same labs (Postgres advisory locks; no-op on SQLite)."""
    if db.bind.dialect.name != "postgresql":
        return
    for lid in sorted(str(i) for i in lab_ids):
        key = int.from_bytes(hashlib.sha256(lid.encode()).digest()[:8], "big", signed=True)
        db.execute(text("select pg_advisory_xact_lock(:k)"), {"k": key})


def _set_pools(db: Session, user: User, exam: Examination, pools: list[PoolIn]) -> None:
    from ..models import Question
    exam.pools.clear()
    db.flush()
    for i, p in enumerate(pools):
        qs = db.query(Question).filter(Question.id.in_(p.question_ids)).all()
        if len(qs) != len(set(p.question_ids)):
            raise HTTPException(404, "Some questions were not found")
        for q in qs:
            subject_for(db, user, q.subject_id)
        pool = QuestionPool(name=p.name, position=i, pick_count=p.pick_count, quota=p.quota)
        for qid in set(p.question_ids):
            pool.members.append(PoolQuestion(question_id=qid))
        exam.pools.append(pool)


def _exam_dict(db: Session, e: Examination) -> dict:
    batches = db.query(ExaminationBatch).filter(ExaminationBatch.examination_id == e.id).order_by(ExaminationBatch.start_at).all()
    counts = dict(db.query(Enrollment.batch_id, func.count(Enrollment.id)).filter(
        Enrollment.examination_id == e.id).group_by(Enrollment.batch_id).all())
    return {"id": e.id, "title": e.title, "subject_id": e.subject_id, "department_id": e.department_id,
            "semester_number": e.semester_number, "faculty_id": e.faculty_id, "status": e.status.value,
            "duration_minutes": e.duration_minutes, "late_entry_minutes": e.late_entry_minutes,
            "grace_minutes": e.grace_minutes, "instructions": e.instructions,
            "shuffle_questions": e.shuffle_questions, "shuffle_options": e.shuffle_options,
            "allow_back_navigation": e.allow_back_navigation, "track_focus_events": e.track_focus_events,
            "results_released": e.results_released,
            "pools": [{"id": p.id, "name": p.name, "pick_count": p.pick_count, "quota": p.quota,
                       "question_ids": [m.question_id for m in p.members]} for p in e.pools],
            "batches": [{"id": b.id, "name": b.name, "laboratory_id": b.laboratory_id, "start_at": b.start_at,
                         "end_at": b.end_at, "capacity": b.capacity, "status": b.status.value,
                         "effective_status": effective_batch_status(b, e).value,
                         "students": counts.get(b.id, 0)} for b in batches]}


@router.post("/exams", status_code=201)
def create_exam(body: ExamIn, request: Request, user: User = Depends(staff), db: Session = Depends(get_db)):
    subj = subject_for(db, user, body.subject_id)
    if user.role == Role.faculty:
        fac = faculty_profile(db, user)
        if not fac:
            raise HTTPException(403, "No faculty profile")
        fid = fac.id
    else:
        if not body.faculty_id:
            raise HTTPException(422, "faculty_id required")
        fac = db.get(Faculty, body.faculty_id)
        if not fac or fac.user.institution_id != user.institution_id:
            raise HTTPException(404, "Faculty not found")
        fid = fac.id
    e = Examination(title=body.title, subject_id=subj.id, department_id=subj.department_id,
                    semester_number=body.semester_number, faculty_id=fid, created_by=user.id,
                    duration_minutes=body.duration_minutes, late_entry_minutes=body.late_entry_minutes,
                    grace_minutes=body.grace_minutes, instructions=body.instructions,
                    shuffle_questions=body.shuffle_questions, shuffle_options=body.shuffle_options,
                    allow_back_navigation=body.allow_back_navigation, track_focus_events=body.track_focus_events)
    db.add(e)
    db.flush()
    _set_pools(db, user, e, body.pools)
    audit(db, user.id, "exam_created", "examination", e.id, {"title": e.title}, request)
    db.commit()
    return _exam_dict(db, e)


@router.get("/exams")
def list_exams(user: User = Depends(staff), db: Session = Depends(get_db)):
    from ..models import Department
    qs = db.query(Examination).join(Department, Examination.department_id == Department.id).filter(
        Department.institution_id == user.institution_id)
    if user.role == Role.faculty:
        fac = faculty_profile(db, user)
        qs = qs.filter((Examination.faculty_id == (fac.id if fac else None)) | (Examination.created_by == user.id))
    return [_exam_dict(db, e) for e in qs.order_by(Examination.created_at.desc()).limit(200).all()]


@router.get("/exams/{exam_id}")
def get_exam(exam_id: uuid.UUID, user: User = Depends(staff), db: Session = Depends(get_db)):
    return _exam_dict(db, exam_for(db, user, exam_id))


@router.put("/exams/{exam_id}")
def update_exam(exam_id: uuid.UUID, body: ExamIn, request: Request, user: User = Depends(staff),
                db: Session = Depends(get_db)):
    e = exam_for(db, user, exam_id, write=True)
    if e.status != ExamStatus.draft:
        raise HTTPException(409, "Published examinations are frozen; papers have been generated")
    subj = subject_for(db, user, body.subject_id)
    for f in ("title", "semester_number", "duration_minutes", "late_entry_minutes", "grace_minutes", "instructions",
              "shuffle_questions", "shuffle_options", "allow_back_navigation", "track_focus_events"):
        setattr(e, f, getattr(body, f))
    e.subject_id, e.department_id = subj.id, subj.department_id
    _set_pools(db, user, e, body.pools)
    audit(db, user.id, "exam_updated", "examination", e.id, request=request)
    db.commit()
    return _exam_dict(db, e)


# ---------------- scheduling ----------------
class ScheduleIn(BaseModel):
    laboratory_ids: list[uuid.UUID] = Field(min_length=1)
    first_start: datetime
    gap_minutes: int = Field(default=15, ge=0, le=240)
    batch_size: int | None = Field(default=None, ge=1)
    student_ids: list[uuid.UUID] | None = None  # default: all eligible, not yet enrolled


def _build_plan(db: Session, user: User, e: Examination, body: ScheduleIn):
    if body.first_start.tzinfo is None:
        raise HTTPException(422, "first_start must include a timezone offset")
    labs = [lab_for(db, user, i) for i in body.laboratory_ids]
    if body.student_ids is not None:
        valid = {s.id for s in db.query(Student).filter(Student.id.in_(body.student_ids)).all()}
        if len(valid) != len(set(body.student_ids)):
            raise HTTPException(404, "Some students not found")
        enrolled = {r[0] for r in db.query(Enrollment.student_id).filter(Enrollment.examination_id == e.id)}
        sids = [i for i in dict.fromkeys(body.student_ids) if i not in enrolled]
    else:
        sids = sch.eligible_student_ids(db, e)
    if not sids:
        raise HTTPException(422, "No students to schedule")
    plan = sch.plan_batches(e, labs, sids, body.first_start, body.gap_minutes, body.batch_size)
    conflicts = sch.internal_overlaps(plan)
    for pb in plan:
        conflicts += sch.lab_conflicts(db, pb.laboratory_id, pb.start_at, pb.end_at)
        conflicts += sch.student_conflicts(db, pb.student_ids, pb.start_at, pb.end_at)
    return plan, conflicts


def _plan_dict(plan, conflicts):
    return {"batches": [{"name": p.name, "laboratory_id": p.laboratory_id, "start_at": p.start_at, "end_at": p.end_at,
                         "students": len(p.student_ids), "lab_capacity": p.capacity} for p in plan],
            "total_students": sum(len(p.student_ids) for p in plan), "conflicts": conflicts}


@router.post("/exams/{exam_id}/schedule/preview")
def schedule_preview(exam_id: uuid.UUID, body: ScheduleIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    e = exam_for(db, user, exam_id)
    plan, conflicts = _build_plan(db, user, e, body)
    return _plan_dict(plan, conflicts)


@router.post("/exams/{exam_id}/schedule/apply", status_code=201)
def schedule_apply(exam_id: uuid.UUID, body: ScheduleIn, request: Request, user: User = Depends(admin_only),
                   db: Session = Depends(get_db)):
    e = exam_for(db, user, exam_id)
    if e.status == ExamStatus.cancelled:
        raise HTTPException(409, "Examination is cancelled")
    _lock_labs(db, body.laboratory_ids)
    plan, conflicts = _build_plan(db, user, e, body)
    if conflicts:
        raise HTTPException(409, {"message": "Schedule conflicts", "conflicts": jsonable(conflicts)})
    existing = db.query(func.count(ExaminationBatch.id)).filter(ExaminationBatch.examination_id == e.id).scalar()
    questions = load_pool_questions(db, e) if e.status == ExamStatus.published else None
    for i, pb in enumerate(plan):
        b = ExaminationBatch(examination_id=e.id, laboratory_id=pb.laboratory_id, name=f"Batch {existing + i + 1}",
                             start_at=pb.start_at, end_at=pb.end_at, capacity=pb.capacity)
        db.add(b)
        db.flush()
        for seat, sid in enumerate(pb.student_ids, start=1):
            en = Enrollment(examination_id=e.id, batch_id=b.id, student_id=sid, seat_no=seat)
            db.add(en)
            db.flush()
            if questions is not None:
                ensure_paper(db, e, en, questions)
    audit(db, user.id, "schedule_applied", "examination", e.id,
          {"batches": len(plan), "students": sum(len(p.student_ids) for p in plan)}, request)
    db.commit()
    return _exam_dict(db, e)


def jsonable(x):
    from fastapi.encoders import jsonable_encoder
    return jsonable_encoder(x)


@router.post("/exams/{exam_id}/publish")
def publish_exam(exam_id: uuid.UUID, request: Request, user: User = Depends(staff), db: Session = Depends(get_db)):
    e = exam_for(db, user, exam_id, write=True)
    if e.status != ExamStatus.draft:
        raise HTTPException(409, "Already published or cancelled")
    problems = validate_exam(db, e)
    batches = db.query(ExaminationBatch).filter(ExaminationBatch.examination_id == e.id).count()
    if not batches:
        problems.append("No batches scheduled. Ask an administrator to schedule the examination.")
    if problems:
        raise HTTPException(422, {"message": "Examination is not ready to publish", "problems": problems})
    questions = load_pool_questions(db, e)
    n = 0
    for en in db.query(Enrollment).filter(Enrollment.examination_id == e.id).all():
        n += ensure_paper(db, e, en, questions)
    e.status = ExamStatus.published
    audit(db, user.id, "exam_published", "examination", e.id, {"papers_generated": n}, request)
    db.commit()
    return _exam_dict(db, e)


@router.post("/exams/{exam_id}/cancel")
def cancel_exam(exam_id: uuid.UUID, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    e = exam_for(db, user, exam_id)
    started = db.query(Enrollment).filter(Enrollment.examination_id == e.id, Enrollment.started_at.isnot(None)).count()
    if started:
        raise HTTPException(409, "Students have already started; terminate batches instead")
    e.status = ExamStatus.cancelled
    audit(db, user.id, "exam_cancelled", "examination", e.id, request=request)
    db.commit()
    return _exam_dict(db, e)


# ---------------- reschedule ----------------
class RescheduleIn(BaseModel):
    start_at: datetime
    end_at: datetime
    laboratory_id: uuid.UUID | None = None


def _reschedule_plan(db, user, b: ExaminationBatch, e: Examination, body: RescheduleIn):
    if body.start_at.tzinfo is None or body.end_at.tzinfo is None:
        raise HTTPException(422, "Times must include a timezone offset")
    if b.status != BatchStatus.scheduled or utcnow() >= _aware(b.start_at):
        raise HTTPException(409, "Only batches that have not opened can be rescheduled")
    if body.end_at <= body.start_at:
        raise HTTPException(422, "end_at must be after start_at")
    if (body.end_at - body.start_at) < timedelta(minutes=sch.window_minutes(e)):
        raise HTTPException(422, f"Window must be at least {sch.window_minutes(e)} minutes (late entry + duration)")
    lab = lab_for(db, user, body.laboratory_id or b.laboratory_id)
    sids = [r[0] for r in db.query(Enrollment.student_id).filter(Enrollment.batch_id == b.id)]
    if len(sids) > lab.capacity:
        raise HTTPException(422, f"Lab '{lab.name}' capacity {lab.capacity} < {len(sids)} students")
    conflicts = sch.lab_conflicts(db, lab.id, body.start_at, body.end_at, exclude_batch_id=b.id)
    conflicts += sch.student_conflicts(db, sids, body.start_at, body.end_at, exclude_batch_id=b.id)
    return lab, sids, conflicts


@router.post("/batches/{batch_id}/reschedule/preview")
def reschedule_preview(batch_id: uuid.UUID, body: RescheduleIn, user: User = Depends(admin_only),
                       db: Session = Depends(get_db)):
    b, e = batch_for(db, user, batch_id)
    lab, sids, conflicts = _reschedule_plan(db, user, b, e, body)
    studs = db.query(Student).filter(Student.id.in_(sids)).order_by(Student.usn).all()
    fac = db.get(Faculty, e.faculty_id)
    old_lab = db.get(Laboratory, b.laboratory_id)
    return {"affected_students": len(studs), "students": [{"usn": s.usn, "name": s.user.full_name} for s in studs[:300]],
            "affected_faculty": [{"id": fac.id, "name": fac.user.full_name, "email": fac.user.email}],
            "lab_change": None if lab.id == old_lab.id else {"from": old_lab.name, "to": lab.name},
            "time_change": {"from": {"start_at": b.start_at, "end_at": b.end_at},
                            "to": {"start_at": body.start_at, "end_at": body.end_at}},
            "conflicts": conflicts}


@router.post("/batches/{batch_id}/reschedule/apply")
def reschedule_apply(batch_id: uuid.UUID, body: RescheduleIn, request: Request, user: User = Depends(admin_only),
                     db: Session = Depends(get_db)):
    b, e = batch_for(db, user, batch_id)
    _lock_labs(db, [body.laboratory_id or b.laboratory_id])
    lab, sids, conflicts = _reschedule_plan(db, user, b, e, body)
    if conflicts:
        raise HTTPException(409, {"message": "Schedule conflicts", "conflicts": jsonable(conflicts)})
    before = {"start_at": b.start_at.isoformat(), "end_at": b.end_at.isoformat(), "lab": str(b.laboratory_id)}
    b.start_at, b.end_at, b.laboratory_id, b.capacity = body.start_at, body.end_at, lab.id, lab.capacity
    audit(db, user.id, "batch_rescheduled", "batch", b.id,
          {"before": before, "after": {"start_at": body.start_at.isoformat(), "end_at": body.end_at.isoformat(),
                                       "lab": str(lab.id)}, "students_notified": len(sids)}, request)
    db.commit()
    return _exam_dict(db, e)


# ---------------- live control ----------------
def _require_published(e: Examination):
    if e.status != ExamStatus.published:
        raise HTTPException(409, "Examination is not published")


@router.post("/batches/{batch_id}/start")
def batch_start(batch_id: uuid.UUID, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    b, e = batch_for(db, user, batch_id)
    _require_published(e)
    if b.status != BatchStatus.scheduled:
        raise HTTPException(409, f"Batch is {b.status.value}")
    now = utcnow()
    if now < _aware(b.start_at):
        _lock_labs(db, [b.laboratory_id])
        if sch.lab_conflicts(db, b.laboratory_id, now, b.end_at, exclude_batch_id=b.id):
            raise HTTPException(409, "Starting early conflicts with another booking in this lab")
        b.start_at = now
    b.status = BatchStatus.active
    audit(db, user.id, "batch_started", "batch", b.id, request=request)
    db.commit()
    return {"status": b.status.value}


@router.post("/batches/{batch_id}/pause")
def batch_pause(batch_id: uuid.UUID, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    b, e = batch_for(db, user, batch_id)
    if effective_batch_status(b, e) != BatchStatus.active:
        raise HTTPException(409, "Only an active batch can be paused")
    b.status, b.paused_at = BatchStatus.paused, utcnow()
    audit(db, user.id, "batch_paused", "batch", b.id, request=request)
    exam_event(db, e.id, None, "batch_paused", {"batch_id": str(b.id)})
    db.commit()
    return {"status": b.status.value}


@router.post("/batches/{batch_id}/resume")
def batch_resume(batch_id: uuid.UUID, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    b, e = batch_for(db, user, batch_id)
    if b.status != BatchStatus.paused:
        raise HTTPException(409, "Batch is not paused")
    dur = max(0, int((utcnow() - _aware(b.paused_at)).total_seconds()))
    b.paused_total_seconds += dur
    db.query(Enrollment).filter(Enrollment.batch_id == b.id, Enrollment.status == EnrollStatus.started).update(
        {Enrollment.pause_shift_seconds: Enrollment.pause_shift_seconds + dur})
    b.status, b.paused_at = BatchStatus.active, None
    audit(db, user.id, "batch_resumed", "batch", b.id, {"paused_seconds": dur}, request)
    exam_event(db, e.id, None, "batch_resumed", {"batch_id": str(b.id), "paused_seconds": dur})
    db.commit()
    return {"status": b.status.value, "paused_seconds": dur}


@router.post("/batches/{batch_id}/terminate")
def batch_terminate(batch_id: uuid.UUID, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    b, e = batch_for(db, user, batch_id)
    if b.status == BatchStatus.terminated:
        raise HTTPException(409, "Already terminated")
    b.status, b.terminated_at = BatchStatus.terminated, utcnow()
    n = 0
    for en in db.query(Enrollment).filter(Enrollment.batch_id == b.id, Enrollment.status == EnrollStatus.started).all():
        finalize_enrollment(db, en, EnrollStatus.expired, "terminated_by_admin")
        n += 1
    audit(db, user.id, "batch_terminated", "batch", b.id, {"finalized": n}, request)
    db.commit()
    return {"status": b.status.value, "finalized": n}


class ExtendIn(BaseModel):
    seconds: int = Field(ge=60, le=3 * 3600)
    reason: str = Field(min_length=3, max_length=500)


@router.post("/enrollments/{enrollment_id}/extend")
def extend_time(enrollment_id: uuid.UUID, body: ExtendIn, request: Request, user: User = Depends(admin_only),
                db: Session = Depends(get_db)):
    en = db.get(Enrollment, enrollment_id)
    if not en:
        raise HTTPException(404, "Enrollment not found")
    b, e = batch_for(db, user, en.batch_id)
    if en.status in (EnrollStatus.submitted, EnrollStatus.expired):
        raise HTTPException(409, "Already finished")
    en.extra_time_seconds += body.seconds
    audit(db, user.id, "time_extended", "enrollment", en.id, body.model_dump(), request)
    exam_event(db, e.id, en.id, "time_extended", {"seconds": body.seconds, "reason": body.reason, "by": str(user.id)})
    db.commit()
    return {"extra_time_seconds": en.extra_time_seconds}


@router.post("/batches/{batch_id}/extend-all")
def extend_all(batch_id: uuid.UUID, body: ExtendIn, request: Request, user: User = Depends(admin_only),
               db: Session = Depends(get_db)):
    b, e = batch_for(db, user, batch_id)
    n = db.query(Enrollment).filter(Enrollment.batch_id == b.id,
                                    Enrollment.status.in_([EnrollStatus.assigned, EnrollStatus.started])).update(
        {Enrollment.extra_time_seconds: Enrollment.extra_time_seconds + body.seconds})
    audit(db, user.id, "time_extended_batch", "batch", b.id, {**body.model_dump(), "students": n}, request)
    db.commit()
    return {"students": n}


class MoveIn(BaseModel):
    batch_id: uuid.UUID


@router.post("/enrollments/{enrollment_id}/move")
def move_student(enrollment_id: uuid.UUID, body: MoveIn, request: Request, user: User = Depends(admin_only),
                 db: Session = Depends(get_db)):
    en = db.get(Enrollment, enrollment_id)
    if not en:
        raise HTTPException(404, "Enrollment not found")
    old_b, e = batch_for(db, user, en.batch_id)
    new_b, e2 = batch_for(db, user, body.batch_id)
    if e2.id != e.id:
        raise HTTPException(422, "Target batch belongs to a different examination")
    if en.started_at is not None:
        raise HTTPException(409, "Student has already started")
    if new_b.status != BatchStatus.scheduled or utcnow() >= _aware(new_b.start_at):
        raise HTTPException(409, "Target batch is not open for assignment")
    taken = db.query(func.count(Enrollment.id)).filter(Enrollment.batch_id == new_b.id).scalar()
    if taken >= new_b.capacity:
        raise HTTPException(409, "Target batch is full")
    conf = sch.student_conflicts(db, [en.student_id], new_b.start_at, new_b.end_at, exclude_batch_id=old_b.id)
    if conf:
        raise HTTPException(409, {"message": "Student has a conflicting exam", "conflicts": jsonable(conf)})
    en.batch_id, en.seat_no = new_b.id, taken + 1
    audit(db, user.id, "student_moved", "enrollment", en.id,
          {"from": str(old_b.id), "to": str(new_b.id)}, request)
    db.commit()
    return {"batch_id": new_b.id}


@router.get("/exams/{exam_id}/enrollments")
def list_enrollments(exam_id: uuid.UUID, user: User = Depends(staff), db: Session = Depends(get_db)):
    e = exam_for(db, user, exam_id)
    rows = (db.query(Enrollment, Student).join(Student, Student.id == Enrollment.student_id)
            .filter(Enrollment.examination_id == e.id).order_by(Student.usn).all())
    return [{"id": en.id, "batch_id": en.batch_id, "usn": st.usn, "name": st.user.full_name, "status": en.status.value,
             "seat_no": en.seat_no, "extra_time_seconds": en.extra_time_seconds, "started_at": en.started_at,
             "submitted_at": en.submitted_at} for en, st in rows]
