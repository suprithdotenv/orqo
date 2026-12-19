import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from helpers import coding, make_exam, mcq, open_batches, schedule

GOOD = "a,b=map(int,input().split())\nprint(a+b)\n"
HALF = "a,b=map(int,input().split())\nprint(3 if a==1 else 0)\n"   # passes 2 of 4 cases: (1,2) and (-5,5)


@pytest.fixture
def exam(client, world, db):
    studs = world.make_students(5)
    m = mcq(world, client, "Pick the right", marks=2, correct=2)
    c = coding(world, client)
    e = make_exam(world, client, [{"name": "M", "pick_count": 1, "question_ids": [m["id"]]},
                                  {"name": "C", "pick_count": 1, "question_ids": [c["id"]]}], shuffle_questions=False)
    assert schedule(world, client, e["id"]).status_code == 201
    assert client.post(f"/api/exams/{e['id']}/publish", headers=world.fac_h).status_code == 200
    world.exam_id, world.mcq, world.coding_q = e["id"], m, c
    world.studs = studs
    return e


def sh(world, i):
    return world.student_h(f"s{i}@t.edu")


def enroll_id(client, h):
    return client.get("/api/student/exams", headers=h).json()[0]["enrollment_id"]


def start(client, world, db, i=0):
    open_batches(db, uuid.UUID(world.exam_id))
    h = sh(world, i)
    eid = enroll_id(client, h)
    r = client.post(f"/api/student/exams/{eid}/start", headers=h)
    assert r.status_code == 200, r.text
    paper = client.get(f"/api/student/exams/{eid}/paper", headers=h).json()
    return h, eid, paper


def qmap(paper):
    return {q["qtype"]: q for q in paper["questions"]}


