"""Server-authoritative exam timing. The browser clock is never consulted."""
from datetime import UTC, datetime, timedelta

from ..models import BatchStatus, Enrollment, EnrollStatus, Examination, ExaminationBatch


def _aware(d: datetime | None) -> datetime | None:
    if d is not None and d.tzinfo is None:
        return d.replace(tzinfo=UTC)
    return d


def utcnow() -> datetime:
    return datetime.now(UTC)


def live_pause_seconds(batch: ExaminationBatch, at: datetime) -> int:
    if batch.status == BatchStatus.paused and batch.paused_at:
        return max(0, int((at - _aware(batch.paused_at)).total_seconds()))
    return 0


def batch_hard_end(batch: ExaminationBatch, exam: Examination) -> datetime:
    return (_aware(batch.end_at) + timedelta(minutes=exam.grace_minutes)
            + timedelta(seconds=batch.paused_total_seconds))


def effective_batch_status(batch: ExaminationBatch, exam: Examination, at: datetime | None = None) -> BatchStatus:
    """scheduled batches open automatically at start_at; active batches close at the hard end."""
    at = at or utcnow()
    st = batch.status
    if st in (BatchStatus.terminated, BatchStatus.paused, BatchStatus.ended):
        return st
    if st == BatchStatus.scheduled and at >= _aware(batch.start_at):
        st = BatchStatus.active
    if st == BatchStatus.active and at > batch_hard_end(batch, exam) + timedelta(seconds=live_pause_seconds(batch, at)):
        return BatchStatus.ended
    return st


def late_entry_cutoff(batch: ExaminationBatch, exam: Examination) -> datetime:
    return (_aware(batch.start_at) + timedelta(minutes=exam.late_entry_minutes)
            + timedelta(seconds=batch.paused_total_seconds))


def enrollment_deadline(en: Enrollment, batch: ExaminationBatch, exam: Examination,
                        at: datetime | None = None) -> datetime | None:
    """Individual deadline = min(start + duration + extra, hard end + extra), shifted by pauses."""
    if en.started_at is None:
        return None
    at = at or utcnow()
    live = live_pause_seconds(batch, at)
    own = (_aware(en.started_at) + timedelta(minutes=exam.duration_minutes)
           + timedelta(seconds=en.extra_time_seconds + en.pause_shift_seconds + live))
    cap = batch_hard_end(batch, exam) + timedelta(seconds=en.extra_time_seconds + live)
    return min(own, cap)


def enrollment_state(en: Enrollment, batch: ExaminationBatch, exam: Examination, at: datetime | None = None) -> str:
    """One of: not_open, open, in_progress, paused, expired, submitted, closed (never started & window over)."""
    at = at or utcnow()
    if en.status == EnrollStatus.submitted:
        return "submitted"
    if en.status == EnrollStatus.expired:
        return "expired"
    bs = effective_batch_status(batch, exam, at)
    if bs == BatchStatus.terminated:
        return "closed" if en.started_at is None else "expired"
    if en.started_at is None:
        if bs == BatchStatus.scheduled:
            return "not_open"
        if bs == BatchStatus.paused:
            return "paused"
        if bs == BatchStatus.ended or at > late_entry_cutoff(batch, exam) + timedelta(
                seconds=en.extra_time_seconds):
            return "closed"
        return "open"
    if bs == BatchStatus.paused:
        return "paused"
    dl = enrollment_deadline(en, batch, exam, at)
    if dl is not None and at > dl:
        return "expired"
    return "in_progress"
