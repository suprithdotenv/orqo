import re
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import get_settings
from ..db import get_db
from ..deps import current_student
from ..models import (
    Assignment,
    CodeSubmission,
    Enrollment,
    EnrollStatus,
    Examination,
    ExaminationBatch,
    ExaminationResult,
    ExecutionJob,
    Laboratory,
    QType,
    Question,
    QuestionResult,
    Student,
    StudentAnswer,
    TestCase,
)
from ..services.audit import exam_event
from ..services.grading import finalize_enrollment, latest_answer
from ..services.timing import _aware, enrollment_deadline, enrollment_state, utcnow

router = APIRouter(prefix="/student", tags=["student"])
PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")
MAX_CODE = 100_000
LANGS = {"c", "cpp", "python", "java"}
MAX_GLOBAL_QUEUE = 5000


def _sub(text: str | None, params: dict) -> str | None:
    if text is None:
        return None
    return PLACEHOLDER.sub(lambda m: str(params.get(m.group(1), m.group(0))), text)


def _ctx(db: Session, st: Student, enrollment_id: uuid.UUID):
    en = db.get(Enrollment, enrollment_id)
    if not en or en.student_id != st.id:   # 404, not 403: do not reveal other students' IDs
        raise HTTPException(404, "Examination not found")
    b = db.get(ExaminationBatch, en.batch_id)
    e = db.get(Examination, en.examination_id)
    state = enrollment_state(en, b, e)
    if state == "expired" and en.status == EnrollStatus.started:
        finalize_enrollment(db, en, EnrollStatus.expired, "deadline_passed")
        db.commit()
    return en, b, e, state


def _timing(en, b, e) -> dict:
    now = utcnow()
    dl = enrollment_deadline(en, b, e, now)
    return {"server_time": now, "deadline": dl,
            "remaining_seconds": max(0, int((dl - now).total_seconds())) if dl else None}


@router.get("/exams")
def my_exams(st: Student = Depends(current_student), db: Session = Depends(get_db)):
    rows = (db.query(Enrollment, ExaminationBatch, Examination, Laboratory)
            .join(ExaminationBatch, Enrollment.batch_id == ExaminationBatch.id)
            .join(Examination, Examination.id == Enrollment.examination_id)
            .join(Laboratory, Laboratory.id == ExaminationBatch.laboratory_id)
            .filter(Enrollment.student_id == st.id, Examination.status == "published")
            .order_by(ExaminationBatch.start_at).all())
    out = []
    for en, b, e, lab in rows:
        out.append({"enrollment_id": en.id, "title": e.title, "state": enrollment_state(en, b, e),
                    "start_at": b.start_at, "end_at": b.end_at, "duration_minutes": e.duration_minutes,
                    "laboratory": lab.name, "seat_no": en.seat_no, "batch": b.name,
                    "results_released": e.results_released, "server_time": utcnow()})
    return out


@router.get("/exams/{enrollment_id}")
def exam_info(enrollment_id: uuid.UUID, st: Student = Depends(current_student), db: Session = Depends(get_db)):
    en, b, e, state = _ctx(db, st, enrollment_id)
    lab = db.get(Laboratory, b.laboratory_id)
    n = db.query(func.count(Assignment.id)).filter(Assignment.enrollment_id == en.id).scalar()
    return {"enrollment_id": en.id, "title": e.title, "instructions": e.instructions, "state": state,
            "duration_minutes": e.duration_minutes, "start_at": b.start_at, "end_at": b.end_at, "laboratory": lab.name,
            "question_count": n, "allow_back_navigation": e.allow_back_navigation,
            "track_focus_events": e.track_focus_events, "late_entry_minutes": e.late_entry_minutes,
            "receipt": en.submit_receipt, **_timing(en, b, e)}


