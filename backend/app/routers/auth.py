import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import get_settings
from ..db import SessionLocal, get_db
from ..deps import get_current_user
from ..mailer import send_mail
from ..models import AuthSession, PasswordReset, User
from ..security import create_access_token, hash_password, new_opaque_token, sha256, verify_password, verify_password_async
from ..services.audit import audit
from ..services.timing import _aware, utcnow

router = APIRouter(prefix="/auth", tags=["auth"])
_DUMMY_HASH = hash_password("dummy-timing-equalizer")
MAX_FAILED = 8
LOCK_MIN = 15


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: str
    must_change_password: bool


class RefreshIn(BaseModel):
    refresh_token: str


class ChangePwIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=200)


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str
    new_password: str = Field(min_length=10, max_length=200)


def _issue(db: Session, user: User, request: Request) -> TokenOut:
    s = get_settings()
    refresh = new_opaque_token()
    sess = AuthSession(user_id=user.id, refresh_hash=sha256(refresh),
                       expires_at=utcnow() + timedelta(days=s.refresh_token_days),
                       user_agent=(request.headers.get("user-agent") or "")[:300],
                       ip=request.client.host if request.client else None)
    db.add(sess)
    db.flush()
    return TokenOut(access_token=create_access_token(str(user.id), user.role.value, str(sess.id)),
                    refresh_token=refresh, role=user.role.value, must_change_password=user.must_change_password)


def _lookup_user(email: str):
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == email).one_or_none()
        if not u:
            return None
        return {"id": u.id, "hash": u.password_hash, "locked_until": u.locked_until}


def _finish_login(user_id, good: bool, request: Request) -> TokenOut:
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if not good:
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILED:
                user.locked_until = utcnow() + timedelta(minutes=LOCK_MIN)
                user.failed_logins = 0
                audit(db, user.id, "account_locked", "user", user.id, request=request)
            db.commit()
            raise HTTPException(401, "Invalid email or password")
        if not user.is_active:
            raise HTTPException(403, "Account disabled")
        user.failed_logins = 0
        user.locked_until = None
        out = _issue(db, user, request)
        audit(db, user.id, "login", "user", user.id, request=request)
        db.commit()
        return out


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, request: Request):
    """async + dedicated hash executor: a login storm queues in the executor, holding neither a request thread
    nor a DB connection while it waits (found by load test: the sync version exhausted the connection pool)."""
    s = get_settings()
    ip = request.client.host if request.client else "?"
    email = body.email.lower()
    await run_in_threadpool(ratelimit.check, f"login:ip:{ip}", s.login_rate_limit_per_min * 10)
    await run_in_threadpool(ratelimit.check, f"login:acct:{email}", s.login_rate_limit_per_min)
    info = await run_in_threadpool(_lookup_user, email)
    if not info:
        await verify_password_async(body.password, _DUMMY_HASH)   # equalise timing
        raise HTTPException(401, "Invalid email or password")
    if info["locked_until"] and _aware(info["locked_until"]) > utcnow():
        raise HTTPException(423, "Account temporarily locked. Try again later.")
    good = await verify_password_async(body.password, info["hash"])
    return await run_in_threadpool(_finish_login, info["id"], good, request)


@router.post("/refresh", response_model=TokenOut)
def refresh(body: RefreshIn, request: Request, db: Session = Depends(get_db)):
    sess = db.query(AuthSession).filter(AuthSession.refresh_hash == sha256(body.refresh_token)).one_or_none()
    if not sess or sess.revoked or _aware(sess.expires_at) < utcnow():
        # reuse of a rotated token => revoke nothing extra here, simply refuse
        raise HTTPException(401, "Invalid refresh token")
    user = db.get(User, sess.user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "Account disabled")
    sess.revoked = True  # rotation
    out = _issue(db, user, request)
    db.commit()
    return out


@router.post("/logout", status_code=204)
def logout(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..deps import bearer  # noqa
    from ..security import decode_access_token
    token = request.headers["authorization"].split(" ", 1)[1]
    sid = uuid.UUID(decode_access_token(token)["sid"])
    sess = db.get(AuthSession, sid)
    if sess:
        sess.revoked = True
    db.commit()


@router.post("/logout-all", status_code=204)
def logout_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(AuthSession).filter(AuthSession.user_id == user.id).update({"revoked": True})
    db.commit()


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"id": str(user.id), "email": user.email, "full_name": user.full_name, "role": user.role.value,
            "must_change_password": user.must_change_password}


@router.post("/change-password", status_code=204)
def change_password(body: ChangePwIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password incorrect")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    db.query(AuthSession).filter(AuthSession.user_id == user.id).update({"revoked": True})
    audit(db, user.id, "password_changed", "user", user.id)
    db.commit()


@router.post("/forgot-password", status_code=202)
def forgot_password(body: ForgotIn, request: Request, db: Session = Depends(get_db)):
    ratelimit.check(f"forgot:{request.client.host if request.client else '?'}", 10)
    user = db.query(User).filter(User.email == body.email.lower()).one_or_none()
    if user and user.is_active:
        tok = new_opaque_token()
        db.add(PasswordReset(user_id=user.id, token_hash=sha256(tok), expires_at=utcnow() + timedelta(hours=1)))
        db.commit()
        send_mail(user.email, "Orqo password reset", f"Reset token (valid 1h): {tok}")
    return {"detail": "If the account exists, reset instructions were sent."}  # no enumeration


@router.post("/reset-password", status_code=204)
def reset_password(body: ResetIn, db: Session = Depends(get_db)):
    pr = db.query(PasswordReset).filter(PasswordReset.token_hash == sha256(body.token)).one_or_none()
    if not pr or pr.used or _aware(pr.expires_at) < utcnow():
        raise HTTPException(400, "Invalid or expired reset token")
    user = db.get(User, pr.user_id)
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.locked_until = None
    pr.used = True
    db.query(AuthSession).filter(AuthSession.user_id == user.id).update({"revoked": True})
    audit(db, user.id, "password_reset", "user", user.id)
    db.commit()
