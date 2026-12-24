from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.health import ServiceCheck
from app.main import app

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
