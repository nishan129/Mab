import logging
from pathlib import Path
from typing import Generator

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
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
    connect_args={"connect_timeout": 5, "application_name": "sat-gaming-api"},
)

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
    except SQLAlchemyError:
        logger.error("PostgreSQL readiness check failed. Verify DATABASE_URL, credentials, and server availability.")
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
