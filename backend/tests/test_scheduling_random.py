import uuid
import io
from datetime import UTC, datetime, timedelta

from helpers import coding, make_exam, mcq, schedule


def _basic_exam(w, client):
    qs = [mcq(w, client, f"Q{i}", topic="arrays") for i in range(4)]
    return make_exam(w, client, [{"name": "A", "pick_count": 2, "question_ids": [q["id"] for q in qs]}])


def test_300_students_100_seats_gives_three_batches(client, world):
    world.make_students(300)
    e = _basic_exam(world, client)
    r = schedule(world, client, e["id"])
    assert r.status_code == 201, r.text
    b = r.json()["batches"]
    assert len(b) == 3 and sorted(x["students"] for x in b) == [100, 100, 100]
    starts = sorted(x["start_at"] for x in b)
    assert len(set(starts)) == 3  # consecutive, non-overlapping slots


def test_balanced_split_250(client, world):
    world.make_students(250)
    e = _basic_exam(world, client)
    b = schedule(world, client, e["id"]).json()["batches"]
    assert sorted(x["students"] for x in b) == [83, 83, 84]


def test_two_labs_run_in_parallel(client, world, db):
    from app.models import Laboratory
    lab2 = Laboratory(institution_id=world.inst.id, name="Lab 2", capacity=100)
    db.add(lab2)
    db.commit()
    world.make_students(200)
    e = _basic_exam(world, client)
    b = schedule(world, client, e["id"], labs=[world.lab.id, lab2.id]).json()["batches"]
    assert len(b) == 2 and b[0]["start_at"][:19] == b[1]["start_at"][:19]


def test_lab_conflict_between_exams_rejected(client, world):
    world.make_students(50)
    start = datetime.now(UTC) + timedelta(days=1)
    e1, e2 = _basic_exam(world, client), _basic_exam(world, client)
    assert schedule(world, client, e1["id"], start=start).status_code == 201
    r = schedule(world, client, e2["id"], start=start + timedelta(minutes=30))
    assert r.status_code == 409
    kinds = {c["type"] for c in r.json()["detail"]["conflicts"]}
    assert "lab" in kinds and "student" in kinds


def test_back_to_back_after_window_is_allowed_in_other_lab(client, world, db):
    from app.models import Laboratory
    lab2 = Laboratory(institution_id=world.inst.id, name="Lab 2", capacity=100)
    db.add(lab2)
    db.commit()
    world.make_students(20)
    start = datetime.now(UTC) + timedelta(days=1)
    e1, e2 = _basic_exam(world, client), _basic_exam(world, client)
    assert schedule(world, client, e1["id"], start=start).status_code == 201
    # same students, later time -> OK
    assert schedule(world, client, e2["id"], start=start + timedelta(hours=3), labs=[lab2.id]).status_code == 201


def test_preview_does_not_persist(client, world):
    world.make_students(120)
    e = _basic_exam(world, client)
    body = {"laboratory_ids": [str(world.lab.id)], "first_start": (datetime.now(UTC) + timedelta(days=1)).isoformat()}
    p = client.post(f"/api/exams/{e['id']}/schedule/preview", json=body, headers=world.admin_h).json()
    assert p["total_students"] == 120 and len(p["batches"]) == 2 and p["conflicts"] == []
    assert client.get(f"/api/exams/{e['id']}", headers=world.admin_h).json()["batches"] == []


def test_naive_datetime_rejected_and_faculty_cannot_schedule(client, world):
    world.make_students(5)
    e = _basic_exam(world, client)
    r = client.post(f"/api/exams/{e['id']}/schedule/apply", headers=world.admin_h,
                    json={"laboratory_ids": [str(world.lab.id)], "first_start": "2030-01-01T10:00:00"})
    assert r.status_code == 422
    r = client.post(f"/api/exams/{e['id']}/schedule/apply", headers=world.fac_h,
                    json={"laboratory_ids": [str(world.lab.id)], "first_start": "2030-01-01T10:00:00+05:30"})
    assert r.status_code == 403


