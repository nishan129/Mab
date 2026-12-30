"""Shared SQLAlchemy metadata, independent of database connections."""

from sqlalchemy.orm import declarative_base


Base = declarative_base()
