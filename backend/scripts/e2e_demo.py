"""End-to-end demonstration against a RUNNING stack (API + exec workers + Postgres + Docker sandbox).

Scenario (Definition of Done): admin creates dept, imports 100 students; faculty creates a C practical with MCQ +
coding questions and hidden tests; admin schedules; papers are randomised; students log in, write C code, run/submit;
the isolated sandbox grades; a simulated network interruption is recovered; faculty overrides a mark with a reason and
exports results; admin inspects activity.

Usage: python scripts/e2e_demo.py [--api http://127.0.0.1:8010] [--students 100]
Requires the admin created via `python -m app.cli create-admin` (admin@demo-college.edu / Admin-Demo-Pass-1 by default).
"""
import argparse
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx

ap = argparse.ArgumentParser()
ap.add_argument("--api", default="http://127.0.0.1:8010")
ap.add_argument("--students", type=int, default=100)
ap.add_argument("--admin", default="admin@demo-college.edu")
ap.add_argument("--admin-password", default="Admin-Demo-Pass-1")
a = ap.parse_args()
RUN = str(int(time.time()))[-6:]
T0 = time.time()
checks: list[tuple[str, bool]] = []


def check(name: str, ok: bool, extra: str = ""):
    checks.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {extra}", flush=True)


def client():
    return httpx.Client(base_url=a.api + "/api", timeout=60)


def login(c, email, pw):
    r = c.post("/auth/login", json={"email": email, "password": pw})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


adm = client()
AH = login(adm, a.admin, a.admin_password)

# 1. department, subject, lab, faculty
dept = adm.post("/admin/departments", headers=AH, json={"code": f"CSE{RUN}", "name": "Computer Science (demo)"}).json()
subj = adm.post("/admin/subjects", headers=AH, json={"department_id": dept["id"], "code": f"CPL{RUN}", "name": "C Programming Lab", "semester_number": 3}).json()
lab = adm.post("/admin/laboratories", headers=AH, json={"name": f"Lab-{RUN}", "capacity": max(50, a.students)}).json()
fac = adm.post("/admin/faculty", headers=AH, json={"email": f"fac{RUN}@demo.edu", "full_name": "Prof. Demo", "department_id": dept["id"]}).json()
check("admin created department, subject, lab, faculty", all("id" in x for x in (dept, subj, lab, fac)))

# 2. import students (CSV, preview first)
csv = "usn,full_name,email,department_code,semester,section\n" + "".join(
    f"1DM{RUN}{i:03d},Student {i},st{RUN}_{i}@demo.edu,CSE{RUN},3,A\n" for i in range(a.students))
files = {"file": ("students.csv", csv.encode(), "text/csv")}
prev = adm.post("/admin/students/import/preview", headers=AH, files=files).json()
check("CSV preview validates without saving", prev["valid"] == a.students and prev["invalid"] == 0)
t = time.time()
com = adm.post("/admin/students/import/commit", headers=AH, files={"file": ("students.csv", csv.encode(), "text/csv")}, timeout=300).json()
check(f"imported {a.students} students", com["created"] == a.students, f"({time.time() - t:.0f}s)")
creds = {c["usn"]: c for c in com["credentials"]}

# 3. faculty authors questions
fc = client()
c = fc.post("/auth/login", json={"email": fac["email"], "password": fac["temporary_password"]}).json()
FH = {"Authorization": f"Bearer {c['access_token']}"}
fc.post("/auth/change-password", headers=FH, json={"current_password": fac["temporary_password"], "new_password": "Faculty-Pass-12345"})
FH = login(fc, fac["email"], "Faculty-Pass-12345")


def q_create(body):
    r = fc.post("/questions", headers=FH, json={"subject_id": subj["id"], **body})
    r.raise_for_status()
    r2 = fc.post(f"/questions/{r.json()['id']}/review", headers=FH, json={"action": "approve"})
    r2.raise_for_status()
    return r2.json()


mcqs = [q_create({"qtype": "mcq", "title": f"MCQ {i}: which operator gives remainder in C?", "marks": 2, "topic": "operators",
                  "difficulty": "easy", "options": [{"text": "%", "is_correct": True}, {"text": "/"}, {"text": "&"}, {"text": "#"}]}) for i in range(4)]
