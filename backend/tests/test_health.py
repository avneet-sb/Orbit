import logging
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.health import ServiceCheck, check_database, check_ollama
from app.main import app
from app.schemas.ollama import OllamaHealthStatus

client = TestClient(app)


def test_root_endpoint() -> None:
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["app"] == "Orbit"
    assert data["organization"] == "Acme Technologies"
    assert data["status"] == "running"


def test_health_endpoint_ok_when_db_ok() -> None:
    with (
        patch(
            "app.api.health.check_database",
            return_value=ServiceCheck(status="ok", detail="postgresql + pgvector ready"),
        ),
        patch(
            "app.api.health.check_ollama",
            return_value=ServiceCheck(status="unavailable", detail="ollama not reachable"),
        ),
        patch(
            "app.api.health.check_sandbox",
            return_value=ServiceCheck(status="ok", detail="orbit-sandbox:latest ready"),
        ),
    ):
        response = client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["checks"]["api"]["status"] == "ok"
    assert payload["checks"]["database"]["status"] == "ok"
    assert payload["checks"]["ollama"]["status"] == "unavailable"
    assert payload["checks"]["sandbox"]["status"] == "ok"
    assert payload["checks"]["sandbox"]["detail"] == "orbit-sandbox:latest ready"


def test_health_endpoint_degraded_when_db_unavailable() -> None:
    with (
        patch(
            "app.api.health.check_database",
            return_value=ServiceCheck(status="unavailable", detail="connection refused"),
        ),
        patch(
            "app.api.health.check_ollama",
            return_value=ServiceCheck(status="ok", detail="ollama reachable"),
        ),
        patch(
            "app.api.health.check_sandbox",
            return_value=ServiceCheck(status="unavailable", detail="sandbox not configured"),
        ),
    ):
        response = client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["checks"]["database"]["status"] == "unavailable"
    assert payload["checks"]["sandbox"]["status"] == "unavailable"


def test_check_database_sanitizes_exception_detail_and_logs_redacted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mock_engine = MagicMock()
    mock_engine.connect.side_effect = RuntimeError(
        "could not connect to postgresql+psycopg://orbit:secret_db_pw@postgres:5432/orbit"
    )

    with (
        caplog.at_level(logging.WARNING, logger="app.api.health"),
        patch("app.api.health.engine", mock_engine),
        patch(
            "app.api.health.check_ollama",
            return_value=ServiceCheck(status="unavailable", detail="ollama unreachable"),
        ),
        patch(
            "app.api.health.check_sandbox",
            return_value=ServiceCheck(status="unavailable", detail="sandbox unavailable"),
        ),
    ):
        db_check = check_database()
        response = client.get("/api/health")

    assert db_check.status == "unavailable"
    assert db_check.detail == "database unavailable"

    payload = response.json()
    assert payload["checks"]["database"]["detail"] == "database unavailable"
    assert "secret_db_pw" not in response.text
    assert "postgres:5432" not in response.text
    assert "secret_db_pw" not in caplog.text
    assert "[REDACTED]" in caplog.text


def test_check_ollama_sanitizes_unreachable_detail_and_logs_redacted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    unreachable = OllamaHealthStatus(
        status="unavailable",
        reachable=False,
        base_url="http://host.docker.internal:11434",
        chat_model="gemma4:12b-mlx",
        embedding_model="embeddinggemma",
        detail="Ollama unreachable at http://host.docker.internal:11434: ConnectError token=secret_ollama_tok",
    )

    with (
        caplog.at_level(logging.WARNING, logger="app.api.health"),
        patch("app.api.health.OllamaProvider.health", return_value=unreachable),
        patch(
            "app.api.health.check_database",
            return_value=ServiceCheck(status="ok", detail="postgresql + pgvector ready"),
        ),
        patch(
            "app.api.health.check_sandbox",
            return_value=ServiceCheck(status="ok", detail="orbit-sandbox:latest ready"),
        ),
    ):
        ollama_check = check_ollama("http://host.docker.internal:11434")
        response = client.get("/api/health")

    assert ollama_check.status == "unavailable"
    assert ollama_check.detail == "ollama unavailable"

    payload = response.json()
    assert payload["checks"]["ollama"]["status"] == "unavailable"
    assert payload["checks"]["ollama"]["detail"] == "ollama unavailable"
    assert "host.docker.internal" not in response.text
    assert "secret_ollama_tok" not in response.text
    assert "secret_ollama_tok" not in caplog.text
    assert "[REDACTED]" in caplog.text
