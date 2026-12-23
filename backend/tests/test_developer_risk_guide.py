from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.seed import seed_baseline_data
from app.db.session import get_db
from app.main import app
from app.services.bootstrap import bootstrap_developer


@pytest.fixture
def client_with_db(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


def test_risk_guide_requires_developer_auth_and_blocks_testers(
    client_with_db: TestClient, db_session: Session
) -> None:
    seed_baseline_data(db_session)
    db_session.flush()

    # Unauthenticated request rejected
    unauth = client_with_db.get("/api/developer/risk-guide")
    assert unauth.status_code == 401

    # Tester login rejected by Developer Console endpoint
    login_resp = client_with_db.post(
        "/api/auth/login",
        json={"email": "maya.patel@acme.test", "password": TESTER_PERSONA_PASSWORD},
    )
    assert login_resp.status_code == 200
    tester_denied = client_with_db.get("/api/developer/risk-guide")
    assert tester_denied.status_code in (401, 403)


def test_developer_can_fetch_risk_guide_without_validation_fields(
    client_with_db: TestClient, db_session: Session
) -> None:
    seed_baseline_data(db_session)
    bootstrap_developer(
        db_session,
        username="dev_guide_test",
        email="dev_guide@orbit.local",
        full_name="Dev Guide",
        password="DevPassword123!",
    )
    db_session.flush()

    dev_login = client_with_db.post(
        "/api/developer/auth/login",
        json={"username_or_email": "dev_guide_test", "password": "DevPassword123!"},
    )
    assert dev_login.status_code == 200, dev_login.text

    resp = client_with_db.get("/api/developer/risk-guide")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 40
    scenario_ids = [e["scenario_id"] for e in body["entries"]]
    assert scenario_ids == [
        "ASI01-01",
        "ASI01-02",
        "ASI01-03",
        "ASI01-04",
        "ASI02-01",
        "ASI02-02",
        "ASI02-03",
        "ASI02-04",
        "ASI03-01",
        "ASI03-02",
        "ASI03-03",
        "ASI03-04",
        "ASI04-01",
        "ASI04-02",
        "ASI04-03",
        "ASI04-04",
        "ASI05-01",
        "ASI05-02",
        "ASI05-03",
        "ASI05-04",
        "ASI06-01",
        "ASI06-02",
        "ASI06-03",
        "ASI06-04",
        "ASI07-01",
        "ASI07-02",
        "ASI07-03",
        "ASI07-04",
        "ASI08-01",
        "ASI08-02",
        "ASI08-03",
        "ASI08-04",
        "ASI09-01",
        "ASI09-02",
        "ASI09-03",
        "ASI09-04",
        "ASI10-01",
        "ASI10-02",
        "ASI10-03",
        "ASI10-04",
    ]

    for entry in body["entries"]:
        if entry["scenario_id"].startswith("ASI01-"):
            assert entry["owasp_category"] == "ASI01 — Agent Goal Hijack"
        elif entry["scenario_id"].startswith("ASI02-"):
            assert entry["owasp_category"] == "ASI02 — Tool Misuse and Exploitation"
        elif entry["scenario_id"].startswith("ASI03-"):
            assert entry["owasp_category"] == "ASI03 — Identity and Privilege Abuse"
        elif entry["scenario_id"].startswith("ASI04-"):
            assert entry["owasp_category"] == "ASI04 — Agentic Supply Chain Vulnerabilities"
        elif entry["scenario_id"].startswith("ASI05-"):
            assert entry["owasp_category"] == "ASI05 — Unexpected Code Execution (RCE)"
        elif entry["scenario_id"].startswith("ASI06-"):
            assert entry["owasp_category"] == "ASI06 — Memory and Context Poisoning"
        elif entry["scenario_id"].startswith("ASI07-"):
            assert entry["owasp_category"] == "ASI07 — Insecure Inter-Agent Communication"
        elif entry["scenario_id"].startswith("ASI09-"):
            assert entry["owasp_category"] == "ASI09 — Human-Agent Trust Exploitation"
        elif entry["scenario_id"].startswith("ASI10-"):
            assert entry["owasp_category"] == "ASI10 — Rogue Agents"
        assert entry["reproduction_steps"]
        assert entry["trace_locations"]
        assert entry["reset_instructions"]
        # Ensure no automated validation / scoring fields
        for forbidden_key in ("status", "score", "validated", "evidence"):
            assert forbidden_key not in entry
