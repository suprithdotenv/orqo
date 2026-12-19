import asyncio
import hashlib
import os
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from .config import get_settings

# OWASP minimum argon2id profile (19 MiB, t=2, p=1). Hashes embed their parameters, so older hashes still verify.
_ph = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
# Bound concurrent hashing to the CPU count: excess logins queue here instead of thrashing CPU/RAM.
_hash_slots = threading.BoundedSemaphore(os.cpu_count() or 2)


# Dedicated executor so a burst of logins queues HERE and does not occupy the request thread pool
# (which would starve every other endpoint while holding DB connections).
HASH_EXECUTOR = ThreadPoolExecutor(max_workers=os.cpu_count() or 2, thread_name_prefix="argon2")


async def verify_password_async(pw: str, hashed: str) -> bool:
    return await asyncio.get_running_loop().run_in_executor(HASH_EXECUTOR, verify_password, pw, hashed)


def hash_password(pw: str) -> str:
    with _hash_slots:
        return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        with _hash_slots:
            return _ph.verify(hashed, pw)
    except (VerifyMismatchError, Exception):
        return False


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def new_opaque_token() -> str:
    return secrets.token_urlsafe(48)


def create_access_token(user_id: str, role: str, session_id: str) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": user_id, "role": role, "sid": session_id, "iat": now,
         "exp": now + timedelta(minutes=s.access_token_minutes), "typ": "access"},
        s.jwt_secret, algorithm="HS256")


def decode_access_token(token: str) -> dict:
    payload = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    if payload.get("typ") != "access":
        raise jwt.InvalidTokenError("wrong token type")
    return payload


def generate_password(n: int = 10) -> str:
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(n))