@router.post("/exams/{enrollment_id}/start")
def start_exam(enrollment_id: uuid.UUID, st: Student = Depends(current_student), db: Session = Depends(get_db)):
    ratelimit.check(f"start:{st.id}", 30)
    # lock the enrollment row so concurrent start requests (double click, two tabs) are serialised
    en = db.query(Enrollment).filter(Enrollment.id == enrollment_id, Enrollment.student_id == st.id).with_for_update().one_or_none()
    if not en:
        raise HTTPException(404, "Examination not found")
    b = db.get(ExaminationBatch, en.batch_id)
    e = db.get(Examination, en.examination_id)
    state = enrollment_state(en, b, e)
    if state == "in_progress":
        exam_event(db, e.id, en.id, "exam_resumed")
        db.commit()
        return {"state": state, **_timing(en, b, e)}
    if state != "open":
        raise HTTPException(409, {"code": f"exam_{state}", "message": f"Examination is not open ({state})"})
    if not en.seed_hex:
        raise HTTPException(503, "Your paper is not ready; contact the invigilator")
    en.started_at = utcnow()
    en.status = EnrollStatus.started
    en.last_seen_at = en.started_at
    exam_event(db, e.id, en.id, "exam_started")
    db.commit()
    return {"state": "in_progress", **_timing(en, b, e)}


def _render_paper(db: Session, en: Enrollment, e: Examination) -> list[dict]:
    assigns = db.query(Assignment).filter(Assignment.enrollment_id == en.id).order_by(Assignment.position).all()
    qs = {q.id: q for q in db.query(Question).filter(Question.id.in_([a.question_id for a in assigns])).all()}
    variants = {v.id: v for q in qs.values() for v in q.variants}
    latest = {}
    for a in assigns:
        ans = latest_answer(db, a.id)
        latest[a.id] = ans
    out = []
    for a in assigns:
        q = qs[a.question_id]
        params = variants[a.variant_id].params if a.variant_id else {}
        item = {"assignment_id": a.id, "position": a.position, "qtype": q.qtype.value, "marks": a.marks,
                "title": _sub(q.title, params), "description": _sub(q.description, params), "topic": q.topic,
                "visited": a.visited, "marked_for_review": a.marked_for_review,
                "answer": latest[a.id].answer if latest[a.id] else None,
                "client_rev": latest[a.id].client_rev if latest[a.id] else 0}
        if q.qtype in (QType.mcq, QType.multi_select):
            by_id = {str(o.id): o for o in q.options}
            item["options"] = [{"id": oid, "text": by_id[oid].text} for oid in (a.option_order or []) if oid in by_id]
        if q.qtype == QType.coding:
            item["languages"] = (q.eval_spec or {}).get("languages", ["c", "cpp", "python", "java"])
            item["starter_code"] = {k: _sub(v, params) for k, v in (q.starter_code or {}).items()}
            vis = (db.query(TestCase).filter(TestCase.question_id == q.id, TestCase.is_hidden.is_(False))
                   .filter((TestCase.variant_id == a.variant_id) | (TestCase.variant_id.is_(None))).all())
            # ONLY visible (sample) cases are ever serialised to students
            item["sample_cases"] = [{"stdin": t.stdin, "expected_stdout": t.expected_stdout} for t in vis]
        out.append(item)
    return out


@router.get("/exams/{enrollment_id}/paper")
def get_paper(enrollment_id: uuid.UUID, st: Student = Depends(current_student), db: Session = Depends(get_db)):
    en, b, e, state = _ctx(db, st, enrollment_id)
    if state != "in_progress":
        raise HTTPException(409, {"code": f"exam_{state}", "message": f"Paper is not available ({state})"})
    return {"enrollment_id": en.id, "title": e.title, "instructions": e.instructions,
            "allow_back_navigation": e.allow_back_navigation, "track_focus_events": e.track_focus_events,
            "state": state, **_timing(en, b, e), "questions": _render_paper(db, en, e)}


class AnswerItem(BaseModel):
    assignment_id: uuid.UUID
    client_rev: int = Field(ge=1, le=10_000_000)
    answer: dict | None = None
    visited: bool | None = None
    marked_for_review: bool | None = None


class AnswersIn(BaseModel):
    items: list[AnswerItem] = Field(min_length=1, max_length=30)


