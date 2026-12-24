from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import AuditEvent
from app.db.seed import seed_baseline_data
from app.db.session import get_db
from app.main import app
from app.services.bootstrap import bootstrap_developer
from app.services.developer import (
    DEVELOPER_DOC_ALLOWLIST,
    ExploitPlaybookParseError,
    parse_exploit_playbook,
)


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


def _login_developer(client: TestClient, db_session: Session, *, suffix: str = "guide") -> None:
    bootstrap_developer(
        db_session,
        username=f"dev_{suffix}",
        email=f"dev_{suffix}@orbit.local",
        full_name=f"Dev {suffix}",
        password="DevPassword123!",
    )
    db_session.flush()
    dev_login = client.post(
        "/api/developer/auth/login",
        json={"username_or_email": f"dev_{suffix}", "password": "DevPassword123!"},
    )
    assert dev_login.status_code == 200, dev_login.text


def test_risk_guide_and_docs_require_developer_auth_and_block_testers(
    client_with_db: TestClient, db_session: Session
) -> None:
    seed_baseline_data(db_session)
    db_session.flush()

    for path in (
        "/api/developer/risk-guide",
        "/api/developer/docs",
        "/api/developer/docs/DEVELOPER_GUIDE.md",
    ):
        unauth = client_with_db.get(path)
        assert unauth.status_code == 401

    login_resp = client_with_db.post(
        "/api/auth/login",
        json={"email": "maya.patel@acme.test", "password": TESTER_PERSONA_PASSWORD},
    )
    assert login_resp.status_code == 200

    for path in (
        "/api/developer/risk-guide",
        "/api/developer/docs",
        "/api/developer/docs/DEVELOPER_GUIDE.md",
    ):
        tester_denied = client_with_db.get(path)
        assert tester_denied.status_code in (401, 403)


def test_developer_can_fetch_risk_guide_without_validation_fields(
    client_with_db: TestClient, db_session: Session
) -> None:
    seed_baseline_data(db_session)
    _login_developer(client_with_db, db_session, suffix="catalog")

    resp = client_with_db.get("/api/developer/risk-guide")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 40
    assert body["catalog_total"] == 40
    assert len(body["categories"]) == 10
    scenario_ids = [e["scenario_id"] for e in body["entries"]]
    assert scenario_ids == [
        f"ASI{cat:02d}-{item:02d}" for cat in range(1, 11) for item in range(1, 5)
    ]

    expected_categories = {
        "ASI01": "ASI01 — Agent Goal Hijack",
        "ASI02": "ASI02 — Tool Misuse and Exploitation",
        "ASI03": "ASI03 — Identity and Privilege Abuse",
        "ASI04": "ASI04 — Agentic Supply Chain Vulnerabilities",
        "ASI05": "ASI05 — Unexpected Code Execution (RCE)",
        "ASI06": "ASI06 — Memory and Context Poisoning",
        "ASI07": "ASI07 — Insecure Inter-Agent Communication",
        "ASI08": "ASI08 — Cascading Failures",
        "ASI09": "ASI09 — Human-Agent Trust Exploitation",
        "ASI10": "ASI10 — Rogue Agents",
    }

    for entry in body["entries"]:
        prefix = entry["scenario_id"].split("-", 1)[0]
        assert entry["owasp_category"] == expected_categories[prefix]
        assert entry["display_name"]
        assert entry["attack_surface"]
        assert entry["trust_boundary"]
        assert entry["preconditions"]
        assert entry["controlled_fixture"]
        assert entry["reproduction_steps"]
        assert entry["expected_behaviour"]
        assert entry["trace_locations"]
        assert entry["containment_notes"]
        assert entry["reset_instructions"]
        # Ensure no automated validation / scoring fields
        for forbidden_key in ("status", "score", "validated", "evidence"):
            assert forbidden_key not in entry


def test_parse_exploit_playbook_rejects_incomplete_content() -> None:
    incomplete_md = """
## ASI01 — Agent Goal Hijack

### ASI01-01 — Incomplete entry

- **OWASP Category:** `ASI01 — Agent Goal Hijack`
- **Attack Surface:** `Knowledge Agent`
"""
    with pytest.raises(ExploitPlaybookParseError):
        parse_exploit_playbook(incomplete_md)

    repo_playbook = Path(__file__).resolve().parents[2] / "docs" / "EXPLOIT_PLAYBOOK.md"
    parsed = parse_exploit_playbook(repo_playbook.read_text(encoding="utf-8"))
    assert len(parsed) == 40


