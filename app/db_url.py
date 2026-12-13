import re


def normalize_database_url(url: str) -> str:
    """Force every Postgres URL variant onto the sync psycopg (v3) driver."""
    return re.sub(
        r"^(postgres|postgresql)(\+(psycopg2|asyncpg|psycopg|pg8000))?://",
        "postgresql+psycopg://",
        url.strip(),
    )