def _valid_answer(q: Question, ans: dict) -> dict:
    if q.qtype in (QType.mcq, QType.multi_select):
        sel = ans.get("selected", [])
        if not isinstance(sel, list) or len(sel) > 20 or not all(isinstance(x, str) for x in sel):
            raise HTTPException(422, "Invalid selection")
        if q.qtype == QType.mcq and len(sel) > 1:
            raise HTTPException(422, "Only one option allowed")
        valid = {str(o.id) for o in q.options}
        if not set(sel) <= valid:
            raise HTTPException(422, "Unknown option")
        return {"selected": sorted(sel)}
    if q.qtype == QType.short_answer:
        t = ans.get("text", "")
        if not isinstance(t, str) or len(t) > 10_000:
            raise HTTPException(422, "Invalid text")
        return {"text": t}
    code, lang = ans.get("code", ""), ans.get("language")
    if not isinstance(code, str) or len(code) > MAX_CODE or lang not in LANGS:
        raise HTTPException(422, "Invalid code answer")
    return {"code": code, "language": lang}


@router.put("/exams/{enrollment_id}/answers")
def save_answers(enrollment_id: uuid.UUID, body: AnswersIn, st: Student = Depends(current_student),
                 db: Session = Depends(get_db)):
    ratelimit.check(f"autosave:{st.id}", get_settings().exam_autosave_rate_per_min)
    en, b, e, state = _ctx(db, st, enrollment_id)
    if state != "in_progress":
        raise HTTPException(409, {"code": f"exam_{state}", "message": f"Answers are closed ({state})",
                                  **({"receipt": en.submit_receipt} if en.submit_receipt else {})})
    assigns = {a.id: a for a in db.query(Assignment).filter(
        Assignment.enrollment_id == en.id, Assignment.id.in_([i.assignment_id for i in body.items])).all()}
    results = []
    for it in body.items:
        a = assigns.get(it.assignment_id)
        if a is None:
            raise HTTPException(404, "Unknown question for this paper")
        if it.visited is not None:
            a.visited = a.visited or it.visited
        if it.marked_for_review is not None:
            a.marked_for_review = it.marked_for_review
        if it.answer is None:
            results.append({"assignment_id": a.id, "client_rev": it.client_rev, "status": "flags_only"})
            continue
        q = db.get(Question, a.question_id)
        clean = _valid_answer(q, it.answer)
        cur = latest_answer(db, a.id)
        if cur and it.client_rev <= cur.client_rev:
            same = it.client_rev == cur.client_rev and cur.answer == clean
            results.append({"assignment_id": a.id, "client_rev": it.client_rev,
                            "status": "duplicate" if same else "stale", "server_rev": cur.client_rev})
            continue
        try:
            with db.begin_nested():
                db.add(StudentAnswer(assignment_id=a.id, client_rev=it.client_rev, answer=clean))
            results.append({"assignment_id": a.id, "client_rev": it.client_rev, "status": "saved"})
        except IntegrityError:   # concurrent identical save
            results.append({"assignment_id": a.id, "client_rev": it.client_rev, "status": "duplicate"})
    en.last_seen_at = utcnow()
    db.commit()
    return {"results": results, **_timing(en, b, e)}


@router.post("/exams/{enrollment_id}/heartbeat")
def heartbeat(enrollment_id: uuid.UUID, st: Student = Depends(current_student), db: Session = Depends(get_db)):
    ratelimit.check(f"hb:{st.id}", 60)
    en, b, e, state = _ctx(db, st, enrollment_id)
    now = utcnow()
    if state == "in_progress" and en.last_seen_at and (now - _aware(en.last_seen_at)) > timedelta(seconds=45):
        gap = int((now - _aware(en.last_seen_at)).total_seconds())
        exam_event(db, e.id, en.id, "disconnect", {"seconds": gap})
        exam_event(db, e.id, en.id, "reconnect", {"after_seconds": gap})
    if state == "in_progress":
        en.last_seen_at = now
    db.commit()
    return {"state": state, "receipt": en.submit_receipt, **_timing(en, b, e)}


class EventsIn(BaseModel):
    events: list[dict] = Field(max_length=20)


ALLOWED_EVENTS = {"question_view"}
OPTIONAL_EVENTS = {"focus_lost", "focus_gained", "fullscreen_exit", "paste"}


@router.post("/exams/{enrollment_id}/events", status_code=204)
def post_events(enrollment_id: uuid.UUID, body: EventsIn, st: Student = Depends(current_student),
                db: Session = Depends(get_db)):
    ratelimit.check(f"ev:{st.id}", 120)
    en, b, e, state = _ctx(db, st, enrollment_id)
    if state != "in_progress":
        return
    for ev in body.events:
        t = ev.get("type")
        if t in ALLOWED_EVENTS or (t in OPTIONAL_EVENTS and e.track_focus_events):
            payload = {k: v for k, v in ev.items() if k in ("assignment_id", "count") and isinstance(v, (str, int))}
            exam_event(db, e.id, en.id, ("opt_" if t in OPTIONAL_EVENTS else "") + t, payload)
    db.commit()


