"""Execution worker: claims queued jobs from the DB (SKIP LOCKED), runs student code in a sandbox backend.
Run separately from the API:  python -m app.workers.exec_worker
Also performs periodic housekeeping: requeue stale jobs and finalise expired exam enrollments."""
import logging
import signal
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from ..config import get_settings
from ..db import SessionLocal
from ..models import Assignment, CodeSubmission, Enrollment, EnrollStatus, Examination, ExaminationBatch, ExecutionJob, TestCase
from ..services.execution import ExecutionUnavailable, get_backend, normalize, reap_orphans
from ..services.grading import finalize_enrollment, recompute_enrollment
from ..services.timing import enrollment_state

log = logging.getLogger("orqo.exec")
STOP = False
MAX_ATTEMPTS = 3


def claim_job(db):
    stmt = (select(ExecutionJob).where(ExecutionJob.status == "queued").order_by(ExecutionJob.created_at).limit(1))
    if db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    job = db.scalars(stmt).first()
    if not job:
        return None
    job.status, job.locked_at, job.attempts = "running", datetime.now(UTC), job.attempts + 1
    sub = db.get(CodeSubmission, job.submission_id)
    sub.status = "running"
    db.commit()
    return job


def _cases_for(db, a: Assignment, kind: str):
    q = (db.query(TestCase).filter(TestCase.question_id == a.question_id)
         .filter((TestCase.variant_id == a.variant_id) | (TestCase.variant_id.is_(None))))
    if kind == "run":
        q = q.filter(TestCase.is_hidden.is_(False))
    return sorted(q.all(), key=lambda t: str(t.id))


def process_job(db, job: ExecutionJob, backend=None) -> None:
    sub = db.get(CodeSubmission, job.submission_id)
    a = db.get(Assignment, sub.assignment_id)
    cases = _cases_for(db, a, sub.kind)
    stdins = [c.stdin for c in cases]
    custom = sub.kind == "run" and (sub.stdin or "") != ""
    if sub.kind == "run" and (custom or not cases):
        stdins = [sub.stdin or ""] + stdins
    backend = backend or get_backend()
    res = backend.run(sub.language, sub.source, stdins)
    sub.compile_ok, sub.compile_output = res.compile_ok, res.compile_output
    if not res.compile_ok:
        sub.passed, sub.total, sub.score_fraction, sub.case_results = 0, len(cases), 0.0, []
        sub.status = "done"
        return
    outcomes = list(res.cases)
    if sub.kind == "run" and (custom or not cases):
        first = outcomes.pop(0)
        sub.run_stdout, sub.run_stderr = first.stdout, first.stderr
        if first.verdict != "ok":
            sub.run_stderr = (first.stderr or "") + f"\n[{first.verdict.replace('_', ' ')}]"
    results, got, tot = [], 0.0, 0.0
    for i, (c, o) in enumerate(zip(cases, outcomes, strict=False), start=1):
        ok = o.verdict == "ok" and normalize(o.stdout) == normalize(c.expected_stdout)
        verdict = "passed" if ok else ("wrong_answer" if o.verdict == "ok" else o.verdict)
        tot += c.weight
        got += c.weight if ok else 0
        r = {"index": i, "verdict": verdict, "hidden": c.is_hidden}
        if not c.is_hidden:   # only sample cases may expose inputs/outputs
            r.update(stdin=c.stdin, expected=c.expected_stdout, actual=o.stdout[:4000], stderr=o.stderr[:1000])
        results.append(r)
    sub.case_results = results
    sub.passed = sum(1 for r in results if r["verdict"] == "passed")
    sub.total = len(results)
    sub.score_fraction = (got / tot) if tot else 0.0
    sub.status = "done"


def run_one(db) -> bool:
    job = claim_job(db)
    if not job:
        return False
    try:
        process_job(db, job)
        job.status, job.finished_at = "done", datetime.now(UTC)
    except ExecutionUnavailable as e:
        log.error("execution backend unavailable: %s", e)
        sub = db.get(CodeSubmission, job.submission_id)
        if job.attempts >= MAX_ATTEMPTS:
            job.status, job.error = "failed", str(e)[:500]
            sub.status, sub.run_stderr = "error", "Code execution service is unavailable. Your code is saved; try again."
        else:
            job.status = "queued"
            sub.status = "queued"
    except Exception as e:  # never kill the worker; mark job failed visibly
        log.exception("job failed")
        sub = db.get(CodeSubmission, job.submission_id)
        job.status, job.error = "failed", str(e)[:500]
        sub.status, sub.run_stderr = "error", "Internal evaluation error. A faculty member will review this submission."
    db.commit()
    sub = db.get(CodeSubmission, job.submission_id)
    if sub.kind == "submit" and sub.status in ("done", "error"):
        a = db.get(Assignment, sub.assignment_id)
        en = db.get(Enrollment, a.enrollment_id)
        if en.status in (EnrollStatus.submitted, EnrollStatus.expired):
            recompute_enrollment(db, en)
            db.commit()
    return True


def housekeeping(db) -> None:
    s = get_settings()
    if s.exec_backend == "docker":
        reap_orphans()
    stale = datetime.now(UTC) - timedelta(seconds=max(120, int(s.exec_time_limit_s) * 40))
    for job in db.query(ExecutionJob).filter(ExecutionJob.status == "running", ExecutionJob.locked_at < stale).all():
        job.status = "queued" if job.attempts < MAX_ATTEMPTS else "failed"
        sub = db.get(CodeSubmission, job.submission_id)
        sub.status = "queued" if job.status == "queued" else "error"
    # auto-finalise enrollments whose deadline passed (students who closed the tab)
    started = db.query(Enrollment).filter(Enrollment.status == EnrollStatus.started).all()
    for en in started:
        b = db.get(ExaminationBatch, en.batch_id)
        e = db.get(Examination, en.examination_id)
        if enrollment_state(en, b, e) == "expired":
            finalize_enrollment(db, en, EnrollStatus.expired, "deadline_passed")
    # finalised enrollments with coding grading still pending
    from ..models import ExaminationResult
    for en in (db.query(Enrollment).outerjoin(ExaminationResult, ExaminationResult.enrollment_id == Enrollment.id)
               .filter(Enrollment.status.in_([EnrollStatus.submitted, EnrollStatus.expired]),
                       ExaminationResult.enrollment_id.is_(None)).limit(200).all()):
        recompute_enrollment(db, en)
    db.commit()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    signal.signal(signal.SIGTERM, lambda *_: globals().update(STOP=True))
    signal.signal(signal.SIGINT, lambda *_: globals().update(STOP=True))
    last_hk = 0.0
    try:  # reap sandbox containers orphaned by a previous worker crash
        import subprocess
        ids = subprocess.run(["docker", "ps", "-aq", "--filter", "name=orqo-run-"], capture_output=True, text=True).stdout.split()
        if ids:
            subprocess.run(["docker", "rm", "-f", *ids], capture_output=True)
    except Exception:
        log.warning("could not reap orphan containers")
    log.info("exec worker started (backend=%s)", get_settings().exec_backend)
    while not STOP:
        db = SessionLocal()
        try:
            if time.time() - last_hk > 10:
                housekeeping(db)
                last_hk = time.time()
            busy = run_one(db)
        except Exception:
            log.exception("worker loop error")
            db.rollback()
            busy = False
        finally:
            db.close()
        if not busy:
            time.sleep(0.5)


if __name__ == "__main__":
    main()
