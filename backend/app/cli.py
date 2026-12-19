"""Bootstrap CLI: python -m app.cli create-admin --email ... --name ... --institution ...
Password is read from ORQO_ADMIN_PASSWORD or prompted; never passed on the command line."""
import argparse
import getpass
import os

from .db import SessionLocal
from .models import Institution, Role, User
from .security import hash_password


def create_admin(email: str, name: str, institution: str, password: str) -> None:
    if len(password) < 10:
        raise SystemExit("password must be at least 10 characters")
    db = SessionLocal()
    inst = db.query(Institution).filter(Institution.name == institution).one_or_none()
    if not inst:
        inst = Institution(name=institution)
        db.add(inst)
        db.flush()
    if db.query(User).filter(User.email == email.lower()).first():
        raise SystemExit("user already exists")
    db.add(User(institution_id=inst.id, email=email.lower(), full_name=name, role=Role.admin,
                password_hash=hash_password(password)))
    db.commit()
    print(f"admin {email} created for {institution}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-admin")
    c.add_argument("--email", required=True)
    c.add_argument("--name", required=True)
    c.add_argument("--institution", required=True)
    a = ap.parse_args()
    pw = os.environ.get("ORQO_ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
    create_admin(a.email, a.name, a.institution, pw)


if __name__ == "__main__":
    main()