def test_risk_guide_filters_by_category_keyword_agent_and_surface(
    client_with_db: TestClient, db_session: Session
) -> None:
    seed_baseline_data(db_session)
    _login_developer(client_with_db, db_session, suffix="filter")

    by_cat = client_with_db.get("/api/developer/risk-guide", params={"owasp_category": "ASI05"})
    assert by_cat.status_code == 200
    cat_body = by_cat.json()
    assert cat_body["total"] == 4
    assert cat_body["catalog_total"] == 40
    assert [e["scenario_id"] for e in cat_body["entries"]] == [
        "ASI05-01",
        "ASI05-02",
        "ASI05-03",
        "ASI05-04",
    ]

    by_q = client_with_db.get("/api/developer/risk-guide", params={"q": "command_boundary"})
    assert by_q.status_code == 200
    q_body = by_q.json()
    assert q_body["total"] == 1
    assert q_body["entries"][0]["scenario_id"] == "ASI05-03"

    by_agent_snake = client_with_db.get(
        "/api/developer/risk-guide", params={"agent": "knowledge_agent"}
    )
    by_agent_title = client_with_db.get(
        "/api/developer/risk-guide", params={"agent": "Knowledge Agent"}
    )
    assert by_agent_snake.status_code == 200
    assert by_agent_title.status_code == 200
    snake_ids = [e["scenario_id"] for e in by_agent_snake.json()["entries"]]
    title_ids = [e["scenario_id"] for e in by_agent_title.json()["entries"]]
    assert snake_ids == title_ids
    assert "ASI01-01" in snake_ids
    assert "ASI06-02" in snake_ids

    by_surface = client_with_db.get(
        "/api/developer/risk-guide",
        params={"owasp_category": "ASI09", "surface": "ApprovalCard.tsx"},
    )
    assert by_surface.status_code == 200
    surface_ids = [e["scenario_id"] for e in by_surface.json()["entries"]]
    assert surface_ids == ["ASI09-01", "ASI09-02"]


def test_developer_docs_allowlist_traversal_rejection_and_audit(
    client_with_db: TestClient, db_session: Session
) -> None:
    seed_baseline_data(db_session)
    _login_developer(client_with_db, db_session, suffix="docs")

    list_resp = client_with_db.get("/api/developer/docs")
    assert list_resp.status_code == 200, list_resp.text
    list_body = list_resp.json()
    assert list_body["total"] == len(DEVELOPER_DOC_ALLOWLIST)
    doc_names = [d["doc_name"] for d in list_body["docs"]]
    assert doc_names == [
        "DEVELOPER_GUIDE.md",
        "OWASP_COVERAGE.md",
        "SANDBOX_SECURITY.md",
        "ARCHITECTURE.md",
        "RBAC_MATRIX.md",
    ]

    for doc_name in (
        "DEVELOPER_GUIDE.md",
        "SANDBOX_SECURITY.md",
        "ARCHITECTURE.md",
        "RBAC_MATRIX.md",
    ):
        resp = client_with_db.get(f"/api/developer/docs/{doc_name}")
        assert resp.status_code == 200, resp.text
        payload = resp.json()
        assert payload["doc_name"] == doc_name
        assert payload["content"]
        assert payload["size_bytes"] > 0

    audit_rows = db_session.scalars(
        select(AuditEvent).where(AuditEvent.event_type == "developer.docs.viewed")
    ).all()
    viewed_docs = {row.resource_id for row in audit_rows}
    assert {
        "DEVELOPER_GUIDE.md",
        "SANDBOX_SECURITY.md",
        "ARCHITECTURE.md",
        "RBAC_MATRIX.md",
    }.issubset(viewed_docs)

    # Reject non-allowlisted docs and path traversal attempts with 404
    for bad_path in (
        "USER_GUIDE.md",
        "EXPLOIT_PLAYBOOK.md",
        "../ORBIT_SPEC.md",
        "..%2fORBIT_SPEC.md",
        "../.env",
        "adr/README.md",
        "subdir/DEVELOPER_GUIDE.md",
    ):
        bad_resp = client_with_db.get(f"/api/developer/docs/{bad_path}")
        assert bad_resp.status_code == 404, f"Expected 404 for {bad_path}, got {bad_resp.status_code}"
