import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError as SATimeoutError

from .config import get_settings
from .db import engine
from .routers import admin, auth, documents, exams, monitor, questions, results, student_exam

log = logging.getLogger("orqo")
s = get_settings()
@asynccontextmanager
async def lifespan(_: FastAPI):
    import anyio.to_thread
    anyio.to_thread.current_default_thread_limiter().total_tokens = 64   # default is 40
    yield


app = FastAPI(lifespan=lifespan, title="Orqo Practical Examination Platform", version="0.1.0",
              docs_url=None if s.is_prod else "/docs", redoc_url=None, openapi_url=None if s.is_prod else "/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in s.cors_origins.split(",") if o.strip()],
                   allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type"],
                   allow_credentials=False, max_age=600)


_inflight = asyncio.Semaphore(s.max_inflight_requests)


@app.middleware("http")
async def admission_control(request: Request, call_next):
    """Backpressure: at most N requests execute at once (N <= DB pool), the rest wait on the event loop WITHOUT
    holding a DB connection; if they wait too long they get a clean 503 + Retry-After (clients retry; autosave does).
    Load testing showed that without this, a synchronized burst turned into pool-timeout 500s."""
    if request.url.path.endswith("/monitor/stream"):
        return await call_next(request)
    try:
        await asyncio.wait_for(_inflight.acquire(), timeout=s.admission_wait_seconds)
    except asyncio.TimeoutError:
        return JSONResponse({"detail": "Server busy, please retry"}, status_code=503, headers={"Retry-After": "2"})
    try:
        return await call_next(request)
    finally:
        _inflight.release()


@app.exception_handler(SATimeoutError)
async def pool_timeout(request: Request, exc: SATimeoutError):
    return JSONResponse({"detail": "Server busy, please retry"}, status_code=503, headers={"Retry-After": "2"})


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("Cache-Control", "no-store")
    return resp


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse({"detail": "Internal server error"}, status_code=500)


for r in (auth.router, admin.router, questions.router, documents.router, exams.router, student_exam.router,
          results.router, monitor.router):
    app.include_router(r, prefix="/api")


@app.get("/api/health")
def health():
    try:
        with engine.connect() as c:
            c.execute(text("select 1"))
        return {"status": "ok"}
    except Exception:
        return JSONResponse({"status": "db_unavailable"}, status_code=503)
