import uuid

from sqlalchemy.orm import Session

from ..models import Assignment, Enrollment, Examination, Question
from .randomization import PaperItem, generate_paper, new_seed, validate_exam_config


def load_pool_questions(db: Session, exam: Examination) -> dict:
    ids = {m.question_id for p in exam.pools for m in p.members}
    if not ids:
        return {}
    return {q.id: q for q in db.query(Question).filter(Question.id.in_(ids)).all()}


def validate_exam(db: Session, exam: Examination) -> list[str]:
    return validate_exam_config(exam, load_pool_questions(db, exam))


def ensure_paper(db: Session, exam: Examination, en: Enrollment, questions: dict | None = None) -> bool:
    """Generate and persist the student's paper once (idempotent). Returns True if generated now."""
    if en.seed_hex:
        return False
    questions = questions if questions is not None else load_pool_questions(db, exam)
    seed = new_seed()
    items: list[PaperItem] = generate_paper(exam, questions, seed)
    en.seed_hex = seed.hex()
    for pos, it in enumerate(items, start=1):
        db.add(Assignment(enrollment_id=en.id, position=pos, question_id=it.question.id, variant_id=it.variant_id,
                          marks=it.question.marks, option_order=it.option_order))
    return True


def regenerate_from_seed(exam: Examination, questions: dict, seed_hex: str) -> list[tuple[uuid.UUID, object]]:
    """Audit helper: reproduce the paper for a stored seed."""
    return [(i.question.id, i.variant_id) for i in generate_paper(exam, questions, bytes.fromhex(seed_hex))]
