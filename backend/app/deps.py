import uuid

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .db import get_db
from .models import AuthSession, Faculty, Role, Student, User
from .security import decode_access_token
from .services.timing import _aware, utcnow

bearer = HTTPBearer(auto_error=False)


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                     db: Session = Depends(get_db)) -> User:
    if creds is None:
        raise HTTPException(401, "Not authenticated")
    try:
        payload = decode_access_token(creds.credentials)
        uid, sid = uuid.UUID(payload["sub"]), uuid.UUID(payload["sid"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(401, "Invalid or expired token")
    sess = db.get(AuthSession, sid)
    if not sess or sess.revoked or sess.user_id != uid or _aware(sess.expires_at) < utcnow():
        raise HTTPException(401, "Session revoked or expired")
    user = db.get(User, uid)
    if not user or not user.is_active:
        raise HTTPException(401, "Account disabled")
    return user


def require_roles(*roles: Role):
    def dep(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Insufficient permissions")
        return user
    return dep


admin_only = require_roles(Role.admin)
staff = require_roles(Role.admin, Role.faculty)
student_only = require_roles(Role.student)


def current_student(user: User = Depends(student_only), db: Session = Depends(get_db)) -> Student:
    st = db.query(Student).filter(Student.user_id == user.id).one_or_none()
    if not st:
        raise HTTPException(403, "No student profile")
    return st


def faculty_profile(db: Session, user: User) -> Faculty | None:
    return db.query(Faculty).filter(Faculty.user_id == user.id).one_or_none()


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None
