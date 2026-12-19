import io

import docx
from conftest import PW  # noqa


def _docx_bytes(lines):
    d = docx.Document()
    for ln in lines:
        d.add_paragraph(ln)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


PAPER = ["1. What is the output of printf(\"%d\", 5/2); [2 marks]", "A. 2", "B. 2.5", "C. 3", "D. 0", "Answer: A",
         "2. Which are valid C loops? [2 marks]", "A. for", "B. while", "C. foreach", "Answer: A, B",
         "3. Which header declares printf? [2 marks]", "A. stdio.h", "B. stdlib.h", "C. string.h",
         "4. Write a C program to reverse a string. [10 marks]",
         "5. Define a pointer. [3 marks]", "Answer: A variable that stores an address"]


def _upload(client, w, data, name, h=None, mode="reconstruct"):
    return client.post("/api/documents", headers=h or w.fac_h, data={"subject_id": str(w.subject.id), "mode": mode},
                       files={"file": (name, io.BytesIO(data), "application/octet-stream")})


def test_docx_reconstruct_creates_drafts_never_invents_answer_keys(client, world, db):
    from app.workers import ai_worker
    r = _upload(client, world, _docx_bytes(PAPER), "paper.docx")
    assert r.status_code == 202, r.text
    assert ai_worker.run_one(db)
    job = client.get(f"/api/documents/jobs/{r.json()['job_id']}", headers=world.fac_h).json()
    assert job["status"] == "done" and job["provider"] == "heuristic" and len(job["question_ids"]) == 5
    qs = {q["title"][:12]: q for q in (client.get(f"/api/questions/{i}", headers=world.fac_h).json() for i in job["question_ids"])}
    assert all(q["status"] == "draft" for q in qs.values())               # nothing auto-approved
    mcq1 = next(q for q in qs.values() if q["title"].startswith("What is the output"))
    assert [o["is_correct"] for o in mcq1["options"]] == [True, False, False, False] and mcq1["marks"] == 2
    multi = next(q for q in qs.values() if q["title"].startswith("Which are valid"))
    assert multi["qtype"] == "multi_select"
    nokey = next(q for q in qs.values() if q["title"].startswith("Which header"))
    assert not any(o["is_correct"] for o in nokey["options"])           # answer key NOT fabricated
    assert any("No answer key" in n for n in nokey["extraction_notes"]) and nokey["confidence"] < 0.5
    # an un-keyed MCQ cannot be approved until faculty fixes it
    r = client.post(f"/api/questions/{nokey['id']}/review", json={"action": "approve"}, headers=world.fac_h)
    assert r.status_code == 422
    code = next(q for q in qs.values() if q["qtype"] == "coding")
    assert client.post(f"/api/questions/{code['id']}/review", json={"action": "approve"}, headers=world.fac_h).status_code == 422  # no tests
    sa = next(q for q in qs.values() if q["qtype"] == "short_answer")
    assert client.post(f"/api/questions/{sa['id']}/review", json={"action": "approve"}, headers=world.fac_h).status_code == 200


def test_generate_mode_requires_ai_provider_but_platform_continues(client, world, db):
    from app.workers import ai_worker
    r = _upload(client, world, _docx_bytes(["Some study material."]), "m.docx", mode="generate")
    assert r.status_code == 202
    ai_worker.run_one(db)
    job = client.get(f"/api/documents/jobs/{r.json()['job_id']}", headers=world.fac_h).json()
    assert job["status"] == "failed" and "AI provider" in job["error"]
    assert client.get("/api/documents/ai-status", headers=world.fac_h).json()["llm_configured"] is False
    # manual creation still works
    q = client.post("/api/questions", headers=world.fac_h, json={
        "subject_id": str(world.subject.id), "qtype": "short_answer", "title": "x", "marks": 1, "accepted_answers": ["y"]})
    assert q.status_code == 201


def test_upload_rejects_bad_files(client, world):
    assert _upload(client, world, b"MZ\x90\x00 not a doc", "evil.docx").status_code == 400
    assert _upload(client, world, b"%PDF-1.7\n/OpenAction << /S /JavaScript /JS (app.alert(1)) >>", "x.pdf").status_code == 400
    assert _upload(client, world, _docx_bytes(["x"]), "renamed.pdf").status_code == 400    # extension/content mismatch
    assert _upload(client, world, b"", "empty.pdf").status_code == 400
    assert _upload(client, world, b"%PDF-1.4 hi", "a.txt").status_code == 400
    big = b"%PDF-1.4\n" + b"0" * (16 * 1024 * 1024)
    assert _upload(client, world, big, "big.pdf").status_code == 413


def test_upload_requires_staff_role(client, world):
    (u, _), = world.make_students(1)
    assert _upload(client, world, _docx_bytes(["1. q"]), "a.docx", h=world.student_h(u.email)).status_code == 403


def test_scanned_pdf_without_ocr_fails_with_clear_error(client, world, db, monkeypatch):
    from pypdf import PdfWriter
    from app.workers import ai_worker
    from app.services import extraction
    w = PdfWriter()
    w.add_blank_page(200, 200)
    b = io.BytesIO()
    w.write(b)
    monkeypatch.setattr(extraction, "OCRUnavailable", extraction.OCRUnavailable)
    r = _upload(client, world, b.getvalue(), "scan.pdf")
    assert r.status_code == 202, r.text
    ai_worker.run_one(db)
    job = client.get(f"/api/documents/jobs/{r.json()['job_id']}", headers=world.fac_h).json()
    assert job["status"] == "failed" and "OCR" in job["error"]