def test_reschedule_preview_shows_impact_then_apply_audited(client, world):
    world.make_students(30)
    e = _basic_exam(world, client)
    schedule(world, client, e["id"])
    batch = client.get(f"/api/exams/{e['id']}", headers=world.admin_h).json()["batches"][0]
    ns = datetime.now(UTC) + timedelta(days=2)
    body = {"start_at": ns.isoformat(), "end_at": (ns + timedelta(minutes=70)).isoformat()}
    p = client.post(f"/api/batches/{batch['id']}/reschedule/preview", json=body, headers=world.admin_h)
    assert p.status_code == 200, p.text
    p = p.json()
    assert p["affected_students"] == 30 and p["affected_faculty"][0]["email"] == "fac@t.edu" and p["conflicts"] == []
    assert client.post(f"/api/batches/{batch['id']}/reschedule/apply", json=body, headers=world.admin_h).status_code == 200
    logs = client.get("/api/admin/audit-logs?action=batch_rescheduled", headers=world.admin_h).json()
    assert len(logs) == 1 and logs[0]["detail"]["students_notified"] == 30


def test_invalid_window_shorter_than_exam_rejected(client, world):
    world.make_students(5)
    e = _basic_exam(world, client)
    schedule(world, client, e["id"])
    batch = client.get(f"/api/exams/{e['id']}", headers=world.admin_h).json()["batches"][0]
    ns = datetime.now(UTC) + timedelta(days=2)
    r = client.post(f"/api/batches/{batch['id']}/reschedule/preview", headers=world.admin_h,
                    json={"start_at": ns.isoformat(), "end_at": (ns + timedelta(minutes=20)).isoformat()})
    assert r.status_code == 422


# ---------- randomization ----------
def _pool_exam(w, client):
    pools = []
    for topic in ("arrays", "strings", "sorting", "searching"):
        ids = [mcq(w, client, f"{topic}-{i}", topic=topic, difficulty=d, marks=2)["id"]
               for i, d in enumerate(["easy", "easy", "medium", "medium", "hard"])]
        pools.append({"name": topic, "pick_count": 2, "quota": {"easy": 1, "medium": 1}, "question_ids": ids})
    return make_exam(w, client, pools)


def test_papers_balanced_reproducible_and_varied(client, world, db):
    from app.models import Assignment, Enrollment, Question
    from app.services.papers import load_pool_questions, regenerate_from_seed
    from app.models import Examination
    world.make_students(60)
    e = _pool_exam(world, client)
    assert schedule(world, client, e["id"]).status_code == 201
    r = client.post(f"/api/exams/{e['id']}/publish", headers=world.fac_h)
    assert r.status_code == 200, r.text
    ens = db.query(Enrollment).filter(Enrollment.examination_id == uuid.UUID(e["id"])).all()
    sets, ex = set(), db.get(Examination, uuid.UUID(e["id"]))
    qmap = load_pool_questions(db, ex)
    for en in ens:
        a = db.query(Assignment).filter(Assignment.enrollment_id == en.id).order_by(Assignment.position).all()
        qs = [qmap[x.question_id] for x in a]
        assert len(a) == 8 and sum(x.marks for x in a) == 16                       # count + total marks equal
        from collections import Counter
        assert Counter(q.topic for q in qs) == {t: 2 for t in ("arrays", "strings", "sorting", "searching")}
        assert Counter(q.difficulty for q in qs) == {"easy": 4, "medium": 4}      # difficulty mix equal
        sets.add(tuple(x.question_id for x in a))
        # reproducible from stored seed
        again = regenerate_from_seed(ex, qmap, en.seed_hex)
        assert [q for q, _ in again] == [x.question_id for x in a]
    assert len(sets) > 30  # papers genuinely differ between students


def test_unequal_marks_in_stratum_blocks_publish(client, world):
    world.make_students(5)
    ids = [mcq(world, client, "a", marks=1)["id"], mcq(world, client, "b", marks=3)["id"]]
    e = make_exam(world, client, [{"name": "P", "pick_count": 1, "question_ids": ids}])
    schedule(world, client, e["id"])
    r = client.post(f"/api/exams/{e['id']}/publish", headers=world.fac_h)
    assert r.status_code == 422 and any("unequal marks" in p for p in r.json()["detail"]["problems"])


