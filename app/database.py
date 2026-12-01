import logging
import time
from pathlib import Path
from typing import Generator

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import declarative_base, sessionmaker, Session

from app.config import settings

logger = logging.getLogger(__name__)

database_url = settings.DATABASE_URL.get_secret_value().strip()
if database_url.startswith("postgres://"):
    database_url = "postgresql+psycopg://" + database_url[len("postgres://"):]
elif database_url.startswith("postgresql://"):
    database_url = "postgresql+psycopg://" + database_url[len("postgresql://"):]
elif database_url.startswith("postgresql+psycopg2://"):
    database_url = "postgresql+psycopg://" + database_url[len("postgresql+psycopg2://"):]

engine: Engine = create_engine(
    database_url,
    echo=settings.DB_ECHO,
    pool_pre_ping=settings.DB_POOL_PRE_PING,
    pool_recycle=settings.DB_POOL_RECYCLE,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_timeout=settings.DB_POOL_TIMEOUT,
    connect_args={"connect_timeout": 5, "application_name": "sat"},
)


@event.listens_for(engine, "before_cursor_execute")
def _start_query_timer(_conn, _cursor, _statement, _parameters, context, _executemany):
    context._sat_query_started_at = time.perf_counter()


@event.listens_for(engine, "after_cursor_execute")
def _log_query_duration(_conn, _cursor, statement, _parameters, context, _executemany):
    started_at = getattr(context, "_sat_query_started_at", None)
    if started_at is not None:
        logger.info("db.query duration_ms=%.1f sql=%s", (time.perf_counter() - started_at) * 1000,
                    " ".join(statement.split())[:160])

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def verify_database_ready() -> None:
    """Fail startup on an unavailable PostgreSQL database or unapplied migrations."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            table_names = set(inspect(connection).get_table_names())
            if "alembic_version" not in table_names:
                raise RuntimeError("PostgreSQL schema is not initialized; run `alembic upgrade head`.")

            from app.models import Base as ModelBase

            missing_tables = sorted(set(ModelBase.metadata.tables) - table_names)
            if missing_tables:
                raise RuntimeError("PostgreSQL schema is out of date; run `alembic upgrade head`.")

            version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
            alembic_config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            expected_version = ScriptDirectory.from_config(alembic_config).get_current_head()
            if version != expected_version:
                raise RuntimeError("PostgreSQL schema is out of date; run `alembic upgrade head`.")
    except RuntimeError:
        raise
    except SQLAlchemyError as exc:
        logger.exception("PostgreSQL readiness check failed (%s)", type(exc).__name__)
        raise RuntimeError("Unable to connect to PostgreSQL. Verify DATABASE_URL and server availability.") from None


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