SOL = {
    "sum": ('Read two integers and print their sum', "#include <stdio.h>\nint main(){int a,b;scanf(\"%d %d\",&a,&b);printf(\"%d\\n\",a+b);return 0;}", [("1 2", "3"), ("10 20", "30"), ("-5 5", "0"), ("100 250", "350")]),
    "max": ('Read two integers and print the larger', "#include <stdio.h>\nint main(){int a,b;scanf(\"%d %d\",&a,&b);printf(\"%d\\n\",a>b?a:b);return 0;}", [("1 2", "2"), ("9 3", "9"), ("-4 -8", "-4"), ("7 7", "7")]),
    "fact": ('Read n and print n factorial', "#include <stdio.h>\nint main(){int n;long long f=1;scanf(\"%d\",&n);for(int i=2;i<=n;i++)f*=i;printf(\"%lld\\n\",f);return 0;}", [("0", "1"), ("5", "120"), ("10", "3628800"), ("1", "1")]),
}
codeq = {}
for key, (title, _sol, cases) in SOL.items():
    codeq[key] = q_create({"qtype": "coding", "title": title, "marks": 10, "topic": "basics", "difficulty": "medium", "languages": ["c", "python"],
                           "test_cases": [{"stdin": i + "\n", "expected_stdout": o + "\n", "is_hidden": n > 0, "weight": 1} for n, (i, o) in enumerate(cases)]})
exam = fc.post("/exams", headers=FH, json={"title": f"C Lab Internal {RUN}", "subject_id": subj["id"], "semester_number": 3, "duration_minutes": 60,
                                              "late_entry_minutes": 30, "instructions": "Answer all questions.", "pools": [
    {"name": "MCQ", "pick_count": 2, "question_ids": [m["id"] for m in mcqs]},
    {"name": "Programs", "pick_count": 1, "question_ids": [q["id"] for q in codeq.values()]}]}).json()
check("faculty created exam with MCQ pool + coding pool", "id" in exam)

# 4. admin schedules (preview then apply), faculty publishes
start = datetime.now(UTC) + timedelta(seconds=3)
body = {"laboratory_ids": [lab["id"]], "first_start": start.isoformat()}
pv = adm.post(f"/exams/{exam['id']}/schedule/preview", headers=AH, json=body).json()
check("schedule preview shows no conflicts", pv["conflicts"] == [] and pv["total_students"] == a.students)
ap_ = adm.post(f"/exams/{exam['id']}/schedule/apply", headers=AH, json=body)
check("schedule applied", ap_.status_code == 201, ap_.text[:120] if ap_.status_code != 201 else "")
pub = fc.post(f"/exams/{exam['id']}/publish", headers=FH)
check("exam published; papers generated", pub.status_code == 200, pub.text[:200] if pub.status_code != 200 else "")
time.sleep(max(0, (start - datetime.now(UTC)).total_seconds()) + 1)

# 5. students sit the exam
order = [f"1DM{RUN}{i:03d}" for i in range(a.students)]
papers_seen = set()
stats = {"submitted": 0, "wrong": 0, "interrupted_recovered": 0}
lat: list[float] = []


def sit(i: int):
    usn = order[i]
    cl = client()
    h = login(cl, creds[usn]["email"], creds[usn]["temporary_password"])
    cl.post("/auth/change-password", headers=h, json={"current_password": creds[usn]["temporary_password"], "new_password": f"NewPass-{usn}-xyz"})
    h = login(cl, creds[usn]["email"], f"NewPass-{usn}-xyz")
    eid = cl.get("/student/exams", headers=h).json()[0]["enrollment_id"]
    t = time.time()
    r = cl.post(f"/student/exams/{eid}/start", headers=h)
    lat.append(time.time() - t)
    r.raise_for_status()
    paper = cl.get(f"/student/exams/{eid}/paper", headers=h).json()
    qs = paper["questions"]
    papers_seen.add(tuple(q["title"] for q in qs))
    items, code_q = [], None
    for q in qs:
        if q["qtype"] == "mcq":
            ok = next(o["id"] for o in q["options"] if o["text"] == "%")
            items.append({"assignment_id": q["assignment_id"], "client_rev": 1, "answer": {"selected": [ok]}})
        else:
            code_q = q
    key = next(k for k, v in SOL.items() if v[0] == code_q["title"])
    wrong = i % 5 == 0
    code = SOL[key][1].replace("a+b", "a-b").replace("a>b?a:b", "a<b?a:b").replace("f*=i", "f+=i") if wrong else SOL[key][1]
    stats["wrong"] += wrong
    # simulated network interruption: the client holds saves offline, then replays them out of order with duplicates
    if i % 10 == 0:
        offline = [{"assignment_id": code_q["assignment_id"], "client_rev": r_, "answer": {"code": f"/* draft {r_} */", "language": "c"}} for r_ in (1, 2, 3)]
        cl.put(f"/student/exams/{eid}/answers", headers=h, json={"items": items + [offline[2], offline[0], offline[1], offline[2]]})
        got = cl.get(f"/student/exams/{eid}/paper", headers=h).json()
        rec = next(q for q in got["questions"] if q["qtype"] == "coding")["answer"]["code"] == "/* draft 3 */"
        stats["interrupted_recovered"] += rec
        items = []
    items.append({"assignment_id": code_q["assignment_id"], "client_rev": 10, "answer": {"code": code, "language": "c"}})
    cl.put(f"/student/exams/{eid}/answers", headers=h, json={"items": items}).raise_for_status()
    run = cl.post(f"/student/exams/{eid}/code/run", headers=h, json={"assignment_id": code_q["assignment_id"], "language": "c", "source": code, "stdin": SOL[key][2][0][0] + "\n"}).json()
    for _ in range(100):
        s = cl.get(f"/student/exams/{eid}/code/submissions/{run['id']}", headers=h).json()
        if s["status"] in ("done", "error"):
            break
        time.sleep(0.5)
    sub = cl.post(f"/student/exams/{eid}/code/submit", headers=h, json={"assignment_id": code_q["assignment_id"], "language": "c", "source": code}).json()
    for _ in range(200):
        s = cl.get(f"/student/exams/{eid}/code/submissions/{sub['id']}", headers=h).json()
        if s["status"] in ("done", "error"):
            break
        time.sleep(0.5)
    r = cl.post(f"/student/exams/{eid}/submit", headers=h, json={"confirm": True})
    stats["submitted"] += r.status_code == 200 and bool(r.json()["receipt"])
    return usn, eid


