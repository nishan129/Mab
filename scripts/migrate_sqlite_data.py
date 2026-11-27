"""Copy legacy SQLite application rows into an already migrated PostgreSQL DB.

Run after configuring DATABASE_URL and applying `alembic upgrade head`:
    python -m scripts.migrate_sqlite_data path/to/sat_app.db

The destination must be empty. Source rows are read-only; the script does not
delete or modify the SQLite file.
"""
import argparse
from pathlib import Path

from sqlalchemy import MetaData, Table, create_engine, inspect, select, text
from sqlalchemy.engine import Engine

from app.config import settings
from app.models import Base


def _has_rows(engine: Engine, table_name: str) -> bool:
    with engine.connect() as connection:
        return connection.execute(text(f'SELECT 1 FROM "{table_name}" LIMIT 1')).first() is not None


def migrate(source_path: Path) -> int:
    if not source_path.is_file():
        raise FileNotFoundError(f"SQLite source does not exist: {source_path}")

    source = create_engine(f"sqlite:///{source_path.resolve().as_posix()}")
    destination = create_engine(settings.DATABASE_URL.get_secret_value(), pool_pre_ping=True)
    copied = 0
    try:
        source_tables = set(inspect(source).get_table_names())
        destination_tables = set(inspect(destination).get_table_names())
        missing = sorted(set(Base.metadata.tables) - destination_tables)
        if missing:
            raise RuntimeError("PostgreSQL schema is incomplete; run `alembic upgrade head` first.")
        populated = [name for name in Base.metadata.tables if _has_rows(destination, name)]
        if populated:
            raise RuntimeError("PostgreSQL destination contains application rows; refusing to merge legacy data.")

        source_metadata = MetaData()
        with source.connect() as source_connection, destination.begin() as destination_connection:
            for target_table in Base.metadata.sorted_tables:
                name = target_table.name
                if name not in source_tables:
                    continue
                source_table = source_metadata.tables.get(name)
                if source_table is None:
                    source_table = Table(name, source_metadata, autoload_with=source)
                target_names = set(target_table.columns.keys())
                shared_names = [column.name for column in source_table.columns if column.name in target_names]
                if not shared_names:
                    continue

                result = source_connection.execute(select(*(source_table.c[column] for column in shared_names)))
                while rows := result.fetchmany(1000):
                    batch = [dict(row._mapping) for row in rows]
                    destination_connection.execute(target_table.insert(), batch)
                    copied += len(batch)

                if "id" in target_names:
                    destination_connection.execute(
                        text(
                            "SELECT setval(pg_get_serial_sequence(:qualified_table, 'id'), "
                            "COALESCE((SELECT MAX(id) FROM \"" + name + "\"), 1), "
                            "EXISTS (SELECT 1 FROM \"" + name + "\"))"
                        ),
                        {"qualified_table": name},
                    )
        return copied
    finally:
        source.dispose()
        destination.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sqlite_file", type=Path, help="Existing SQLite database to copy")
    args = parser.parse_args()
    row_count = migrate(args.sqlite_file)
    print(f"Copied {row_count} rows into PostgreSQL. SQLite source was left unchanged.")


if __name__ == "__main__":
    main()
