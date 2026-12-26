import logging

import pytest
from fastapi.testclient import TestClient

from app.core.config import (
    DEFAULT_DEV_DB_PASSWORD,
    DEFAULT_DEV_JWT_SECRET_KEY,
    Settings,
    get_settings,
    validate_startup_security,
)
from app.core.security import redact_sensitive_metadata, redact_sensitive_text
from app.main import app


def test_redact_sensitive_text_masks_database_url_keys_and_postgres_uris() -> None:
    raw = (
        "DATABASE_URL=postgresql+psycopg://orbit:orbit_local_dev_password@postgres:5432/orbit "
        '{"database_url": "postgresql://admin:top_secret_pw@db.internal:5432/app"} '
        "connect failed: postgresql+psycopg://orbit:s3cr3t@pw@db.local:5432/orbit?sslmode=require"
    )
    redacted = redact_sensitive_text(raw)
    assert redacted is not None
    assert "orbit_local_dev_password" not in redacted
    assert "top_secret_pw" not in redacted
    assert "s3cr3t@pw" not in redacted
    assert "DATABASE_URL=[REDACTED]" in redacted
    assert '"database_url": "[REDACTED]"' in redacted
    assert "postgresql+psycopg://orbit:[REDACTED]@db.local:5432/orbit" in redacted


def test_redact_sensitive_metadata_masks_database_url_and_embedded_uris() -> None:
    payload = {
        "database_url": "postgresql+psycopg://orbit:my_secret@localhost:5432/orbit",
        "nested": {
            "TEST_DATABASE_URL": "postgresql://orbit:other_secret@localhost:5432/orbit_test",
            "detail": "connection error at postgresql+psycopg://orbit:inline_secret@postgres:5432/orbit",
        },
    }
    redacted = redact_sensitive_metadata(payload)
    assert redacted["database_url"] == "[REDACTED]"
    assert redacted["nested"]["TEST_DATABASE_URL"] == "[REDACTED]"
    assert "inline_secret" not in redacted["nested"]["detail"]
    assert "postgresql+psycopg://orbit:[REDACTED]@postgres:5432/orbit" in redacted["nested"]["detail"]


def test_validate_startup_security_allows_defaults_in_development(
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = Settings(
        orbit_env="development",
        jwt_secret_key=DEFAULT_DEV_JWT_SECRET_KEY,
        database_url=f"postgresql+psycopg://orbit:{DEFAULT_DEV_DB_PASSWORD}@localhost:5432/orbit",
    )
    with caplog.at_level(logging.WARNING, logger="app.core.config"):
        findings = validate_startup_security(settings)
    assert findings == []
    assert caplog.records == []


def test_validate_startup_security_warns_in_non_dev_non_production(
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = Settings(
        orbit_env="staging",
        jwt_secret_key=DEFAULT_DEV_JWT_SECRET_KEY,
        database_url=f"postgresql+psycopg://orbit:{DEFAULT_DEV_DB_PASSWORD}@postgres:5432/orbit",
    )
    with caplog.at_level(logging.WARNING, logger="app.core.config"):
        findings = validate_startup_security(settings)
    assert findings == ["jwt_secret_key", "database_url"]
    assert any("jwt_secret_key" in rec.message and "database_url" in rec.message for rec in caplog.records)
    assert DEFAULT_DEV_JWT_SECRET_KEY not in caplog.text
    assert DEFAULT_DEV_DB_PASSWORD not in caplog.text


def test_validate_startup_security_raises_in_production_for_default_secrets() -> None:
    default_jwt_settings = Settings(
        orbit_env="production",
        jwt_secret_key=DEFAULT_DEV_JWT_SECRET_KEY,
        database_url="postgresql+psycopg://orbit:strong_db_pass@postgres:5432/orbit",
    )
    with pytest.raises(RuntimeError, match="jwt_secret_key"):
        validate_startup_security(default_jwt_settings)

    default_db_settings = Settings(
        orbit_env="production",
        jwt_secret_key="strong-random-jwt-secret-key-for-prod",
        database_url=f"postgresql+psycopg://orbit:{DEFAULT_DEV_DB_PASSWORD}@postgres:5432/orbit",
    )
    with pytest.raises(RuntimeError, match="database_url"):
        validate_startup_security(default_db_settings)


def test_validate_startup_security_accepts_production_with_explicit_secrets() -> None:
    settings = Settings(
        orbit_env="production",
        jwt_secret_key="strong-random-jwt-secret-key-for-prod",
        database_url="postgresql+psycopg://orbit:strong_db_pass@postgres:5432/orbit",
    )
    assert validate_startup_security(settings) == []


def test_app_lifespan_fails_fast_in_production_with_default_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ORBIT_ENV", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", DEFAULT_DEV_JWT_SECRET_KEY)
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="jwt_secret_key"):
            with TestClient(app):
                pass
    finally:
        monkeypatch.delenv("ORBIT_ENV", raising=False)
        monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
        get_settings.cache_clear()