def test_unapproved_question_blocks_publish(client, world):
    world.make_students(5)
    ok = mcq(world, client, "a")["id"]
    draft = client.post("/api/questions", headers=world.fac_h, json={
        "subject_id": str(world.subject.id), "qtype": "mcq", "title": "draft", "marks": 2,
        "options": [{"text": "x", "is_correct": True}, {"text": "y"}]}).json()["id"]
    e = make_exam(world, client, [{"name": "P", "pick_count": 1, "question_ids": [ok, draft]}])
    schedule(world, client, e["id"])
    r = client.post(f"/api/exams/{e['id']}/publish", headers=world.fac_h)
    assert r.status_code == 422 and any("not approved" in p for p in r.json()["detail"]["problems"])


def test_parameterised_variants_substitute_and_vary(client, world, db):
    from app.models import Assignment, Enrollment
    world.make_students(20)
    cases = [{"stdin": "1\n", "expected_stdout": "1\n", "is_hidden": False}]
    q = coding(world, client, title="Sum first {{n}} numbers", cases=cases,
               variants=[{"label": f"n{n}", "params": {"n": n}} for n in (5, 10, 15)])
    e = make_exam(world, client, [{"name": "C", "pick_count": 1, "question_ids": [q["id"]]}])
    schedule(world, client, e["id"])
    assert client.post(f"/api/exams/{e['id']}/publish", headers=world.fac_h).status_code == 200
    used = {a.variant_id for a in db.query(Assignment).all()}
    assert len(used) == 3


def test_published_exam_is_frozen_and_question_locked(client, world):
    world.make_students(5)
    q = mcq(world, client, "a")
    e = make_exam(world, client, [{"name": "P", "pick_count": 1, "question_ids": [q["id"]]}])
    schedule(world, client, e["id"])
    assert client.post(f"/api/exams/{e['id']}/publish", headers=world.fac_h).status_code == 200
    body = {"subject_id": q["subject_id"], "qtype": "mcq", "title": "changed", "marks": 2,
            "options": [{"text": "a", "is_correct": True}, {"text": "b"}]}
    assert client.put(f"/api/questions/{q['id']}", json=body, headers=world.fac_h).status_code == 409


# ---------- CSV import ----------
def _csv(rows):
    return {"file": ("s.csv", io.BytesIO(rows.encode()), "text/csv")}


def test_csv_import_preview_and_commit(client, world):
    data = ("usn,full_name,email,department_code,semester,section\n"
            "1AB21CS001,A One,a1@t.edu,CSE,3,A\n"
            "1AB21CS002,B Two,not-an-email,CSE,3,A\n"
            "1AB21CS001,Dup,dup@t.edu,CSE,3,A\n"
            "1AB21CS004,D Four,d4@t.edu,XYZ,3,A\n"
            "1AB21CS005,,e5@t.edu,CSE,3,A\n")
    p = client.post("/api/admin/students/import/preview", files=_csv(data), headers=world.admin_h).json()
    assert p["total"] == 5 and p["valid"] == 1 and p["invalid"] == 4
    errs = " ".join(" ".join(r["errors"]) for r in p["rows"])
    for needle in ("invalid email", "duplicate USN", "unknown department", "missing full_name"):
        assert needle in errs
    assert client.get("/api/admin/students", headers=world.admin_h).json()["total"] == 0  # preview commits nothing
    assert client.post("/api/admin/students/import/commit", files=_csv(data), headers=world.admin_h).status_code == 422
    c = client.post("/api/admin/students/import/commit?skip_invalid=true", files=_csv(data), headers=world.admin_h).json()
    assert c["created"] == 1 and len(c["credentials"][0]["temporary_password"]) >= 10
    again = client.post("/api/admin/students/import/preview", files=_csv(data), headers=world.admin_h).json()
    assert "USN already exists" in again["rows"][0]["errors"]


def test_import_100_students(client, world):
    rows = "usn,full_name,email,department_code,semester\n" + "".join(
        f"1AB21CS{i:03d},Student {i},s{i}@t.edu,CSE,3\n" for i in range(100))
    c = client.post("/api/admin/students/import/commit", files=_csv(rows), headers=world.admin_h)
    assert c.status_code == 200 and c.json()["created"] == 100
    # imported student can log in with the temporary password and must change it
    cred = c.json()["credentials"][0]
    r = client.post("/api/auth/login", json={"email": cred["email"], "password": cred["temporary_password"]})
    assert r.status_code == 200 and r.json()["must_change_password"] is True
