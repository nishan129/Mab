from pathlib import Path
import os
import re
import subprocess
import sys

import pytest
from pydantic import SecretStr, ValidationError

from app.config import Settings


def _production_settings(**overrides):
    values = {
        "_env_file": None,
        "ENVIRONMENT": "production",
        "DATABASE_URL": "postgresql+psycopg://sat@db.example.net:5432/sat?sslmode=verify-full&gssencmode=disable",
        "SECRET_KEY": "a-strong-production-secret-with-more-than-32-characters",
        "MONITORING_TOKEN": "unit-test-monitoring-token-unique-1234567890",
        "FIREBASE_PROJECT_ID": "sat-signup-test",
        "REDIS_URL": "rediss://redis.example.net:6379/0",
        "DATA_ENCRYPTION_KEYS": {"primary": "dedicated-data-encryption-test-material-123456"},
        "DATA_ENCRYPTION_ACTIVE_KEY_ID": "primary",
        "BACKEND_CORS_ORIGINS": ["https://app.example.com"],
    }
    values.update(overrides)
    return Settings(**values)


def test_production_requires_redis_url():
    with pytest.raises(ValidationError, match="REDIS_URL is required"):
        _production_settings(REDIS_URL=None)


def test_non_metrics_production_settings_can_load_without_monitoring_secret():
    assert _production_settings(MONITORING_TOKEN=None).ENVIRONMENT == "production"


def _production_migration_settings(**overrides):
    values = {
        "_env_file": None,
        "ENVIRONMENT": "production",
        "MIGRATION_MODE": True,
        "DATABASE_URL": None,
        "MIGRATION_DATABASE_URL": "postgresql+psycopg://migrator@db.example.net:5432/sat?sslmode=verify-full&gssencmode=disable",
    }
    values.update(overrides)
    return Settings(**values)


def test_production_migration_job_accepts_only_migration_dsn():
    settings = _production_migration_settings()
    assert settings.DATABASE_URL is None
    assert settings.require_migration_database_url().startswith("postgresql+psycopg://migrator@")


def test_alembic_loads_migration_metadata_without_runtime_credentials(tmp_path):
    repo = Path(__file__).resolve().parents[1]
    env = {
        key: value for key, value in os.environ.items()
        if key.upper() not in {"DATABASE_URL", "SECRET_KEY"}
    }
    env.update({
        "ENVIRONMENT": "production",
        "MIGRATION_MODE": "true",
        "MIGRATION_DATABASE_URL": (
            "postgresql+psycopg://sat_migrator@db.example.net/sat?sslmode=verify-full&gssencmode=disable"
        ),
    })
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(repo / "alembic.ini"),
         "upgrade", "57bc91df241a:ea71ec9a5d40", "--sql"],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "ALTER TABLE cricket_provider_sync_state ADD COLUMN current_offset" in result.stdout


def test_production_migration_job_requires_migration_dsn_and_tls():
    with pytest.raises(ValidationError, match="MIGRATION_DATABASE_URL is required"):
        _production_migration_settings(MIGRATION_DATABASE_URL=None)
    with pytest.raises(ValidationError, match="MIGRATION_DATABASE_URL must require PostgreSQL TLS"):
        _production_migration_settings(MIGRATION_DATABASE_URL="postgresql://migrator@db.example.net/sat")


def test_alembic_never_falls_back_to_runtime_database_url():
    settings = _production_settings()
    with pytest.raises(RuntimeError, match="never used"):
        settings.require_migration_database_url()


def test_runtime_production_settings_reject_migration_credential():
    with pytest.raises(ValidationError, match="reserved for the separate migration job"):
        _production_settings(MIGRATION_DATABASE_URL=
            "postgresql+psycopg://migrator@db.example.net:5432/sat?sslmode=verify-full&gssencmode=disable")


def test_production_requires_dedicated_data_encryption_keyring():
    with pytest.raises(ValidationError, match="dedicated production data-encryption keyring"):
        _production_settings(DATA_ENCRYPTION_KEYS=None, DATA_ENCRYPTION_ACTIVE_KEY_ID=None)


def test_data_encryption_key_cannot_reuse_jwt_signing_key():
    signing_key = "a-strong-production-secret-with-more-than-32-characters"
    with pytest.raises(ValidationError, match="separate from the signing key"):
        _production_settings(DATA_ENCRYPTION_KEYS={"primary": signing_key})


def test_road_crossing_defaults_to_free_play_and_can_be_paused():
    default = _production_settings()
    assert default.ROAD_CROSSING_FREE_PLAY_ENABLED is True
    assert default.ROAD_CROSSING_WAGERING_ENABLED is False
    paused = _production_settings(ROAD_CROSSING_FREE_PLAY_ENABLED=False)
    assert paused.ROAD_CROSSING_FREE_PLAY_ENABLED is False


@pytest.mark.parametrize("field", ["DATABASE_URL", "SECRET_KEY"])
def test_production_requires_database_and_secret_settings(field):
    with pytest.raises(ValidationError):
        _production_settings(**{field: None})


@pytest.mark.parametrize("overrides", [
    {"DATABASE_URL": "sqlite:///local.db"},
    {"DATABASE_URL": "postgresql+psycopg://sat:pw@localhost:5432/sat"},
    {"SECRET_KEY": "REPLACE_WITH_A_RANDOM_SECRET_KEY"},
    {"SECRET_KEY": "tiny"},
    {"FIREBASE_PROJECT_ID": ""},
    {"REDIS_URL": "redis://localhost:6379/0"},
    {"BACKEND_CORS_ORIGINS": ["http://app.example.com"]},
    {"BACKEND_CORS_ORIGINS": ["*"]},
    {"AUTH_COOKIE_SECURE": False},
    {"PAYMENT_STUB_ENABLED": True},
    {"ENVIRONMENT": "prod-ish"},
])
def test_invalid_or_insecure_production_settings_are_rejected(overrides):
    with pytest.raises(ValidationError):
        _production_settings(**overrides)


def test_no_credentialed_redis_url_is_embedded_in_source():
    root = Path(__file__).resolve().parents[1]
    source_dirs = ("app", "frontend", "scripts", "alembic")
    source_files = [
        root / name for name in ("pyproject.toml", "requirements.txt", "README.md", "Procfile")
    ]
    for dirname in source_dirs:
        source_files.extend((root / dirname).rglob("*.py"))
        if dirname == "frontend":
            source_files.extend((root / dirname).rglob("*.ts"))
            source_files.extend((root / dirname).rglob("*.tsx"))
    credentialed_redis_url = re.compile(r"rediss?://[^/\s:@]+:[^@\s]+@", re.IGNORECASE)
    offenders = [str(path.relative_to(root)) for path in source_files
                 if credentialed_redis_url.search(path.read_text(encoding="utf-8", errors="ignore"))]
    assert offenders == []
