"""SQLAlchemy models. Portable types so tests can run on SQLite while production uses PostgreSQL."""
import enum
import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.now(UTC)


def uid() -> uuid.UUID:
    return uuid.uuid4()


class Role(str, enum.Enum):
    admin = "admin"
    faculty = "faculty"
    student = "student"


class QType(str, enum.Enum):
    mcq = "mcq"
    multi_select = "multi_select"
    short_answer = "short_answer"
    coding = "coding"


class QStatus(str, enum.Enum):
    draft = "draft"
    approved = "approved"
    rejected = "rejected"


class ExamStatus(str, enum.Enum):
    draft = "draft"
    published = "published"   # schedule fixed; papers pre-generated
    cancelled = "cancelled"


class BatchStatus(str, enum.Enum):
    scheduled = "scheduled"
    active = "active"
    paused = "paused"
    terminated = "terminated"
    ended = "ended"


class EnrollStatus(str, enum.Enum):
    assigned = "assigned"
    started = "started"
    submitted = "submitted"
    expired = "expired"       # window closed without an explicit submit (auto-finalised)


def _dt():
    return DateTime(timezone=True)


class Institution(Base):
    __tablename__ = "institutions"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(_dt(), default=now)


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("institution_id", "code"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id"))
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))


class Semester(Base):
    __tablename__ = "semesters"
    __table_args__ = (UniqueConstraint("department_id", "academic_year", "number"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"))
    academic_year: Mapped[str] = mapped_column(String(9))  # e.g. 2026-27
    number: Mapped[int] = mapped_column(Integer)


class Subject(Base):
    __tablename__ = "subjects"
    __table_args__ = (UniqueConstraint("department_id", "code"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"))
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    semester_number: Mapped[int | None] = mapped_column(Integer)


class Laboratory(Base):
    __tablename__ = "laboratories"
    __table_args__ = (CheckConstraint("capacity > 0"), UniqueConstraint("institution_id", "name"))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id"))
    name: Mapped[str] = mapped_column(String(100))
    capacity: Mapped[int] = mapped_column(Integer)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id"))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False, length=20), index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(_dt())
    created_at: Mapped[datetime] = mapped_column(_dt(), default=now)


class Student(Base):
    __tablename__ = "students"
    __table_args__ = (UniqueConstraint("usn"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    usn: Mapped[str] = mapped_column(String(30))
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"), index=True)
    semester_number: Mapped[int] = mapped_column(Integer)
    section: Mapped[str | None] = mapped_column(String(10))
    user: Mapped[User] = relationship(lazy="joined")


class Faculty(Base):
    __tablename__ = "faculty"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"))
    user: Mapped[User] = relationship(lazy="joined")


class AuthSession(Base):
    """Refresh-token backed login session. Revoking it invalidates its access tokens."""
    __tablename__ = "auth_sessions"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(_dt())
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(_dt(), default=now)
    user_agent: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str | None] = mapped_column(String(64))


class PasswordReset(Base):
    __tablename__ = "password_resets"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(_dt())
    used: Mapped[bool] = mapped_column(Boolean, default=False)


# ---------------- questions ----------------
class UploadedDocument(Base):
    __tablename__ = "uploaded_documents"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    uploader_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    filename: Mapped[str] = mapped_column(String(300))
    mime: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(_dt(), default=now)


class AIExtractionJob(Base):
    __tablename__ = "ai_extraction_jobs"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("uploaded_documents.id"))
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    mode: Mapped[str] = mapped_column(String(20))  # reconstruct | generate
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    provider: Mapped[str | None] = mapped_column(String(40))
    error: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list | None] = mapped_column(JSON)
    ocr_used: Mapped[bool] = mapped_column(Boolean, default=False)
    locked_at: Mapped[datetime | None] = mapped_column(_dt())
    created_at: Mapped[datetime] = mapped_column(_dt(), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(_dt())


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (CheckConstraint("marks > 0"), Index("ix_questions_subject_status", "subject_id", "status"))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    qtype: Mapped[QType] = mapped_column(Enum(QType, native_enum=False, length=20))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    marks: Mapped[float] = mapped_column(Float)
    difficulty: Mapped[str] = mapped_column(String(10), default="medium")  # easy|medium|hard
    topic: Mapped[str] = mapped_column(String(100), default="general")
    status: Mapped[QStatus] = mapped_column(Enum(QStatus, native_enum=False, length=20), default=QStatus.draft)
    # evaluation: short_answer -> {"accepted": [...], "case_sensitive": bool}; coding -> {"languages": [...]}
    eval_spec: Mapped[dict | None] = mapped_column(JSON)
    starter_code: Mapped[dict | None] = mapped_column(JSON)  # {"c": "..."}
    attachments: Mapped[list | None] = mapped_column(JSON)
    # provenance of AI drafts
    source_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_extraction_jobs.id"))
    confidence: Mapped[float | None] = mapped_column(Float)
    extraction_notes: Mapped[list | None] = mapped_column(JSON)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(_dt())
    created_at: Mapped[datetime] = mapped_column(_dt(), default=now)
    updated_at: Mapped[datetime] = mapped_column(_dt(), default=now, onupdate=now)
    options: Mapped[list["QuestionOption"]] = relationship(
        cascade="all, delete-orphan", order_by="QuestionOption.position", lazy="selectin")
    variants: Mapped[list["QuestionVariant"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class QuestionOption(Base):
    __tablename__ = "question_options"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)


class QuestionVariant(Base):
    """Parameterised variant: {{name}} placeholders in title/description/starter are substituted from params."""
    __tablename__ = "question_variants"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(60))
    params: Mapped[dict] = mapped_column(JSON, default=dict)


class TestCase(Base):
    __tablename__ = "test_cases"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    variant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("question_variants.id", ondelete="CASCADE"))
    stdin: Mapped[str] = mapped_column(Text, default="")
    expected_stdout: Mapped[str] = mapped_column(Text, default="")
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=True)
    weight: Mapped[float] = mapped_column(Float, default=1.0)


class QuestionPool(Base):
    """A pool within an exam. Each student gets `pick_count` questions from it, stratified by `quota`."""
    __tablename__ = "question_pools"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    examination_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("examinations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    position: Mapped[int] = mapped_column(Integer, default=0)
    pick_count: Mapped[int] = mapped_column(Integer)
    # optional difficulty quota e.g. {"easy": 1, "medium": 1}; must sum to pick_count
    quota: Mapped[dict | None] = mapped_column(JSON)
    members: Mapped[list["PoolQuestion"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class PoolQuestion(Base):
    __tablename__ = "pool_questions"
    pool_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("question_pools.id", ondelete="CASCADE"), primary_key=True)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id"), primary_key=True)


# ---------------- examinations ----------------
class Examination(Base):
    __tablename__ = "examinations"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    title: Mapped[str] = mapped_column(String(300))
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"))
    semester_number: Mapped[int] = mapped_column(Integer)
    faculty_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("faculty.id"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[ExamStatus] = mapped_column(Enum(ExamStatus, native_enum=False, length=20), default=ExamStatus.draft)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    late_entry_minutes: Mapped[int] = mapped_column(Integer, default=10)
    grace_minutes: Mapped[int] = mapped_column(Integer, default=0)  # added to batch window end
    instructions: Mapped[str] = mapped_column(Text, default="")
    shuffle_questions: Mapped[bool] = mapped_column(Boolean, default=True)
    shuffle_options: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_back_navigation: Mapped[bool] = mapped_column(Boolean, default=True)
    track_focus_events: Mapped[bool] = mapped_column(Boolean, default=False)  # optional, disclosed monitoring
    results_released: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(_dt(), default=now)
    pools: Mapped[list[QuestionPool]] = relationship(
        order_by="QuestionPool.position", lazy="selectin", cascade="all, delete-orphan")


class ExaminationBatch(Base):
    """A scheduled sitting of an exam in one lab (the 'examination session')."""
    __tablename__ = "examination_batches"
    __table_args__ = (CheckConstraint("end_at > start_at"), CheckConstraint("capacity > 0"),
                      Index("ix_batch_lab_time", "laboratory_id", "start_at", "end_at"))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    examination_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("examinations.id", ondelete="CASCADE"), index=True)
    laboratory_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("laboratories.id"))
    name: Mapped[str] = mapped_column(String(60))
    start_at: Mapped[datetime] = mapped_column(_dt())
    end_at: Mapped[datetime] = mapped_column(_dt())
    capacity: Mapped[int] = mapped_column(Integer)
    status: Mapped[BatchStatus] = mapped_column(Enum(BatchStatus, native_enum=False, length=20),
                                                default=BatchStatus.scheduled, index=True)
    paused_at: Mapped[datetime | None] = mapped_column(_dt())
    paused_total_seconds: Mapped[int] = mapped_column(Integer, default=0)
    terminated_at: Mapped[datetime | None] = mapped_column(_dt())


class Enrollment(Base):
    __tablename__ = "examination_enrollments"
    __table_args__ = (UniqueConstraint("examination_id", "student_id"),
                      UniqueConstraint("batch_id", "student_id"))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    examination_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("examinations.id", ondelete="CASCADE"), index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("examination_batches.id"), index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), index=True)
    status: Mapped[EnrollStatus] = mapped_column(Enum(EnrollStatus, native_enum=False, length=20),
                                                 default=EnrollStatus.assigned)
    seed_hex: Mapped[str | None] = mapped_column(String(64))  # per-student random seed (audit)
    seat_no: Mapped[int | None] = mapped_column(Integer)
    extra_time_seconds: Mapped[int] = mapped_column(Integer, default=0)
    pause_shift_seconds: Mapped[int] = mapped_column(Integer, default=0)  # pauses that occurred after start
    started_at: Mapped[datetime | None] = mapped_column(_dt())
    submitted_at: Mapped[datetime | None] = mapped_column(_dt())
    submit_receipt: Mapped[str | None] = mapped_column(String(64))
    last_seen_at: Mapped[datetime | None] = mapped_column(_dt())


class Assignment(Base):
    """student_question_assignments: the student's personal paper, fixed before the exam starts."""
    __tablename__ = "student_question_assignments"
    __table_args__ = (UniqueConstraint("enrollment_id", "position"), UniqueConstraint("enrollment_id", "question_id"))
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("examination_enrollments.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id"))
    variant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("question_variants.id"))
    marks: Mapped[float] = mapped_column(Float)
    option_order: Mapped[list | None] = mapped_column(JSON)  # list of option ids in display order
    visited: Mapped[bool] = mapped_column(Boolean, default=False)
    marked_for_review: Mapped[bool] = mapped_column(Boolean, default=False)


