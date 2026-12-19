"""Fixed-window rate limiter. Redis when REDIS_URL is set, else in-process (single node only)."""
import threading
import time

from fastapi import HTTPException

from .config import get_settings

_lock = threading.Lock()
_mem: dict[str, tuple[int, int]] = {}
_redis = None


def _get_redis():
    global _redis
    url = get_settings().redis_url
    if not url:
        return None
    if _redis is None:
        import redis
        _redis = redis.Redis.from_url(url, socket_timeout=0.5)
    return _redis


def check(key: str, limit: int, window_s: int = 60) -> None:
    bucket = int(time.time() // window_s)
    r = _get_redis()
    if r is not None:
        try:
            k = f"rl:{key}:{bucket}"
            n = r.incr(k)
            if n == 1:
                r.expire(k, window_s + 1)
            if n > limit:
                raise HTTPException(429, "Too many requests")
            return
        except HTTPException:
            raise
        except Exception:  # redis down: degrade to in-memory rather than fail exams
            pass
    with _lock:
        b, n = _mem.get(key, (bucket, 0))
        if b != bucket:
            b, n = bucket, 0
        n += 1
        _mem[key] = (b, n)
        if len(_mem) > 50000:
            _mem.clear()
    if n > limit:
        raise HTTPException(429, "Too many requests")


def reset() -> None:
    with _lock:
        _mem.clear()
