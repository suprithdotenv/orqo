from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import get_settings

_s = get_settings()
_kwargs = {}
if _s.database_url.startswith("sqlite"):
    _kwargs["connect_args"] = {"check_same_thread": False}
else:
    _kwargs.update(pool_size=25, max_overflow=15, pool_timeout=20, pool_pre_ping=True)
engine = create_engine(_s.database_url, **_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db():
    """Async generator dependency on purpose: FastAPI runs *sync* generator teardown in the request thread pool,
    so under load a saturated pool delays connection release and starves everything (found in load testing).
    Session creation and close() are cheap and non-blocking enough to run on the event loop."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