class StudentAnswer(Base):
    """Versioned, append-only answers. Latest = highest client_rev."""
    __tablename__ = "student_answers"
    __table_args__ = (UniqueConstraint("assignment_id", "client_rev"),)
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    assignment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("student_question_assignments.id", ondelete="CASCADE"), index=True)
    client_rev: Mapped[int] = mapped_column(Integer)
    answer: Mapped[dict] = mapped_column(JSON)  # {selected:[optionIds]} | {text} | {code, language}
    saved_at: Mapped[datetime] = mapped_column(_dt(), default=now)


class CodeSubmission(Base):
    __tablename__ = "code_submissions"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    assignment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("student_question_assignments.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # run | submit
    language: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(Text)
    stdin: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|done|error
    compile_ok: Mapped[bool | None] = mapped_column(Boolean)
    compile_output: Mapped[str | None] = mapped_column(Text)
    run_stdout: Mapped[str | None] = mapped_column(Text)  # only for kind=run (student's own stdin)
    run_stderr: Mapped[str | None] = mapped_column(Text)
    passed: Mapped[int | None] = mapped_column(Integer)
    total: Mapped[int | None] = mapped_column(Integer)
    score_fraction: Mapped[float | None] = mapped_column(Float)
    case_results: Mapped[list | None] = mapped_column(JSON)  # [{index, verdict}] -- never inputs/outputs of hidden cases
    created_at: Mapped[datetime] = mapped_column(_dt(), default=now, index=True)


class ExecutionJob(Base):
    __tablename__ = "execution_jobs"
    __table_args__ = (Index("ix_execjob_status_created", "status", "created_at"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    submission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("code_submissions.id", ondelete="CASCADE"), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_at: Mapped[datetime | None] = mapped_column(_dt())
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(_dt(), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(_dt())


class QuestionResult(Base):
    __tablename__ = "question_results"
    assignment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("student_question_assignments.id", ondelete="CASCADE"), primary_key=True)
    auto_marks: Mapped[float] = mapped_column(Float)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    detail: Mapped[dict | None] = mapped_column(JSON)  # how marks were derived
    computed_at: Mapped[datetime] = mapped_column(_dt(), default=now)


class MarkOverride(Base):
    __tablename__ = "mark_overrides"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    assignment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("student_question_assignments.id", ondelete="CASCADE"), index=True)
    previous_marks: Mapped[float] = mapped_column(Float)
    new_marks: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(Text)
    overridden_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(_dt(), default=now)


class ExaminationResult(Base):
    __tablename__ = "examination_results"
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("examination_enrollments.id", ondelete="CASCADE"), primary_key=True)
    auto_total: Mapped[float] = mapped_column(Float)
    final_total: Mapped[float] = mapped_column(Float)
    max_total: Mapped[float] = mapped_column(Float)
    finalized_at: Mapped[datetime] = mapped_column(_dt(), default=now)


class ExaminationEvent(Base):
    """Essential exam audit trail (always on)."""
    __tablename__ = "examination_events"
    __table_args__ = (Index("ix_events_exam_time", "examination_id", "created_at"),)
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    examination_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("examinations.id", ondelete="CASCADE"))
    enrollment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("examination_enrollments.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(40), index=True)
    payload: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(_dt(), default=now)


class AuditLog(Base):
    """Administrative actions."""
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict | None] = mapped_column(JSON)
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(_dt(), default=now, index=True)
