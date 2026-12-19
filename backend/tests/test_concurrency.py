"""Race-condition tests; meaningful only on PostgreSQL (row locks). Run with TEST_DATABASE_URL=postgresql+psycopg://..."""
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers import make_exam, mcq, open_batches, schedule

from app.db import engine

pytestmark = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="needs PostgreSQL")


def test_concurrent_start_save_and_submit_are_safe(client, world, db):
    world.make_students(3)
    q = mcq(world, client, "q", marks=2)
    e = make_exam(world, client, [{"name": "P", "pick_count": 1, "question_ids": [q["id"]]}])
    schedule(world, client, e["id"])
    client.post(f"/api/exams/{e['id']}/publish", headers=world.fac_h)
    open_batches(db, uuid.UUID(e["id"]))
    h = world.student_h("s0@t.edu")
    eid = client.get("/api/student/exams", headers=h).json()[0]["enrollment_id"]
    with ThreadPoolExecutor(20) as ex:
        codes = list(ex.map(lambda _: client.post(f"/api/student/exams/{eid}/start", headers=h).status_code, range(20)))
    assert set(codes) == {200}
    paper = client.get(f"/api/student/exams/{eid}/paper", headers=h).json()
    a = paper["questions"][0]
    item = {"assignment_id": a["assignment_id"], "client_rev": 1, "answer": {"selected": [a["options"][0]["id"]]}}
    with ThreadPoolExecutor(20) as ex:
        res = list(ex.map(lambda _: client.put(f"/api/student/exams/{eid}/answers", headers=h, json={"items": [item]}), range(20)))
    statuses = [r.json()["results"][0]["status"] for r in res]
    assert statuses.count("saved") == 1 and statuses.count("duplicate") == 19
    with ThreadPoolExecutor(10) as ex:
        subs = list(ex.map(lambda _: client.post(f"/api/student/exams/{eid}/submit", headers=h, json={"confirm": True}), range(10)))
    assert {s.status_code for s in subs} == {200} and len({s.json()["receipt"] for s in subs}) == 1
    from app.models import ExaminationEvent
    n = db.query(ExaminationEvent).filter(ExaminationEvent.event_type == "examination_completed").count()
    assert n == 1


def test_concurrent_schedule_applies_cannot_double_book_lab(client, world, db):
    from datetime import UTC, datetime, timedelta
    world.make_students(10)
    exams = [make_exam(world, client, [{"name": "P", "pick_count": 1, "question_ids": [mcq(world, client, f"q{i}")["id"]]}]) for i in range(4)]
    start = datetime.now(UTC) + timedelta(days=1)
    with ThreadPoolExecutor(4) as ex:
        codes = list(ex.map(lambda e: schedule(world, client, e["id"], start=start).status_code, exams))
    assert codes.count(201) == 1 and codes.count(409) == 3
