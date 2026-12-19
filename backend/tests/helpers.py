from datetime import UTC, datetime, timedelta


def mcq(w, client, title, topic="arrays", difficulty="easy", marks=2, h=None, correct=0):
    body = {"subject_id": str(w.subject.id), "qtype": "mcq", "title": title, "marks": marks, "topic": topic,
            "difficulty": difficulty,
            "options": [{"text": f"opt{i}", "is_correct": i == correct} for i in range(4)]}
    r = client.post("/api/questions", json=body, headers=h or w.fac_h)
    assert r.status_code == 201, r.text
    qid = r.json()["id"]
    a = client.post(f"/api/questions/{qid}/review", json={"action": "approve"}, headers=h or w.fac_h)
    assert a.status_code == 200, a.text
    return a.json()


def coding(w, client, title="Sum two numbers", marks=10, difficulty="medium", h=None, variants=None, cases=None):
    cases = cases or [
        {"stdin": "1 2\n", "expected_stdout": "3\n", "is_hidden": False},
        {"stdin": "10 20\n", "expected_stdout": "30\n", "is_hidden": True},
        {"stdin": "-5 5\n", "expected_stdout": "0\n", "is_hidden": True},
        {"stdin": "100 200\n", "expected_stdout": "300\n", "is_hidden": True},
    ]
    body = {"subject_id": str(w.subject.id), "qtype": "coding", "title": title, "marks": marks,
            "difficulty": difficulty, "topic": "basics", "languages": ["python", "c"], "test_cases": cases,
            "variants": variants or []}
    r = client.post("/api/questions", json=body, headers=h or w.fac_h)
    assert r.status_code == 201, r.text
    a = client.post(f"/api/questions/{r.json()['id']}/review", json={"action": "approve"}, headers=h or w.fac_h)
    assert a.status_code == 200, a.text
    return a.json()


def make_exam(w, client, pools, duration=60, late=10, grace=0, h=None, **kw):
    body = {"title": "Lab Internal 1", "subject_id": str(w.subject.id), "semester_number": 3,
            "duration_minutes": duration, "late_entry_minutes": late, "grace_minutes": grace, "pools": pools,
            "faculty_id": str(w.fac.id), **kw}
    r = client.post("/api/exams", json=body, headers=h or w.fac_h)
    assert r.status_code == 201, r.text
    return r.json()


def schedule(w, client, exam_id, start=None, labs=None, **kw):
    start = start or (datetime.now(UTC) + timedelta(days=1))
    body = {"laboratory_ids": [str(x) for x in (labs or [w.lab.id])], "first_start": start.isoformat(), **kw}
    return client.post(f"/api/exams/{exam_id}/schedule/apply", json=body, headers=w.admin_h)


def open_batches(db, exam_id, minutes_ago=2):
    from app.models import ExaminationBatch
    for b in db.query(ExaminationBatch).filter(ExaminationBatch.examination_id == exam_id).all():
        b.start_at = datetime.now(UTC) - timedelta(minutes=minutes_ago)
        b.end_at = b.start_at + timedelta(minutes=90)
    db.commit()