t = time.time()
with ThreadPoolExecutor(20) as ex:
    done = list(ex.map(sit, range(a.students)))
print(f"      students finished in {time.time() - t:.0f}s; start latency p50={sorted(lat)[len(lat)//2]*1000:.0f}ms max={max(lat)*1000:.0f}ms")
check("every student submitted and got a receipt", stats["submitted"] == a.students, f"({stats['submitted']}/{a.students})")
check("students received different papers", len(papers_seen) >= 10, f"({len(papers_seen)} distinct of {a.students})")
check("offline-replayed answers recovered (highest revision wins)", stats["interrupted_recovered"] == len([i for i in range(a.students) if i % 10 == 0]))

# 6. wait for grading, faculty views results
for _ in range(240):
    res = fc.get(f"/exams/{exam['id']}/results", headers=FH).json()["items"]
    if all(r["final_total"] is not None for r in res):
        break
    time.sleep(2)
tot = [r["final_total"] for r in res]
check("all results graded by the sandbox", all(x is not None for x in tot), f"(avg {sum(x for x in tot if x is not None)/len(tot):.2f}/14)")
correct = [r["final_total"] for k, r in enumerate(res) if k % 5 != 0]
wrongs = [r["final_total"] for k, r in enumerate(res) if k % 5 == 0]
check("correct programs score full marks; wrong ones score less", min(correct) == 14.0 and max(wrongs) < 14.0, f"(correct min={min(correct)}, wrong max={max(wrongs)})")

# 7. override + export + audit
target = res[0]
rev = fc.get(f"/enrollments/{target['enrollment_id']}/review", headers=FH).json()
cq = next(q for q in rev["questions"] if q["qtype"] == "coding")
ov = fc.post(f"/assignments/{cq['assignment_id']}/override", headers=FH, json={"new_marks": 8, "reason": "Style violation: no input validation"})
rev2 = fc.get(f"/enrollments/{target['enrollment_id']}/review", headers=FH).json()
cq2 = next(q for q in rev2["questions"] if q["qtype"] == "coding")
check("override recorded; original automatic marks preserved", ov.status_code == 200 and cq2["auto_marks"] == cq["auto_marks"] and cq2["final_marks"] == 8.0)
csv_out = fc.get(f"/exams/{exam['id']}/results.csv", headers=FH).text
check("CSV export contains all students and the override", csv_out.count("\n") >= a.students + 1 and ",yes" in csv_out)
logs = adm.get("/admin/audit-logs?action=mark_override", headers=AH).json()
check("admin audit log shows the override with reason", any(l["detail"].get("reason", "").startswith("Style") for l in logs))
ev = adm.get(f"/monitor/exams/{exam['id']}/events?limit=1000", headers=AH).json()
types = {e["type"] for e in ev}
check("admin can inspect exam activity events", {"exam_started", "examination_completed", "code_run", "code_submit"} <= types, f"({sorted(types)})")
snap = adm.get("/monitor/overview", headers=AH).json()
check("monitoring overview reachable", "execution_queue" in snap)
print(f"\n{sum(ok for _, ok in checks)}/{len(checks)} checks passed in {time.time() - T0:.0f}s")
sys.exit(0 if all(ok for _, ok in checks) else 1)