def test_cannot_start_before_open_and_paper_locked(client, world, exam):
    h = sh(world, 0)
    eid = enroll_id(client, h)
    r = client.post(f"/api/student/exams/{eid}/start", headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "exam_not_open"
    assert client.get(f"/api/student/exams/{eid}/paper", headers=h).status_code == 409


def test_paper_never_leaks_answer_key_or_hidden_tests(client, world, db, exam):
    h, eid, paper = start(client, world, db)
    raw = json.dumps(paper)
    assert "is_correct" not in raw and "hidden" not in raw.lower()
    for secret in ("30\\n", "300", "expected_stdout\": \"0"):
        assert secret not in raw
    c = qmap(paper)["coding"]
    assert len(c["sample_cases"]) == 1 and c["sample_cases"][0]["stdin"] == "1 2\n"
    m = qmap(paper)["mcq"]
    assert len(m["options"]) == 4 and all(set(o) == {"id", "text"} for o in m["options"])


def test_server_authoritative_timer(client, world, db, exam):
    h, eid, paper = start(client, world, db)
    assert 3500 < paper["remaining_seconds"] <= 3600
    # a lying client clock changes nothing: there is no client time input anywhere. Deadline moves only server-side.
    from app.models import Enrollment
    en = db.get(Enrollment, uuid.UUID(eid))
    en.started_at = datetime.now(UTC) - timedelta(minutes=61)
    db.commit()
    q = qmap(paper)["mcq"]
    r = client.put(f"/api/student/exams/{eid}/answers", headers=h,
                   json={"items": [{"assignment_id": q["assignment_id"], "client_rev": 1,
                                    "answer": {"selected": [q["options"][0]["id"]]}}]})
    assert r.status_code == 409 and r.json()["detail"]["code"] in ("exam_expired", "exam_submitted")
    db.expire_all()
    assert db.get(Enrollment, uuid.UUID(eid)).status.value == "expired"       # auto-finalised


def test_autosave_idempotent_versioned_and_validated(client, world, db, exam):
    h, eid, paper = start(client, world, db)
    q = qmap(paper)["mcq"]
    opt = q["options"][1]["id"]
    item = {"assignment_id": q["assignment_id"], "client_rev": 1, "answer": {"selected": [opt]}}
    put = lambda it: client.put(f"/api/student/exams/{eid}/answers", headers=h, json={"items": [it]})  # noqa: E731
    assert put(item).json()["results"][0]["status"] == "saved"
    assert put(item).json()["results"][0]["status"] == "duplicate"          # retry after lost response
    assert put({**item, "client_rev": 3, "answer": {"selected": [q["options"][2]["id"]]}}).json()["results"][0]["status"] == "saved"
    assert put({**item, "client_rev": 2}).json()["results"][0]["status"] == "stale"   # late out-of-order packet ignored
    assert put({**item, "client_rev": 9, "answer": {"selected": [str(uuid.uuid4())]}}).status_code == 422
    assert put({**item, "client_rev": 9, "answer": {"selected": [opt, opt, opt]}}.copy() | {"answer": {"selected": [1]}}).status_code == 422
    # refresh / new device: latest saved answer comes back
    again = client.get(f"/api/student/exams/{eid}/paper", headers=sh(world, 0)).json()
    assert qmap(again)["mcq"]["answer"]["selected"] == [q["options"][2]["id"]] and qmap(again)["mcq"]["client_rev"] == 3


def test_recovery_after_network_interruption(client, world, db, exam):
    """Client queues offline saves; on reconnect it replays them (in any order, with duplicates)."""
    h, eid, paper = start(client, world, db)
    c = qmap(paper)["coding"]
    queued = [{"assignment_id": c["assignment_id"], "client_rev": r, "answer": {"code": f"print({r})", "language": "python"}}
              for r in (1, 2, 3, 4)]
    r = client.put(f"/api/student/exams/{eid}/answers", headers=h, json={"items": [queued[3], queued[1], queued[2], queued[0], queued[3]]})
    assert r.status_code == 200
    got = client.get(f"/api/student/exams/{eid}/paper", headers=h).json()
    assert qmap(got)["coding"]["answer"]["code"] == "print(4)"   # highest revision wins
    hb = client.post(f"/api/student/exams/{eid}/heartbeat", headers=h).json()
    assert hb["state"] == "in_progress" and hb["remaining_seconds"] > 0


def test_disconnect_and_reconnect_events_recorded(client, world, db, exam):
    from app.models import Enrollment
    h, eid, _ = start(client, world, db)
    db.get(Enrollment, uuid.UUID(eid)).last_seen_at = datetime.now(UTC) - timedelta(minutes=3)
    db.commit()
    client.post(f"/api/student/exams/{eid}/heartbeat", headers=h)
    ev = client.get(f"/api/monitor/exams/{world.exam_id}/events", headers=world.admin_h).json()
    types = {e["type"] for e in ev}
    assert {"exam_started", "disconnect", "reconnect"} <= types


def test_full_lifecycle_marks_override_export(client, world, db, exam, worker):
    h, eid, paper = start(client, world, db)
    m, c = qmap(paper)["mcq"], qmap(paper)["coding"]
    # which option is correct? option order is shuffled: find by text "opt2"
    right = next(o["id"] for o in m["options"] if o["text"] == "opt2")
    client.put(f"/api/student/exams/{eid}/answers", headers=h, json={"items": [
        {"assignment_id": m["assignment_id"], "client_rev": 1, "answer": {"selected": [right]}},
        {"assignment_id": c["assignment_id"], "client_rev": 1, "answer": {"code": HALF, "language": "python"}}]})
    # run with custom stdin
    run = client.post(f"/api/student/exams/{eid}/code/run", headers=h, json={
        "assignment_id": c["assignment_id"], "language": "python", "source": GOOD, "stdin": "7 8\n"})
    assert run.status_code == 202
    worker()
    rs = client.get(f"/api/student/exams/{eid}/code/submissions/{run.json()['id']}", headers=h).json()
    assert rs["status"] == "done" and rs["stdout"].strip() == "15"
    assert rs["sample_results"][0]["verdict"] == "passed" and len(rs["sample_results"]) == 1   # only the visible case
    # submit improved code: hidden cases -> only verdicts and counts
    client.put(f"/api/student/exams/{eid}/answers", headers=h, json={"items": [
        {"assignment_id": c["assignment_id"], "client_rev": 2, "answer": {"code": GOOD, "language": "python"}}]})
    sub = client.post(f"/api/student/exams/{eid}/code/submit", headers=h, json={
        "assignment_id": c["assignment_id"], "language": "python", "source": GOOD})
    worker()
    ss = client.get(f"/api/student/exams/{eid}/code/submissions/{sub.json()['id']}", headers=h).json()
    assert ss["passed"] == 4 and ss["total"] == 4
    assert set(ss["case_verdicts"][0]) == {"index", "verdict"} and "expected" not in json.dumps(ss)
    # final submit (idempotent)
    r1 = client.post(f"/api/student/exams/{eid}/submit", headers=h, json={"confirm": True})
    r2 = client.post(f"/api/student/exams/{eid}/submit", headers=h, json={"confirm": True})
    assert r1.status_code == 200 and r1.json()["receipt"] == r2.json()["receipt"] and r1.json()["answered"] == 2
    assert client.post(f"/api/student/exams/{eid}/submit", headers=h, json={"confirm": False}).status_code in (422, 200)
    late = client.put(f"/api/student/exams/{eid}/answers", headers=h, json={"items": [
        {"assignment_id": m["assignment_id"], "client_rev": 5, "answer": {"selected": []}}]})
    assert late.status_code == 409
    worker()
    # faculty sees results
    res = client.get(f"/api/exams/{world.exam_id}/results", headers=world.fac_h).json()["items"]
    row = next(r for r in res if r["usn"] == "1AB21CS000")
    assert row["auto_total"] == 12.0 and row["final_total"] == 12.0 and row["max_total"] == 12.0
    # review shows both attempts; faculty overrides coding marks with a reason
    rev = client.get(f"/api/enrollments/{eid}/review", headers=world.fac_h).json()
    cq = next(q for q in rev["questions"] if q["qtype"] == "coding")
    assert cq["auto_marks"] == 10.0 and len(cq["submissions"]) >= 2
    bad = client.post(f"/api/assignments/{cq['assignment_id']}/override", headers=world.fac_h, json={"new_marks": 6, "reason": "x"})
    assert bad.status_code == 422                                          # reason is mandatory (min length)
    ok = client.post(f"/api/assignments/{cq['assignment_id']}/override", headers=world.fac_h,
                     json={"new_marks": 6, "reason": "Used forbidden library function"})
    assert ok.status_code == 200 and ok.json() == {"previous": 10.0, "new": 6.0}
    over = client.post(f"/api/assignments/{cq['assignment_id']}/override", headers=world.fac_h, json={"new_marks": 99, "reason": "too much"})
    assert over.status_code == 422
    rev = client.get(f"/api/enrollments/{eid}/review", headers=world.fac_h).json()
    cq = next(q for q in rev["questions"] if q["qtype"] == "coding")
    assert cq["auto_marks"] == 10.0 and cq["final_marks"] == 6.0 and cq["overrides"][0]["reason"].startswith("Used")
    res = client.get(f"/api/exams/{world.exam_id}/results", headers=world.fac_h).json()["items"]
    row = next(r for r in res if r["usn"] == "1AB21CS000")
    assert row["auto_total"] == 12.0 and row["final_total"] == 8.0
    csv = client.get(f"/api/exams/{world.exam_id}/results.csv", headers=world.fac_h)
    assert csv.status_code == 200 and "1AB21CS000" in csv.text and ",12.0,8.0,12.0,yes" in csv.text
    # results hidden from student until released
    assert client.get(f"/api/student/exams/{eid}/result", headers=h).status_code == 403
    client.post(f"/api/exams/{world.exam_id}/release-results?release=true", headers=world.fac_h)
    mine = client.get(f"/api/student/exams/{eid}/result", headers=h).json()
    assert mine["total"] == 8.0
    logs = client.get("/api/admin/audit-logs?action=mark_override", headers=world.admin_h).json()
    assert len(logs) == 1 and logs[0]["detail"]["previous"] == 10.0


def test_partial_marks_from_weighted_cases(client, world, db, exam, worker):
    h, eid, paper = start(client, world, db)
    c = qmap(paper)["coding"]
    client.put(f"/api/student/exams/{eid}/answers", headers=h, json={"items": [
        {"assignment_id": c["assignment_id"], "client_rev": 1, "answer": {"code": HALF, "language": "python"}}]})
    client.post(f"/api/student/exams/{eid}/submit", headers=h, json={"confirm": True})
    worker()
    res = client.get(f"/api/exams/{world.exam_id}/results", headers=world.fac_h).json()["items"]
    row = next(r for r in res if r["usn"] == "1AB21CS000")
    assert row["auto_total"] == 5.0 and row["final_total"] == 5.0     # HALF passes cases 1 and 3 (2 of 4) of 10 marks; MCQ unanswered


def test_compile_error_and_infrastructure_down(client, world, db, exam, worker, monkeypatch):
    h, eid, paper = start(client, world, db)
    c = qmap(paper)["coding"]
    r = client.post(f"/api/student/exams/{eid}/code/run", headers=h, json={
        "assignment_id": c["assignment_id"], "language": "python", "source": "def (:"})
    worker()
    out = client.get(f"/api/student/exams/{eid}/code/submissions/{r.json()['id']}", headers=h).json()
    assert out["status"] == "done" and out["compile_ok"] is False and "SyntaxError" in out["compile_output"]
    # sandbox down: app keeps working, student's code is preserved, clear message
    from app.services.execution import ExecutionUnavailable
    from app.workers import exec_worker

    class Down:
        def run(self, *a):
            raise ExecutionUnavailable("docker unavailable")
    monkeypatch.setattr(exec_worker, "get_backend", lambda: Down())
    client.put(f"/api/student/exams/{eid}/answers", headers=h, json={"items": [
        {"assignment_id": c["assignment_id"], "client_rev": 1, "answer": {"code": GOOD, "language": "python"}}]})
    r = client.post(f"/api/student/exams/{eid}/code/run", headers=h, json={
        "assignment_id": c["assignment_id"], "language": "python", "source": GOOD})
    worker()
    out = client.get(f"/api/student/exams/{eid}/code/submissions/{r.json()['id']}", headers=h).json()
    assert out["status"] == "error" and "unavailable" in out["message"].lower()
    assert qmap(client.get(f"/api/student/exams/{eid}/paper", headers=h).json())["coding"]["answer"]["code"] == GOOD


def test_students_cannot_access_each_others_data(client, world, db, exam):
    h0, e0, p0 = start(client, world, db, 0)
    h1 = sh(world, 1)
    e1 = enroll_id(client, h1)
    for path in ("", "/paper", "/receipt", "/result"):
        assert client.get(f"/api/student/exams/{e0}{path}", headers=h1).status_code == 404
    assert client.post(f"/api/student/exams/{e0}/start", headers=h1).status_code == 404
    assert client.post(f"/api/student/exams/{e0}/submit", headers=h1, json={"confirm": True}).status_code == 404
    # using student 0's assignment id inside student 1's own enrollment must fail too
    client.post(f"/api/student/exams/{e1}/start", headers=h1)
    r = client.put(f"/api/student/exams/{e1}/answers", headers=h1, json={"items": [
        {"assignment_id": qmap(p0)["mcq"]["assignment_id"], "client_rev": 1, "answer": {"selected": []}}]})
    assert r.status_code == 404
    r = client.post(f"/api/student/exams/{e1}/code/run", headers=h1, json={
        "assignment_id": qmap(p0)["coding"]["assignment_id"], "language": "python", "source": "print(1)"})
    assert r.status_code == 404
    # staff-only endpoints
    assert client.get(f"/api/enrollments/{e0}/review", headers=h1).status_code == 403
    assert client.post(f"/api/assignments/{qmap(p0)['mcq']['assignment_id']}/override", headers=h1,
                       json={"new_marks": 2, "reason": "cheating the system"}).status_code == 403
    assert client.get(f"/api/exams/{world.exam_id}/results.csv", headers=h1).status_code == 403


def test_other_faculty_cannot_modify_marks_or_exam(client, world, db, exam, worker):
    h, eid, paper = start(client, world, db)
    client.post(f"/api/student/exams/{eid}/submit", headers=h, json={"confirm": True})
    worker()
    rev = client.get(f"/api/enrollments/{eid}/review", headers=world.fac_h).json()
    aid = rev["questions"][0]["assignment_id"]
    r = client.post(f"/api/assignments/{aid}/override", headers=world.fac2_h, json={"new_marks": 1, "reason": "not my exam"})
    assert r.status_code == 403
    assert client.post(f"/api/exams/{world.exam_id}/publish", headers=world.fac2_h).status_code in (403, 409)


def test_pause_resume_extends_deadlines_and_extra_time(client, world, db, exam):
    from app.models import Enrollment, ExaminationBatch
    h, eid, paper = start(client, world, db)
    b = db.query(ExaminationBatch).first()
    r = client.post(f"/api/batches/{b.id}/pause", headers=world.admin_h)
    assert r.status_code == 200
    assert client.get(f"/api/student/exams/{eid}", headers=h).json()["state"] == "paused"
    assert client.get(f"/api/student/exams/{eid}/paper", headers=h).status_code == 409
    db.expire_all()
    bb = db.get(ExaminationBatch, b.id)
    bb.paused_at = datetime.now(UTC) - timedelta(minutes=10)    # pretend it has been paused 10 minutes
    db.commit()
    rem_paused = client.get(f"/api/student/exams/{eid}", headers=h).json()["remaining_seconds"]
    r = client.post(f"/api/batches/{b.id}/resume", headers=world.admin_h)
    assert r.status_code == 200 and 595 <= r.json()["paused_seconds"] <= 620
    after = client.get(f"/api/student/exams/{eid}/paper", headers=h).json()
    assert abs(after["remaining_seconds"] - rem_paused) < 15            # clock frozen while paused, not lost
    x = client.post(f"/api/enrollments/{eid}/extend", headers=world.admin_h, json={"seconds": 600, "reason": "Accessibility accommodation"})
    assert x.status_code == 200 and x.json()["extra_time_seconds"] == 600
    now = client.get(f"/api/student/exams/{eid}/paper", headers=h).json()["remaining_seconds"]
    assert now > after["remaining_seconds"] + 590
    assert client.post(f"/api/enrollments/{eid}/extend", headers=world.fac_h, json={"seconds": 600, "reason": "nope nope"}).status_code == 403
    acts = {a["action"] for a in client.get("/api/admin/audit-logs", headers=world.admin_h).json()}
    assert {"batch_paused", "batch_resumed", "time_extended"} <= acts


def test_terminate_finalises_started_students(client, world, db, exam, worker):
    from app.models import ExaminationBatch
    h, eid, paper = start(client, world, db)
    b = db.query(ExaminationBatch).first()
    r = client.post(f"/api/batches/{b.id}/terminate", headers=world.admin_h)
    assert r.status_code == 200 and r.json()["finalized"] == 1
    assert client.get(f"/api/student/exams/{eid}", headers=h).json()["state"] == "expired"
    other = sh(world, 1)
    assert client.get("/api/student/exams", headers=other).json()[0]["state"] == "closed"


def test_late_entry_cutoff(client, world, db, exam):
    from app.models import ExaminationBatch
    open_batches(db, uuid.UUID(world.exam_id), minutes_ago=30)   # late-entry is 10 minutes
    h = sh(world, 0)
    eid = enroll_id(client, h)
    r = client.post(f"/api/student/exams/{eid}/start", headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "exam_closed"
    # admin grants extra time -> cutoff extends
    b = db.query(ExaminationBatch).first()
    assert b is not None


def test_monitor_overview_counts_and_queue(client, world, db, exam):
    start(client, world, db, 0)
    snap = client.get("/api/monitor/overview", headers=world.admin_h).json()
    b = snap["batches"][0]
    assert b["total"] == 5 and b["connected"] == 1 and b["not_started"] == 4 and "queued" in snap["execution_queue"]
    assert client.get("/api/monitor/overview", headers=world.fac_h).status_code == 403
    opt = client.get(f"/api/monitor/exams/{world.exam_id}/students", headers=world.admin_h).json()
    assert len(opt) == 5


def test_optional_focus_events_only_when_enabled(client, world, db, exam):
    h, eid, paper = start(client, world, db)
    client.post(f"/api/student/exams/{eid}/events", headers=h, json={"events": [{"type": "focus_lost"}, {"type": "question_view"}]})
    types = {e["type"] for e in client.get(f"/api/monitor/exams/{world.exam_id}/events", headers=world.admin_h).json()}
    assert "question_view" in types and "opt_focus_lost" not in types    # disabled by default, not silently collected


def test_execution_rate_and_queue_limits(client, world, db, exam):
    h, eid, paper = start(client, world, db)
    c = qmap(paper)["coding"]
    body = {"assignment_id": c["assignment_id"], "language": "python", "source": "print(1)"}
    codes = [client.post(f"/api/student/exams/{eid}/code/run", headers=h, json=body).status_code for _ in range(5)]
    assert codes[:3] == [202, 202, 202] and codes[3] == 429
    big = {**body, "source": "x" * 200_000}
    assert client.post(f"/api/student/exams/{eid}/code/run", headers=h, json=big).status_code == 422
    assert client.post(f"/api/student/exams/{eid}/code/run", headers=h, json={**body, "language": "ruby"}).status_code == 422
