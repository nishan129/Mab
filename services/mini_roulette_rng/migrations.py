"""Initialize the private RNG service's separately managed data store."""
from sqlalchemy import text

from services.mini_roulette_rng.app import Base, engine


def migrate() -> None:
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(716420931)"))
        Base.metadata.create_all(connection)


if __name__ == "__main__":
    migrate()
