"""Create a load-test exam with N students (MCQ + optional coding) on a running stack. Writes loadtest/seed.json.
Usage: backend/.venv/bin/python loadtest/seed.py --students 300 [--api http://127.0.0.1:8010]"""
import argparse
import json
import time
from datetime import UTC, datetime, timedelta

import httpx

ap = argparse.ArgumentParser()
ap.add_argument("--api", default="http://127.0.0.1:8010")
ap.add_argument("--students", type=int, default=300)
ap.add_argument("--admin", default="admin@demo-college.edu")
ap.add_argument("--admin-password", default="Admin-Demo-Pass-1")
ap.add_argument("--start-in", type=int, default=5, help="seconds until the batch opens")
a = ap.parse_args()
RUN = str(int(time.time()))[-6:]
c = httpx.Client(base_url=a.api + "/api", timeout=600)
tok = c.post("/auth/login", json={"email": a.admin, "password": a.admin_password}).json()["access_token"]
H = {"Authorization": f"Bearer {tok}"}
d = c.post("/admin/departments", headers=H, json={"code": f"LT{RUN}", "name": "Load test"}).json()
s = c.post("/admin/subjects", headers=H, json={"department_id": d["id"], "code": f"LT{RUN}", "name": "Load", "semester_number": 3}).json()
lab = c.post("/admin/laboratories", headers=H, json={"name": f"LT-Lab-{RUN}", "capacity": a.students}).json()
f = c.post("/admin/faculty", headers=H, json={"email": f"lt{RUN}@demo.edu", "full_name": "LT Faculty", "department_id": d["id"]}).json()
csv = "usn,full_name,email,department_code,semester\n" + "".join(f"LT{RUN}{i:05d},S {i},lt{RUN}_{i}@demo.edu,LT{RUN},3\n" for i in range(a.students))
t = time.time()
com = c.post("/admin/students/import/commit", headers=H, files={"file": ("s.csv", csv.encode(), "text/csv")}, timeout=3600).json()
print(f"imported {com['created']} students in {time.time() - t:.0f}s")
fh = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": f["email"], "password": f["temporary_password"]}).json()["access_token"]}
ids = []
for i in range(12):
    q = c.post("/questions", headers=fh, json={"subject_id": s["id"], "qtype": "mcq", "title": f"Load Q{i}", "marks": 1, "options": [{"text": "a", "is_correct": True}, {"text": "b"}, {"text": "c"}]}).json()
    c.post(f"/questions/{q['id']}/review", headers=fh, json={"action": "approve"})
    ids.append(q["id"])
cq = c.post("/questions", headers=fh, json={"subject_id": s["id"], "qtype": "coding", "title": "Echo the number", "marks": 5, "languages": ["python"],
                                            "test_cases": [{"stdin": "7\n", "expected_stdout": "7\n", "is_hidden": False}, {"stdin": "9\n", "expected_stdout": "9\n"}]}).json()
c.post(f"/questions/{cq['id']}/review", headers=fh, json={"action": "approve"})
e = c.post("/exams", headers=fh, json={"title": f"Load {RUN}", "subject_id": s["id"], "semester_number": 3, "duration_minutes": 120, "late_entry_minutes": 90,
                                         "pools": [{"name": "MCQ", "pick_count": 8, "question_ids": ids}, {"name": "Code", "pick_count": 1, "question_ids": [cq["id"]]}]}).json()
c.post(f"/exams/{e['id']}/schedule/apply", headers=H, json={"laboratory_ids": [lab["id"]], "first_start": (datetime.now(UTC) + timedelta(seconds=a.start_in)).isoformat()}).raise_for_status()
r = c.post(f"/exams/{e['id']}/publish", headers=fh)
r.raise_for_status()
json.dump({"api": a.api, "exam_id": e["id"], "admin": {"email": a.admin, "password": a.admin_password},
           "students": [{"email": x["email"], "password": x["temporary_password"]} for x in com["credentials"]]}, open("loadtest/seed.json", "w"))
print("seed.json written; exam opens in", a.start_in, "s")
