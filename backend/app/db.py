"""Database engine, session factory and the UTC datetime column type.

SQLite in the prototype; the models use only portable types so PostgreSQL works too.
"""
from collections.abc import Iterator
from datetime import UTC, datetime

from sqlalchemy import DateTime, Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from app import config


class Base(DeclarativeBase):
    pass


class UTCDateTime(TypeDecorator):
    """Store naive UTC, return aware UTC.

    SQLite drops tzinfo, which would make stored values naive and break comparisons
    with aware datetimes. Normalising here keeps every datetime in the app aware.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime given; use aware UTC")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect):
        return value.replace(tzinfo=UTC) if value is not None else None


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        # Threads share the file; timeout makes a second writer wait for the lock
        # instead of failing at once (see services/sync.handle_on_status).
        return create_engine(url, connect_args={"check_same_thread": False, "timeout": 15})
    return create_engine(url)


engine = make_engine(config.DATABASE_URL)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


def init_db() -> None:
    # Prototype: create tables directly. Production would use Alembic migrations.
    import app.models  # noqa: F401  (registers the tables on Base)

    Base.metadata.create_all(engine)
