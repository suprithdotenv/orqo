"""Batch planning and conflict detection."""
import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import BatchStatus, Enrollment, Examination, ExaminationBatch, ExamStatus, Laboratory, Student
from .timing import _aware, batch_hard_end


@dataclass
class PlannedBatch:
    name: str
    laboratory_id: uuid.UUID
    start_at: datetime
    end_at: datetime
    capacity: int
    student_ids: list[uuid.UUID] = field(default_factory=list)


def window_minutes(exam: Examination) -> int:
    """A batch window must fit the latest permitted entrant to finish: late entry + duration."""
    return exam.late_entry_minutes + exam.duration_minutes


def split_even(n: int, max_size: int) -> list[int]:
    """Balanced batch sizes: 250 students / cap 100 -> [84, 83, 83], not [100, 100, 50]."""
    if n <= 0:
        return []
    k = math.ceil(n / max_size)
    base, extra = divmod(n, k)
    return [base + (1 if i < extra else 0) for i in range(k)]


def plan_batches(exam: Examination, labs: list[Laboratory], student_ids: list[uuid.UUID], first_start: datetime,
                 gap_minutes: int = 15, batch_size: int | None = None) -> list[PlannedBatch]:
    """Distribute students across labs in parallel then across time slots.
    Example: 300 students, one lab of 100 -> 3 batches of 100 in consecutive slots."""
    if not labs:
        raise ValueError("At least one laboratory is required")
    cap = min(l.capacity for l in labs)
    size_cap = min(batch_size, cap) if batch_size else cap
    sizes = split_even(len(student_ids), size_cap)
    win = window_minutes(exam)
    out: list[PlannedBatch] = []
    idx = 0
    for i, sz in enumerate(sizes):
        lab = labs[i % len(labs)]
        slot = i // len(labs)
        start = first_start + timedelta(minutes=slot * (win + gap_minutes))
        pb = PlannedBatch(name=f"Batch {i + 1}", laboratory_id=lab.id, start_at=start,
                          end_at=start + timedelta(minutes=win), capacity=lab.capacity,
                          student_ids=student_ids[idx: idx + sz])
        idx += sz
        out.append(pb)
    return out


def overlaps(a_start, a_end, b_start, b_end) -> bool:
    return _aware(a_start) < _aware(b_end) and _aware(b_start) < _aware(a_end)


def lab_conflicts(db: Session, lab_id, start, end, exclude_batch_id=None, exclude_exam_id=None) -> list[dict]:
    q = (db.query(ExaminationBatch, Examination)
         .join(Examination, ExaminationBatch.examination_id == Examination.id)
         .filter(ExaminationBatch.laboratory_id == lab_id, Examination.status != ExamStatus.cancelled,
                 ExaminationBatch.status.notin_([BatchStatus.terminated]))
         .filter(ExaminationBatch.start_at < end + timedelta(days=0), ExaminationBatch.end_at > start))
    out = []
    for b, e in q.all():
        if exclude_batch_id and b.id == exclude_batch_id:
            continue
        if exclude_exam_id and e.id == exclude_exam_id:
            # same exam's own batches may not overlap each other in the same lab either
            pass
        # use the hard end (grace + pauses) for the existing booking
        if overlaps(start, end, b.start_at, batch_hard_end(b, e)):
            out.append({"type": "lab", "batch_id": b.id, "examination": e.title, "start_at": b.start_at,
                        "end_at": b.end_at})
    return out


def student_conflicts(db: Session, student_ids: list, start, end, exclude_batch_id=None) -> list[dict]:
    if not student_ids:
        return []
    rows = (db.query(Enrollment, ExaminationBatch, Examination, Student)
            .join(ExaminationBatch, Enrollment.batch_id == ExaminationBatch.id)
            .join(Examination, Examination.id == Enrollment.examination_id)
            .join(Student, Student.id == Enrollment.student_id)
            .filter(Enrollment.student_id.in_(student_ids), Examination.status != ExamStatus.cancelled,
                    ExaminationBatch.status != BatchStatus.terminated)
            .all())
    out = []
    for en, b, e, st in rows:
        if exclude_batch_id and b.id == exclude_batch_id:
            continue
        if overlaps(start, end, b.start_at, batch_hard_end(b, e)):
            out.append({"type": "student", "student_id": st.id, "usn": st.usn, "examination": e.title,
                        "start_at": b.start_at, "end_at": b.end_at})
    return out


def internal_overlaps(batches: list[PlannedBatch]) -> list[dict]:
    out = []
    for i, a in enumerate(batches):
        for b in batches[i + 1:]:
            if a.laboratory_id == b.laboratory_id and overlaps(a.start_at, a.end_at, b.start_at, b.end_at):
                out.append({"type": "lab", "detail": f"{a.name} overlaps {b.name} in the same lab"})
    return out


def eligible_student_ids(db: Session, exam: Examination) -> list[uuid.UUID]:
    already = select(Enrollment.student_id).where(Enrollment.examination_id == exam.id)
    rows = db.scalars(select(Student.id).where(Student.department_id == exam.department_id,
                                               Student.semester_number == exam.semester_number,
                                               Student.id.notin_(already)).order_by(Student.usn)).all()
    return list(rows)
