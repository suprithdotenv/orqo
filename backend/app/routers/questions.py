import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from ..access import question_for, subject_for
from ..db import get_db
from ..deps import staff
from ..models import (
    Examination,
    ExamStatus,
    PoolQuestion,
    QStatus,
    QType,
    Question,
    QuestionOption,
    QuestionPool,
    QuestionVariant,
    TestCase,
    User,
)
from ..services.audit import audit

router = APIRouter(prefix="/questions", tags=["questions"])
LANGS = {"c", "cpp", "python", "java"}
PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")


class OptionIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    is_correct: bool = False


class TestCaseIn(BaseModel):
    stdin: str = Field(default="", max_length=100_000)
    expected_stdout: str = Field(default="", max_length=100_000)
    is_hidden: bool = True
    weight: float = Field(default=1.0, gt=0, le=100)
    variant_label: str | None = None  # bind to a variant; None = shared


class VariantIn(BaseModel):
    label: str = Field(min_length=1, max_length=60)
    params: dict[str, str | int | float] = {}


class QuestionIn(BaseModel):
    subject_id: uuid.UUID
    qtype: QType
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=20_000)
    marks: float = Field(gt=0, le=1000)
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    topic: str = Field(default="general", min_length=1, max_length=100)
    options: list[OptionIn] = []
    accepted_answers: list[str] = []   # short_answer
    case_sensitive: bool = False
    starter_code: dict[str, str] | None = None
    languages: list[str] = ["c", "cpp", "python", "java"]
    test_cases: list[TestCaseIn] = []
    variants: list[VariantIn] = []

    @model_validator(mode="after")
    def _check(self):
        if self.qtype in (QType.mcq, QType.multi_select):
            if len(self.options) < 2:
                raise ValueError("MCQ needs at least 2 options")
        if self.qtype == QType.coding:
            bad = set(self.languages) - LANGS
            if bad or not self.languages:
                raise ValueError(f"unsupported languages: {sorted(bad)}")
        labels = [v.label for v in self.variants]
        if len(labels) != len(set(labels)):
            raise ValueError("duplicate variant labels")
        for t in self.test_cases:
            if t.variant_label and t.variant_label not in labels:
                raise ValueError(f"test case refers to unknown variant '{t.variant_label}'")
        return self


def _validate_for_approval(q: Question, db: Session) -> list[str]:
    errs = []
    if q.qtype == QType.mcq and sum(o.is_correct for o in q.options) != 1:
        errs.append("MCQ must have exactly one correct option")
    if q.qtype == QType.multi_select and sum(o.is_correct for o in q.options) < 1:
        errs.append("Multiple-select needs at least one correct option")
    if q.qtype in (QType.mcq, QType.multi_select) and len(q.options) < 2:
        errs.append("Needs at least 2 options")
    if q.qtype == QType.short_answer and not (q.eval_spec or {}).get("accepted"):
        errs.append("Short answer has no accepted answers; it would always need manual marking")
    if q.qtype == QType.coding:
        cases = db.query(TestCase).filter(TestCase.question_id == q.id).count()
        if cases == 0:
            errs.append("Coding question needs at least one test case")
    if q.variants:
        used = set(PLACEHOLDER.findall((q.title or "") + (q.description or "")))
        for v in q.variants:
            miss = used - set(v.params)
            if miss:
                errs.append(f"Variant '{v.label}' missing parameters: {sorted(miss)}")
    return errs


def _apply(q: Question, body: QuestionIn, db: Session) -> None:
    q.subject_id, q.qtype, q.title, q.description = body.subject_id, body.qtype, body.title, body.description
    q.marks, q.difficulty, q.topic = body.marks, body.difficulty, body.topic
    q.starter_code = body.starter_code
    q.eval_spec = None
    if body.qtype == QType.short_answer:
        q.eval_spec = {"accepted": [a for a in body.accepted_answers if a.strip()], "case_sensitive": body.case_sensitive}
    if body.qtype == QType.coding:
        q.eval_spec = {"languages": body.languages}
    q.options.clear()
    for i, o in enumerate(body.options if body.qtype in (QType.mcq, QType.multi_select) else []):
        q.options.append(QuestionOption(position=i, text=o.text, is_correct=o.is_correct))
    q.variants.clear()
    db.flush()
    by_label = {}
    for v in body.variants:
        qv = QuestionVariant(label=v.label, params={k: str(x) for k, x in v.params.items()})
        q.variants.append(qv)
        by_label[v.label] = qv
    db.flush()
    db.query(TestCase).filter(TestCase.question_id == q.id).delete()
    if body.qtype == QType.coding:
        for t in body.test_cases:
            db.add(TestCase(question_id=q.id, variant_id=by_label[t.variant_label].id if t.variant_label else None,
                            stdin=t.stdin, expected_stdout=t.expected_stdout, is_hidden=t.is_hidden, weight=t.weight))


