import os
import subprocess
import sys
import tempfile
import uuid
from datetime import UTC, datetime, timedelta

_tmp = tempfile.mkdtemp(prefix="orqo-test-")
os.environ.setdefault("DATABASE_URL", os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_tmp}/test.db"))
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["STORAGE_LOCAL_DIR"] = f"{_tmp}/storage"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-123"
os.environ["REDIS_URL"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import ratelimit  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (Department, Faculty, Institution, Laboratory, Role, Student, Subject, User)  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.services.execution import CaseOutcome, ExecResult  # noqa: E402

PW = "Passw0rd!Passw0rd"
PW_HASH = hash_password(PW)  # hashed once: argon2 is deliberately slow


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture(autouse=True)
def _clean():
    ratelimit.reset()
    with engine.begin() as c:
        for t in reversed(Base.metadata.sorted_tables):
            c.execute(t.delete())
    yield


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


def login(client, email, password=PW):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


class World:
    pass


@pytest.fixture
def world(client, db):
    w = World()
    inst = Institution(name="Test College")
    db.add(inst)
    db.flush()
    dept = Department(institution_id=inst.id, code="CSE", name="Computer Science")
    db.add(dept)
    db.flush()
    mk = lambda email, name, role: User(institution_id=inst.id, email=email, full_name=name, role=role,  # noqa: E731
                                        password_hash=hash_password(PW))
    admin, fac_u, fac2_u = mk("admin@t.edu", "Admin", Role.admin), mk("fac@t.edu", "Fac", Role.faculty), mk("fac2@t.edu", "Fac2", Role.faculty)
    db.add_all([admin, fac_u, fac2_u])
    db.flush()
    fac = Faculty(user_id=fac_u.id, department_id=dept.id)
    fac2 = Faculty(user_id=fac2_u.id, department_id=dept.id)
    db.add_all([fac, fac2])
    subj = Subject(department_id=dept.id, code="CPL", name="C Programming Lab", semester_number=3)
    lab = Laboratory(institution_id=inst.id, name="Lab 1", capacity=100)
    db.add_all([subj, lab])
    db.commit()
    w.inst, w.dept, w.subject, w.lab, w.fac, w.fac2 = inst, dept, subj, lab, fac, fac2
    w.admin_h = login(client, "admin@t.edu")
    w.fac_h = login(client, "fac@t.edu")
    w.fac2_h = login(client, "fac2@t.edu")
    w.make_students = lambda n, sem=3: _students(db, w, n, sem)
    w.student_h = lambda email: login(client, email)
    return w


def _students(db, w, n, sem):
    out = []
    for i in range(n):
        u = User(institution_id=w.inst.id, email=f"s{i}@t.edu", full_name=f"Student {i}", role=Role.student,
                 password_hash=PW_HASH)
        db.add(u)
        db.flush()
        st = Student(user_id=u.id, usn=f"1AB21CS{i:03d}", department_id=w.dept.id, semester_number=sem)
        db.add(st)
        out.append((u, st))
    db.commit()
    return out


class LocalPythonBackend:
    """TEST-ONLY stand-in for the sandbox: runs Python source locally with a timeout."""

    def run(self, language, source, stdins):
        assert language == "python"
        res = ExecResult(True)
        try:
            compile(source, "main.py", "exec")
        except SyntaxError as e:
            return ExecResult(False, f"SyntaxError: {e}")
        for sin in stdins:
            try:
                p = subprocess.run([sys.executable, "-I", "-c", source], input=sin.encode(), capture_output=True, timeout=5)
                res.cases.append(CaseOutcome("ok" if p.returncode == 0 else "runtime_error", p.stdout.decode(),
                                             p.stderr.decode(), p.returncode))
            except subprocess.TimeoutExpired:
                res.cases.append(CaseOutcome("time_or_memory_limit"))
        return res


@pytest.fixture
def worker(db, monkeypatch):
    from app.workers import exec_worker
    monkeypatch.setattr(exec_worker, "get_backend", lambda: LocalPythonBackend())

    def drain():
        s = SessionLocal()
        try:
            while exec_worker.run_one(s):
                pass
        finally:
            s.close()
    return drain


def past(minutes=5):
    return datetime.now(UTC) - timedelta(minutes=minutes)
