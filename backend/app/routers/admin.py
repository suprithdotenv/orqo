import csv
import io
import re
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..access import dept_for, lab_for
from ..db import get_db
from ..deps import admin_only, staff
from ..models import AuditLog, Department, Faculty, Laboratory, Role, Semester, Student, Subject, User
from ..security import generate_password, hash_password
from ..services.audit import audit

router = APIRouter(prefix="/admin", tags=["admin"])
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class DeptIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)


class SemIn(BaseModel):
    department_id: uuid.UUID
    academic_year: str = Field(pattern=r"^\d{4}-\d{2}$")
    number: int = Field(ge=1, le=12)


class SubjectIn(BaseModel):
    department_id: uuid.UUID
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=200)
    semester_number: int | None = Field(default=None, ge=1, le=12)


class LabIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    capacity: int = Field(ge=1, le=5000)


class FacultyIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    department_id: uuid.UUID


def _conflict(db: Session, msg: str):
    db.rollback()
    raise HTTPException(409, msg)


@router.post("/departments", status_code=201)
def create_dept(body: DeptIn, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    d = Department(institution_id=user.institution_id, code=body.code.strip().upper(), name=body.name.strip())
    db.add(d)
    try:
        db.flush()
    except IntegrityError:
        _conflict(db, "Department code already exists")
    audit(db, user.id, "department_created", "department", d.id, {"code": d.code}, request)
    db.commit()
    return {"id": d.id, "code": d.code, "name": d.name}


@router.get("/departments")
def list_depts(user: User = Depends(staff), db: Session = Depends(get_db)):
    rows = db.query(Department).filter(Department.institution_id == user.institution_id).order_by(Department.code).all()
    return [{"id": d.id, "code": d.code, "name": d.name} for d in rows]


@router.post("/semesters", status_code=201)
def create_sem(body: SemIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    dept_for(db, user, body.department_id)
    s = Semester(**body.model_dump())
    db.add(s)
    try:
        db.commit()
    except IntegrityError:
        _conflict(db, "Semester already exists")
    return {"id": s.id}


@router.get("/semesters")
def list_sems(department_id: uuid.UUID, user: User = Depends(staff), db: Session = Depends(get_db)):
    dept_for(db, user, department_id)
    rows = db.query(Semester).filter(Semester.department_id == department_id).order_by(Semester.number).all()
    return [{"id": s.id, "academic_year": s.academic_year, "number": s.number} for s in rows]


@router.post("/subjects", status_code=201)
def create_subject(body: SubjectIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    dept_for(db, user, body.department_id)
    s = Subject(**body.model_dump())
    db.add(s)
    try:
        db.commit()
    except IntegrityError:
        _conflict(db, "Subject code already exists in this department")
    return {"id": s.id}


@router.get("/subjects")
def list_subjects(department_id: uuid.UUID | None = None, user: User = Depends(staff), db: Session = Depends(get_db)):
    q = db.query(Subject).join(Department).filter(Department.institution_id == user.institution_id)
    if department_id:
        q = q.filter(Subject.department_id == department_id)
    return [{"id": s.id, "code": s.code, "name": s.name, "department_id": s.department_id,
             "semester_number": s.semester_number} for s in q.order_by(Subject.code).all()]


@router.post("/laboratories", status_code=201)
def create_lab(body: LabIn, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    lab = Laboratory(institution_id=user.institution_id, name=body.name.strip(), capacity=body.capacity)
    db.add(lab)
    try:
        db.flush()
    except IntegrityError:
        _conflict(db, "Laboratory name already exists")
    audit(db, user.id, "laboratory_created", "laboratory", lab.id, body.model_dump(), request)
    db.commit()
    return {"id": lab.id}


@router.put("/laboratories/{lab_id}")
def update_lab(lab_id: uuid.UUID, body: LabIn, request: Request, user: User = Depends(admin_only),
               db: Session = Depends(get_db)):
    lab = lab_for(db, user, lab_id)
    audit(db, user.id, "laboratory_updated", "laboratory", lab.id,
          {"before": {"name": lab.name, "capacity": lab.capacity}, "after": body.model_dump()}, request)
    lab.name, lab.capacity = body.name.strip(), body.capacity
    db.commit()
    return {"id": lab.id}


@router.get("/laboratories")
def list_labs(user: User = Depends(staff), db: Session = Depends(get_db)):
    rows = db.query(Laboratory).filter(Laboratory.institution_id == user.institution_id).order_by(Laboratory.name).all()
    return [{"id": l.id, "name": l.name, "capacity": l.capacity} for l in rows]


@router.post("/faculty", status_code=201)
def create_faculty(body: FacultyIn, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    dept_for(db, user, body.department_id)
    pw = generate_password()
    u = User(institution_id=user.institution_id, email=body.email.lower(), full_name=body.full_name,
             role=Role.faculty, password_hash=hash_password(pw), must_change_password=True)
    db.add(u)
    try:
        db.flush()
    except IntegrityError:
        _conflict(db, "Email already registered")
    db.add(Faculty(user_id=u.id, department_id=body.department_id))
    audit(db, user.id, "faculty_created", "user", u.id, {"email": u.email}, request)
    db.commit()
    return {"id": u.id, "email": u.email, "temporary_password": pw}  # shown once


@router.get("/faculty")
def list_faculty(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    rows = db.query(Faculty).join(User, Faculty.user_id == User.id).filter(User.institution_id == user.institution_id).all()
    return [{"id": f.id, "user_id": f.user_id, "email": f.user.email, "full_name": f.user.full_name,
             "department_id": f.department_id, "is_active": f.user.is_active} for f in rows]


@router.post("/users/{user_id}/reset-password")
def admin_reset_password(user_id: uuid.UUID, request: Request, user: User = Depends(admin_only),
                         db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u or u.institution_id != user.institution_id:
        raise HTTPException(404, "User not found")
    pw = generate_password()
    u.password_hash = hash_password(pw)
    u.must_change_password = True
    from ..models import AuthSession
    db.query(AuthSession).filter(AuthSession.user_id == u.id).update({"revoked": True})
    audit(db, user.id, "password_reset_by_admin", "user", u.id, request=request)
    db.commit()
    return {"temporary_password": pw}


@router.post("/users/{user_id}/active")
def set_active(user_id: uuid.UUID, active: bool, request: Request, user: User = Depends(admin_only),
               db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u or u.institution_id != user.institution_id:
        raise HTTPException(404, "User not found")
    if u.id == user.id:
        raise HTTPException(400, "Cannot change your own status")
    u.is_active = active
    if not active:
        from ..models import AuthSession
        db.query(AuthSession).filter(AuthSession.user_id == u.id).update({"revoked": True})
    audit(db, user.id, "user_activated" if active else "user_deactivated", "user", u.id, request=request)
    db.commit()
    return {"id": u.id, "is_active": u.is_active}


# ---------------- students ----------------
REQUIRED = ["usn", "full_name", "email", "department_code", "semester"]


def parse_students_csv(db: Session, user: User, raw: bytes) -> dict:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "CSV must be UTF-8")
    rdr = csv.DictReader(io.StringIO(text))
    if not rdr.fieldnames:
        raise HTTPException(400, "CSV is empty")
    headers = [h.strip().lower() for h in rdr.fieldnames]
    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        raise HTTPException(400, f"Missing columns: {', '.join(missing)}")
    depts = {d.code: d for d in db.query(Department).filter(Department.institution_id == user.institution_id)}
    existing_usn = set(db.scalars(select(Student.usn)))
    existing_email = set(db.scalars(select(User.email)))
    seen_usn: set[str] = set()
    seen_email: set[str] = set()
    rows = []
    for i, raw_row in enumerate(rdr, start=2):
        row = {k.strip().lower(): (v or "").strip() for k, v in raw_row.items() if k}
        errs = []
        for c in REQUIRED:
            if not row.get(c):
                errs.append(f"missing {c}")
        usn = row.get("usn", "").upper()
        email = row.get("email", "").lower()
        if email and not EMAIL_RE.match(email):
            errs.append("invalid email")
        if usn and usn in existing_usn:
            errs.append("USN already exists")
        if usn and usn in seen_usn:
            errs.append("duplicate USN in file")
        if email and email in existing_email:
            errs.append("email already registered")
        if email and email in seen_email:
            errs.append("duplicate email in file")
        dept = depts.get(row.get("department_code", "").upper())
        if row.get("department_code") and not dept:
            errs.append(f"unknown department '{row['department_code']}'")
        sem = None
        try:
            sem = int(row.get("semester", ""))
            if not 1 <= sem <= 12:
                raise ValueError
        except ValueError:
            if row.get("semester"):
                errs.append("semester must be 1-12")
        seen_usn.add(usn)
        seen_email.add(email)
        rows.append({"line": i, "usn": usn, "full_name": row.get("full_name", ""), "email": email,
                     "department_code": row.get("department_code", "").upper(), "semester": sem,
                     "section": row.get("section") or None, "errors": errs,
                     "_dept": dept.id if dept else None})
    return {"rows": rows}


@router.post("/students/import/preview")
async def import_preview(file: UploadFile = File(...), user: User = Depends(admin_only), db: Session = Depends(get_db)):
    raw = await file.read(2_000_001)
    if len(raw) > 2_000_000:
        raise HTTPException(413, "CSV too large (max 2 MB)")
    res = parse_students_csv(db, user, raw)
    bad = sum(1 for r in res["rows"] if r["errors"])
    for r in res["rows"]:
        r.pop("_dept")
    return {"total": len(res["rows"]), "valid": len(res["rows"]) - bad, "invalid": bad, "rows": res["rows"]}


@router.post("/students/import/commit")
async def import_commit(request: Request, skip_invalid: bool = Query(False), file: UploadFile = File(...),
                        user: User = Depends(admin_only), db: Session = Depends(get_db)):
    raw = await file.read(2_000_001)
    if len(raw) > 2_000_000:
        raise HTTPException(413, "CSV too large (max 2 MB)")
    res = parse_students_csv(db, user, raw)
    bad = [r for r in res["rows"] if r["errors"]]
    if bad and not skip_invalid:
        raise HTTPException(422, f"{len(bad)} invalid rows; fix them or pass skip_invalid=true")
    creds = []
    for r in res["rows"]:
        if r["errors"]:
            continue
        pw = generate_password()
        u = User(institution_id=user.institution_id, email=r["email"], full_name=r["full_name"],
                 role=Role.student, password_hash=hash_password(pw), must_change_password=True)
        db.add(u)
        db.flush()
        db.add(Student(user_id=u.id, usn=r["usn"], department_id=r["_dept"], semester_number=r["semester"],
                       section=r["section"]))
        creds.append({"usn": r["usn"], "email": r["email"], "temporary_password": pw})
    audit(db, user.id, "students_imported", "student", None,
          {"created": len(creds), "skipped": len(bad)}, request)
    try:
        db.commit()
    except IntegrityError:
        _conflict(db, "Import conflicted with concurrent changes; retry")
    return {"created": len(creds), "skipped": len(bad), "credentials": creds}


@router.get("/students")
def list_students(department_id: uuid.UUID | None = None, semester: int | None = None, q: str | None = None,
                  limit: int = Query(200, le=1000), offset: int = 0,
                  user: User = Depends(staff), db: Session = Depends(get_db)):
    qs = (db.query(Student).join(User, Student.user_id == User.id)
          .filter(User.institution_id == user.institution_id))
    if department_id:
        qs = qs.filter(Student.department_id == department_id)
    if semester:
        qs = qs.filter(Student.semester_number == semester)
    if q:
        qs = qs.filter(Student.usn.ilike(f"%{q}%") | User.full_name.ilike(f"%{q}%"))
    total = qs.count()
    rows = qs.order_by(Student.usn).offset(offset).limit(limit).all()
    return {"total": total, "items": [{"id": s.id, "user_id": s.user_id, "usn": s.usn, "full_name": s.user.full_name,
                                       "email": s.user.email, "department_id": s.department_id,
                                       "semester": s.semester_number, "section": s.section,
                                       "is_active": s.user.is_active} for s in rows]}


@router.get("/audit-logs")
def audit_logs(action: str | None = None, limit: int = Query(100, le=500), offset: int = 0,
               user: User = Depends(admin_only), db: Session = Depends(get_db)):
    qs = (db.query(AuditLog, User.email).outerjoin(User, AuditLog.actor_id == User.id)
          .filter((User.institution_id == user.institution_id) | (AuditLog.actor_id.is_(None))))
    if action:
        qs = qs.filter(AuditLog.action == action)
    rows = qs.order_by(AuditLog.id.desc()).offset(offset).limit(limit).all()
    return [{"id": a.id, "actor": email, "action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id,
             "detail": a.detail, "ip": a.ip, "created_at": a.created_at} for a, email in rows]