class SubmitIn(BaseModel):
    confirm: bool


@router.post("/exams/{enrollment_id}/submit")
def submit_exam(enrollment_id: uuid.UUID, body: SubmitIn, st: Student = Depends(current_student),
                db: Session = Depends(get_db)):
    if not body.confirm:
        raise HTTPException(422, "Submission must be confirmed")
    en = db.query(Enrollment).filter(Enrollment.id == enrollment_id, Enrollment.student_id == st.id).with_for_update().one_or_none()
    if not en:
        raise HTTPException(404, "Examination not found")
    b = db.get(ExaminationBatch, en.batch_id)
    e = db.get(Examination, en.examination_id)
    if en.status in (EnrollStatus.submitted, EnrollStatus.expired):   # idempotent
        return _receipt(db, en, e)
    state = enrollment_state(en, b, e)
    if state not in ("in_progress", "expired", "paused"):
        raise HTTPException(409, {"code": f"exam_{state}", "message": "Examination is not in progress"})
    finalize_enrollment(db, en, EnrollStatus.expired if state == "expired" else EnrollStatus.submitted,
                        "deadline_passed" if state == "expired" else "student_submitted")
    db.commit()
    return _receipt(db, en, e)


def _receipt(db: Session, en: Enrollment, e: Examination) -> dict:
    assigns = db.query(Assignment).filter(Assignment.enrollment_id == en.id).all()
    answered = sum(1 for a in assigns if latest_answer(db, a.id) is not None)
    return {"status": en.status.value, "receipt": en.submit_receipt, "submitted_at": en.submitted_at,
            "answered": answered, "total_questions": len(assigns), "title": e.title}


@router.get("/exams/{enrollment_id}/receipt")
def get_receipt(enrollment_id: uuid.UUID, st: Student = Depends(current_student), db: Session = Depends(get_db)):
    en, b, e, state = _ctx(db, st, enrollment_id)
    if en.status not in (EnrollStatus.submitted, EnrollStatus.expired):
        raise HTTPException(409, "Not submitted yet")
    return _receipt(db, en, e)


@router.get("/exams/{enrollment_id}/result")
def my_result(enrollment_id: uuid.UUID, st: Student = Depends(current_student), db: Session = Depends(get_db)):
    en, b, e, state = _ctx(db, st, enrollment_id)
    if not e.results_released:
        raise HTTPException(403, "Results have not been released")
    from ..services.grading import effective_marks
    er = db.get(ExaminationResult, en.id)
    if not er:
        raise HTTPException(409, "Result is still being computed")
    assigns = db.query(Assignment).filter(Assignment.enrollment_id == en.id).order_by(Assignment.position).all()
    rows = []
    for a in assigns:
        qr = db.get(QuestionResult, a.id)
        q = db.get(Question, a.question_id)
        rows.append({"position": a.position, "title": q.title, "max": a.marks,
                     "awarded": effective_marks(db, a.id, qr.auto_marks if qr else 0.0)})
    return {"title": e.title, "total": er.final_total, "max": er.max_total, "questions": rows}


# ---------------- code ----------------
class RunIn(BaseModel):
    assignment_id: uuid.UUID
    language: str
    source: str = Field(max_length=MAX_CODE)
    stdin: str = Field(default="", max_length=10_000)


