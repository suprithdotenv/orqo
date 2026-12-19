"""Marks computation. Original automatic marks are never overwritten; overrides are separate rows."""
import uuid
from datetime import UTC, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import (
    Assignment,
    CodeSubmission,
    Enrollment,
    EnrollStatus,
    ExaminationResult,
    ExecutionJob,
    MarkOverride,
    QType,
    Question,
    QuestionResult,
    StudentAnswer,
)
from .audit import exam_event


def latest_answer(db: Session, assignment_id) -> StudentAnswer | None:
    return (db.query(StudentAnswer).filter(StudentAnswer.assignment_id == assignment_id)
            .order_by(StudentAnswer.client_rev.desc()).first())


def effective_marks(db: Session, assignment_id, auto: float) -> float:
    ov = (db.query(MarkOverride).filter(MarkOverride.assignment_id == assignment_id)
          .order_by(MarkOverride.created_at.desc()).first())
    return ov.new_marks if ov else auto


def grade_objective(q: Question, marks: float, ans: dict | None) -> tuple[float, bool, dict]:
    if q.qtype in (QType.mcq, QType.multi_select):
        sel = set((ans or {}).get("selected") or [])
        correct = {str(o.id) for o in q.options if o.is_correct}
        ok = sel == correct and bool(sel)
        return (marks if ok else 0.0), False, {"rule": "exact-match, all-or-nothing", "selected": sorted(sel),
                                              "correct_count": len(correct), "answered": bool(sel)}
    if q.qtype == QType.short_answer:
        text = ((ans or {}).get("text") or "").strip()
        spec = q.eval_spec or {}
        cs = spec.get("case_sensitive", False)
        norm = (lambda s: " ".join(s.split())) if cs else (lambda s: " ".join(s.casefold().split()))
        accepted = [norm(a) for a in spec.get("accepted", [])]
        if text and accepted and norm(text) in accepted:
            return marks, False, {"rule": "matched accepted answer"}
        return 0.0, bool(text), {"rule": "no automatic match" if text else "unanswered",
                                 "needs_manual_review": bool(text)}
    raise ValueError("not objective")


def _final_code_submission(db: Session, a: Assignment, ans: dict | None) -> CodeSubmission | None:
    """Coding marks come from the latest 'submit' grading of the final saved code (queued if missing)."""
    code = (ans or {}).get("code")
    lang = (ans or {}).get("language")
    if not code or not lang:
        return None
    sub = (db.query(CodeSubmission).filter(CodeSubmission.assignment_id == a.id, CodeSubmission.kind == "submit")
           .order_by(CodeSubmission.created_at.desc()).first())
    if sub and sub.source == code and sub.language == lang:
        return sub
    sub = CodeSubmission(assignment_id=a.id, kind="submit", language=lang, source=code, status="queued")
    db.add(sub)
    db.flush()
    db.add(ExecutionJob(submission_id=sub.id))
    return sub


def recompute_enrollment(db: Session, en: Enrollment) -> dict:
    """Idempotent. Computes per-question auto marks; coding questions wait for their execution job."""
    assigns = db.query(Assignment).filter(Assignment.enrollment_id == en.id).order_by(Assignment.position).all()
    pending = 0
    auto_total = final_total = max_total = 0.0
    for a in assigns:
        q = db.get(Question, a.question_id)
        ans = latest_answer(db, a.id)
        adata = ans.answer if ans else None
        max_total += a.marks
        if q.qtype == QType.coding:
            sub = _final_code_submission(db, a, adata) if adata else None
            if sub is None:
                auto, review, detail = 0.0, False, {"rule": "no code submitted"}
            elif sub.status not in ("done", "error"):
                pending += 1
                continue
            elif sub.status == "error" or sub.score_fraction is None:
                auto, review, detail = 0.0, True, {"rule": "execution failed; needs manual review"}
            else:
                auto = round(a.marks * sub.score_fraction, 4)
                review = False
                detail = {"rule": "weighted hidden/visible test cases", "submission_id": str(sub.id),
                          "compile_ok": sub.compile_ok, "passed": sub.passed, "total": sub.total}
        else:
            auto, review, detail = grade_objective(q, a.marks, adata)
        qr = db.get(QuestionResult, a.id)
        if qr is None:
            db.add(QuestionResult(assignment_id=a.id, auto_marks=auto, needs_review=review, detail=detail))
        else:
            qr.auto_marks, qr.needs_review, qr.detail, qr.computed_at = auto, review, detail, datetime.now(UTC)
        auto_total += auto
        final_total += effective_marks(db, a.id, auto)
    if pending == 0:
        er = db.get(ExaminationResult, en.id)
        if er is None:
            db.add(ExaminationResult(enrollment_id=en.id, auto_total=auto_total, final_total=final_total,
                                     max_total=max_total))
        else:
            er.auto_total, er.final_total, er.max_total = auto_total, final_total, max_total
            er.finalized_at = datetime.now(UTC)
    return {"pending_coding": pending, "auto_total": auto_total, "final_total": final_total}


def finalize_enrollment(db: Session, en: Enrollment, status: EnrollStatus, reason: str) -> None:
    """Idempotent: only the first call changes status and writes the receipt."""
    if en.status in (EnrollStatus.submitted, EnrollStatus.expired):
        return
    import hashlib
    en.status = status
    en.submitted_at = datetime.now(UTC)
    last = db.query(func.max(StudentAnswer.id)).join(
        Assignment, Assignment.id == StudentAnswer.assignment_id).filter(Assignment.enrollment_id == en.id).scalar()
    en.submit_receipt = hashlib.sha256(f"{en.id}:{en.submitted_at.isoformat()}:{last}".encode()).hexdigest()[:20].upper()
    exam_event(db, en.examination_id, en.id, "examination_completed", {"reason": reason, "receipt": en.submit_receipt})
    db.flush()
    recompute_enrollment(db, en)


def add_override(db: Session, assignment_id: uuid.UUID, new_marks: float, reason: str, user_id) -> MarkOverride:
    qr = db.get(QuestionResult, assignment_id)
    a = db.get(Assignment, assignment_id)
    prev = effective_marks(db, assignment_id, qr.auto_marks if qr else 0.0)
    ov = MarkOverride(assignment_id=assignment_id, previous_marks=prev, new_marks=new_marks, reason=reason,
                      overridden_by=user_id)
    db.add(ov)
    db.flush()
    en = db.get(Enrollment, a.enrollment_id)
    recompute_enrollment(db, en)
    return ov
