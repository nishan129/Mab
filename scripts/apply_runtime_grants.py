"""Apply the reviewed runtime privilege allowlist after Alembic migrations."""
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from app.config import settings
from app.db_url import normalize_database_url


def main() -> None:
    script = Path(__file__).resolve().parent / "sql" / "grant_sat_runtime.sql"
    sql = script.read_text(encoding="utf-8")
    engine = create_engine(
        normalize_database_url(settings.require_migration_database_url()),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"connect_timeout": 5, "application_name": "sat-runtime-grants"},
    )
    raw_connection = None
    try:
        raw_connection = engine.raw_connection()
        with raw_connection.cursor() as cursor:
            cursor.execute(sql)
        raw_connection.commit()
    except Exception as exc:
        if raw_connection is not None:
            raw_connection.rollback()
        raise RuntimeError(
            f"Could not apply the SAT runtime privilege allowlist ({type(exc).__name__})"
        ) from None
    finally:
        if raw_connection is not None:
            raw_connection.close()
        engine.dispose()


if __name__ == "__main__":
    main()