def render_q(q: Question, db: Session, include_key: bool = True) -> dict:
    cases = []
    if q.qtype == QType.coding and include_key:
        for t in db.query(TestCase).filter(TestCase.question_id == q.id).all():
            cases.append({"id": t.id, "stdin": t.stdin, "expected_stdout": t.expected_stdout, "is_hidden": t.is_hidden,
                          "weight": t.weight, "variant_id": t.variant_id})
    return {"id": q.id, "subject_id": q.subject_id, "qtype": q.qtype.value, "title": q.title,
            "description": q.description, "marks": q.marks, "difficulty": q.difficulty, "topic": q.topic,
            "status": q.status.value, "eval_spec": q.eval_spec, "starter_code": q.starter_code,
            "confidence": q.confidence, "extraction_notes": q.extraction_notes, "source_job_id": q.source_job_id,
            "options": [{"id": o.id, "text": o.text, "is_correct": o.is_correct} for o in q.options],
            "variants": [{"id": v.id, "label": v.label, "params": v.params} for v in q.variants],
            "test_cases": cases, "created_by": q.created_by}


@router.post("", status_code=201)
def create_question(body: QuestionIn, request: Request, user: User = Depends(staff), db: Session = Depends(get_db)):
    subject_for(db, user, body.subject_id)
    q = Question(created_by=user.id, subject_id=body.subject_id, qtype=body.qtype, title=body.title, marks=body.marks)
    db.add(q)
    db.flush()
    _apply(q, body, db)
    audit(db, user.id, "question_created", "question", q.id, request=request)
    db.commit()
    return render_q(q, db)


@router.get("")
def list_questions(subject_id: uuid.UUID | None = None, status: QStatus | None = None, qtype: QType | None = None,
                   topic: str | None = None, limit: int = Query(100, le=500), offset: int = 0,
                   user: User = Depends(staff), db: Session = Depends(get_db)):
    from ..models import Department, Subject
    qs = (db.query(Question).join(Subject, Question.subject_id == Subject.id)
          .join(Department, Subject.department_id == Department.id)
          .filter(Department.institution_id == user.institution_id))
    if subject_id:
        qs = qs.filter(Question.subject_id == subject_id)
    if status:
        qs = qs.filter(Question.status == status)
    if qtype:
        qs = qs.filter(Question.qtype == qtype)
    if topic:
        qs = qs.filter(Question.topic == topic)
    total = qs.count()
    rows = qs.order_by(Question.created_at.desc()).offset(offset).limit(limit).all()
    return {"total": total, "items": [render_q(q, db, include_key=False) for q in rows]}


@router.get("/{qid}")
def get_question(qid: uuid.UUID, user: User = Depends(staff), db: Session = Depends(get_db)):
    return render_q(question_for(db, user, qid), db)


@router.put("/{qid}")
def update_question(qid: uuid.UUID, body: QuestionIn, request: Request, user: User = Depends(staff),
                    db: Session = Depends(get_db)):
    q = question_for(db, user, qid, write=True)
    in_published = (db.query(PoolQuestion).join(QuestionPool, PoolQuestion.pool_id == QuestionPool.id)
                    .join(Examination, QuestionPool.examination_id == Examination.id)
                    .filter(PoolQuestion.question_id == qid, Examination.status == ExamStatus.published).first())
    if in_published:
        raise HTTPException(409, "Question is used by a published examination and cannot be edited")
    subject_for(db, user, body.subject_id)
    _apply(q, body, db)
    if q.status == QStatus.approved:   # edits invalidate approval
        q.status, q.approved_by, q.approved_at = QStatus.draft, None, None
    audit(db, user.id, "question_updated", "question", q.id, request=request)
    db.commit()
    return render_q(q, db)


class ReviewIn(BaseModel):
    action: str = Field(pattern="^(approve|reject|reopen)$")


@router.post("/{qid}/review")
def review_question(qid: uuid.UUID, body: ReviewIn, request: Request, user: User = Depends(staff),
                    db: Session = Depends(get_db)):
    q = question_for(db, user, qid, write=True)
    if body.action == "approve":
        errs = _validate_for_approval(q, db)
        if errs:
            raise HTTPException(422, {"message": "Cannot approve", "problems": errs})
        q.status, q.approved_by, q.approved_at = QStatus.approved, user.id, datetime.now(UTC)
    elif body.action == "reject":
        q.status = QStatus.rejected
    else:
        q.status, q.approved_by, q.approved_at = QStatus.draft, None, None
    audit(db, user.id, f"question_{body.action}", "question", q.id, request=request)
    db.commit()
    return render_q(q, db)


@router.delete("/{qid}", status_code=204)
def delete_question(qid: uuid.UUID, request: Request, user: User = Depends(staff), db: Session = Depends(get_db)):
    from ..models import Assignment
    q = question_for(db, user, qid, write=True)
    if db.query(Assignment).filter(Assignment.question_id == qid).first() or \
            db.query(PoolQuestion).filter(PoolQuestion.question_id == qid).first():
        raise HTTPException(409, "Question is referenced by an examination; reject it instead")
    audit(db, user.id, "question_deleted", "question", q.id, request=request)
    db.delete(q)
    db.commit()