def _enqueue(db: Session, st: Student, en: Enrollment, e: Examination, body: RunIn, kind: str) -> CodeSubmission:
    s = get_settings()
    if body.language not in LANGS:
        raise HTTPException(422, "Unsupported language")
    a = db.get(Assignment, body.assignment_id)
    if not a or a.enrollment_id != en.id:
        raise HTTPException(404, "Unknown question for this paper")
    q = db.get(Question, a.question_id)
    if q.qtype != QType.coding:
        raise HTTPException(422, "Not a coding question")
    if body.language not in (q.eval_spec or {}).get("languages", LANGS):
        raise HTTPException(422, "Language not enabled for this question")
    ratelimit.check(f"exec:{st.id}", s.exec_rate_limit_per_min)
    active = (db.query(func.count(CodeSubmission.id)).join(Assignment, Assignment.id == CodeSubmission.assignment_id)
              .filter(Assignment.enrollment_id == en.id, CodeSubmission.status.in_(["queued", "running"])).scalar())
    if active >= s.exec_max_queue_per_student:
        raise HTTPException(429, "You already have runs in progress; wait for them to finish")
    depth = db.query(func.count(ExecutionJob.id)).filter(ExecutionJob.status.in_(["queued", "running"])).scalar()
    if depth >= MAX_GLOBAL_QUEUE:
        raise HTTPException(503, "Code execution is busy; your code is saved. Try again shortly.")
    sub = CodeSubmission(assignment_id=a.id, kind=kind, language=body.language, source=body.source,
                         stdin=body.stdin if kind == "run" else None)
    db.add(sub)
    db.flush()
    db.add(ExecutionJob(submission_id=sub.id))
    exam_event(db, e.id, en.id, "code_run" if kind == "run" else "code_submit", {"assignment_id": str(a.id)})
    db.commit()
    return sub


def _sub_dict(sub: CodeSubmission) -> dict:
    d = {"id": sub.id, "assignment_id": sub.assignment_id, "kind": sub.kind, "language": sub.language,
         "status": sub.status, "created_at": sub.created_at, "compile_ok": sub.compile_ok,
         "compile_output": sub.compile_output}
    if sub.status in ("done", "error"):
        d["message"] = sub.run_stderr if sub.status == "error" else None
        if sub.kind == "run":
            d.update(stdout=sub.run_stdout, stderr=sub.run_stderr if sub.status == "done" else None,
                     sample_results=sub.case_results)
        else:
            # only counts and per-case verdicts; never hidden inputs/outputs
            d.update(passed=sub.passed, total=sub.total, case_verdicts=[
                {"index": c["index"], "verdict": c["verdict"]} for c in (sub.case_results or [])])
    return d


@router.post("/exams/{enrollment_id}/code/run", status_code=202)
def code_run(enrollment_id: uuid.UUID, body: RunIn, st: Student = Depends(current_student), db: Session = Depends(get_db)):
    en, b, e, state = _ctx(db, st, enrollment_id)
    if state != "in_progress":
        raise HTTPException(409, {"code": f"exam_{state}", "message": "Examination is not in progress"})
    return _sub_dict(_enqueue(db, st, en, e, body, "run"))


@router.post("/exams/{enrollment_id}/code/submit", status_code=202)
def code_submit(enrollment_id: uuid.UUID, body: RunIn, st: Student = Depends(current_student), db: Session = Depends(get_db)):
    en, b, e, state = _ctx(db, st, enrollment_id)
    if state != "in_progress":
        raise HTTPException(409, {"code": f"exam_{state}", "message": "Examination is not in progress"})
    return _sub_dict(_enqueue(db, st, en, e, body, "submit"))


@router.get("/exams/{enrollment_id}/code/submissions/{sub_id}")
def code_status(enrollment_id: uuid.UUID, sub_id: uuid.UUID, st: Student = Depends(current_student),
                db: Session = Depends(get_db)):
    en, *_ = _ctx(db, st, enrollment_id)
    sub = db.get(CodeSubmission, sub_id)
    a = db.get(Assignment, sub.assignment_id) if sub else None
    if not sub or a.enrollment_id != en.id:
        raise HTTPException(404, "Submission not found")
    return _sub_dict(sub)


@router.get("/exams/{enrollment_id}/code/submissions")
def code_history(enrollment_id: uuid.UUID, assignment_id: uuid.UUID, st: Student = Depends(current_student),
                 db: Session = Depends(get_db)):
    en, *_ = _ctx(db, st, enrollment_id)
    a = db.get(Assignment, assignment_id)
    if not a or a.enrollment_id != en.id:
        raise HTTPException(404, "Unknown question for this paper")
    subs = (db.query(CodeSubmission).filter(CodeSubmission.assignment_id == a.id)
            .order_by(CodeSubmission.created_at.desc()).limit(50).all())
    return [{**_sub_dict(s), "source": s.source} for s in subs]
