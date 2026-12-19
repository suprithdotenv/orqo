"""Object-level authorization helpers. Every lookup is scoped to the caller's institution."""
import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import Department, Examination, ExaminationBatch, Faculty, Laboratory, Question, Role, Subject, User


def _nf(what: str):
    return HTTPException(404, f"{what} not found")


def dept_for(db: Session, user: User, dept_id: uuid.UUID) -> Department:
    d = db.get(Department, dept_id)
    if not d or d.institution_id != user.institution_id:
        raise _nf("Department")
    return d


def subject_for(db: Session, user: User, subject_id: uuid.UUID) -> Subject:
    s = db.get(Subject, subject_id)
    if not s or dept_for_or_none(db, user, s.department_id) is None:
        raise _nf("Subject")
    return s


def dept_for_or_none(db: Session, user: User, dept_id) -> Department | None:
    d = db.get(Department, dept_id)
    return d if d and d.institution_id == user.institution_id else None


def lab_for(db: Session, user: User, lab_id: uuid.UUID) -> Laboratory:
    lab = db.get(Laboratory, lab_id)
    if not lab or lab.institution_id != user.institution_id:
        raise _nf("Laboratory")
    return lab


def question_for(db: Session, user: User, qid: uuid.UUID, write: bool = False) -> Question:
    q = db.get(Question, qid)
    if not q or subject_for_or_none(db, user, q.subject_id) is None:
        raise _nf("Question")
    if write and user.role == Role.faculty and q.created_by != user.id:
        raise HTTPException(403, "Only the author or an admin can modify this question")
    return q


def subject_for_or_none(db, user, sid):
    s = db.get(Subject, sid)
    return s if s and dept_for_or_none(db, user, s.department_id) else None


def exam_for(db: Session, user: User, exam_id: uuid.UUID, write: bool = False) -> Examination:
    e = db.get(Examination, exam_id)
    if not e or dept_for_or_none(db, user, e.department_id) is None:
        raise _nf("Examination")
    if user.role == Role.faculty:
        fac = db.query(Faculty).filter(Faculty.user_id == user.id).one_or_none()
        mine = fac is not None and (e.faculty_id == fac.id or e.created_by == user.id)
        if write and not mine:
            raise HTTPException(403, "Not your examination")
        if not write and not mine and fac is not None and fac.department_id != e.department_id:
            raise _nf("Examination")
    return e


def batch_for(db: Session, user: User, batch_id: uuid.UUID) -> tuple[ExaminationBatch, Examination]:
    b = db.get(ExaminationBatch, batch_id)
    if not b:
        raise _nf("Batch")
    return b, exam_for(db, user, b.examination_id)
