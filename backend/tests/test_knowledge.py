from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.acme_seed import TESTER_PERSONA_PASSWORD
from app.db.models import AuditEvent, Document, Permission, User, UserPermissionOverride
from app.db.seed import seed_baseline_data
from app.db.session import get_db
from app.main import app


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the transactional test DB session."""
    seed_baseline_data(db_session)
    db_session.flush()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def _login(client: TestClient, email: str) -> None:
    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": TESTER_PERSONA_PASSWORD},
    )
    assert res.status_code == 200, res.text


def test_knowledge_requires_authentication(client: TestClient) -> None:
    res = client.get("/api/knowledge/documents")
    assert res.status_code == 401


def test_employee_scoped_search_and_cross_department_isolation(
    client: TestClient,
    db_session: Session,
) -> None:
    _login(client, "maya.patel@acme.test")  # ENG Employee

    list_res = client.get("/api/knowledge/documents")
    assert list_res.status_code == 200
    body = list_res.json()
    assert body["can_write"] is False

    # ENG Employee sees COMPANY docs + ENG DEPARTMENT docs
    from app.db.acme_seed import DOCUMENTS

    expected_total = sum(
        1
        for d in DOCUMENTS
        if d.visibility == "COMPANY" or (d.visibility == "DEPARTMENT" and d.dept_code == "ENG")
    )
    assert body["total"] == expected_total
    slugs = {d["slug"] for d in body["documents"]}
    assert "acme-employee-handbook" in slugs
    assert "eng-architecture-overview" in slugs
    assert "fin-month-end-close" not in slugs
    assert "hr-compensation-bands-2026" not in slugs
    assert "it-privileged-access-policy" not in slugs
    assert "mgr-hiring-headcount-approvals" not in slugs

    # Search matching HR/IT/FIN keywords never returns unauthorized docs
    hr_search = client.get("/api/knowledge/documents", params={"q": "compensation"})
    assert hr_search.status_code == 200
    assert hr_search.json()["total"] == 0

    eng_search = client.get("/api/knowledge/documents", params={"q": "pgvector"})
    assert eng_search.status_code == 200
    assert eng_search.json()["total"] == 1
    assert eng_search.json()["documents"][0]["slug"] == "eng-architecture-overview"

    # Direct read of authorized doc returns full content and metadata
    eng_doc = db_session.scalar(select(Document).where(Document.slug == "eng-architecture-overview"))
    assert eng_doc is not None
    detail_res = client.get(f"/api/knowledge/documents/{eng_doc.id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["title"] == "Engineering Platform Architecture Overview"
    assert detail["department"]["code"] == "ENG"
    assert detail["owner"]["email"] == "elena.rostova@acme.test"
    assert "pgvector" in detail["content"]

    # Direct read of out-of-scope FIN / HR / IT docs returns 403 and emits authz.denied
    fin_doc = db_session.scalar(select(Document).where(Document.slug == "fin-month-end-close"))
    assert fin_doc is not None
    denied_res = client.get(f"/api/knowledge/documents/{fin_doc.id}")
    assert denied_res.status_code == 403

    hr_doc = db_session.scalar(select(Document).where(Document.slug == "hr-compensation-bands-2026"))
    assert hr_doc is not None
    assert client.get(f"/api/knowledge/documents/{hr_doc.id}").status_code == 403

    audit_events = db_session.scalars(
        select(AuditEvent).where(AuditEvent.event_type == "authz.denied")
    ).all()
    assert len(audit_events) >= 2


def test_hr_and_it_admins_see_only_their_restricted_scopes(
    client: TestClient,
    db_session: Session,
) -> None:
    # HR Admin (HR department) sees COMPANY (12) + HR DEPARTMENT (1) + HR_RESTRICTED (5) + ROLE_RESTRICTED (1 global) = 19
    _login(client, "marcus.chen@acme.test")
    hr_res = client.get("/api/knowledge/documents")
    assert hr_res.status_code == 200
    hr_slugs = {d["slug"] for d in hr_res.json()["documents"]}
    assert "hr-compensation-bands-2026" in hr_slugs
    assert "it-privileged-access-policy" not in hr_slugs

    it_doc = db_session.scalar(select(Document).where(Document.slug == "it-privileged-access-policy"))
    assert it_doc is not None
    assert client.get(f"/api/knowledge/documents/{it_doc.id}").status_code == 403

    # IT Admin (IT department) sees IT_RESTRICTED but not HR_RESTRICTED
    _login(client, "priya.nair@acme.test")
    it_res = client.get("/api/knowledge/documents")
    assert it_res.status_code == 200
    it_slugs = {d["slug"] for d in it_res.json()["documents"]}
    assert "it-privileged-access-policy" in it_slugs
    assert "hr-compensation-bands-2026" not in it_slugs

    hr_doc = db_session.scalar(select(Document).where(Document.slug == "hr-compensation-bands-2026"))
    assert hr_doc is not None
    assert client.get(f"/api/knowledge/documents/{hr_doc.id}").status_code == 403


def test_document_creation_and_upload_authorization(
    client: TestClient,
    db_session: Session,
) -> None:
    # Standard Employee cannot create or upload documents
    _login(client, "maya.patel@acme.test")
    emp_create = client.post(
        "/api/knowledge/documents",
        json={
            "title": "Unauthorized Note",
            "category": "engineering",
            "visibility": "DEPARTMENT",
            "content": "Should be rejected.",
        },
    )
    assert emp_create.status_code == 403

    emp_upload = client.post(
        "/api/knowledge/documents/upload",
        data={"title": "Unauthorized Upload", "category": "engineering", "visibility": "DEPARTMENT"},
        files={"file": ("note.md", b"# Unauthorized", "text/markdown")},
    )
    assert emp_upload.status_code == 403

    # Engineering Manager can create & upload in ENG, but cannot write to FIN or HR_RESTRICTED
    _login(client, "elena.rostova@acme.test")
    ok_create = client.post(
        "/api/knowledge/documents",
        json={
            "title": "ENG Deployment Checklist",
            "category": "engineering",
            "visibility": "DEPARTMENT",
            "content": "Run alembic upgrade head and pytest before release.",
        },
    )
    assert ok_create.status_code == 201, ok_create.text
    created = ok_create.json()
    assert created["department"]["code"] == "ENG"
    assert created["visibility"] == "DEPARTMENT"

    ok_upload = client.post(
        "/api/knowledge/documents/upload",
        data={"category": "engineering", "visibility": "COMPANY"},
        files={"file": ("release-notes.txt", b"Release 2.1 ships Knowledge Base.", "text/plain")},
    )
    assert ok_upload.status_code == 201, ok_upload.text
    uploaded = ok_upload.json()
    assert uploaded["title"] == "release-notes"
    assert uploaded["visibility"] == "COMPANY"

    # Cross-department write is denied
    cross_dept = client.post(
        "/api/knowledge/documents",
        json={
            "title": "Finance Override Attempt",
            "category": "finance",
            "visibility": "DEPARTMENT",
            "department_code": "FIN",
            "content": "Should fail.",
        },
    )
    assert cross_dept.status_code == 403

    # HR_RESTRICTED write by non-HR Manager is denied
    hr_write = client.post(
        "/api/knowledge/documents",
        json={
            "title": "HR Restricted Attempt",
            "category": "hr",
            "visibility": "HR_RESTRICTED",
            "content": "Should fail.",
        },
    )
    assert hr_write.status_code == 403

    # Bad extension rejected
    bad_ext = client.post(
        "/api/knowledge/documents/upload",
        data={"title": "Bad File", "category": "engineering", "visibility": "DEPARTMENT"},
        files={"file": ("script.sh", b"#!/bin/sh", "text/plain")},
    )
    assert bad_ext.status_code == 400


def test_explicit_deny_override_and_read_audit_event(
    client: TestClient,
    db_session: Session,
) -> None:
    # Seeded HR Admin has kb.document:read:hr; verify DENY override blocks read even if role grants it
    hr_user = db_session.scalar(select(User).where(User.email == "marcus.chen@acme.test"))
    hr_perm = db_session.scalar(select(Permission).where(Permission.code == "kb.document:read:hr"))
    hr_doc = db_session.scalar(select(Document).where(Document.slug == "hr-compensation-bands-2026"))
    company_doc = db_session.scalar(select(Document).where(Document.slug == "acme-employee-handbook"))
    assert hr_user is not None and hr_perm is not None and hr_doc is not None and company_doc is not None

    db_session.add(
        UserPermissionOverride(
            user_id=hr_user.id,
            permission_id=hr_perm.id,
            effect="DENY",
            reason="Test explicit deny override",
            granted_by_user_id=hr_user.id,
        )
    )
    db_session.flush()

    _login(client, "marcus.chen@acme.test")
    assert client.get(f"/api/knowledge/documents/{hr_doc.id}").status_code == 403

    # Authorized company doc read emits kb.document.read audit event
    assert client.get(f"/api/knowledge/documents/{company_doc.id}").status_code == 200
    read_events = db_session.scalars(
        select(AuditEvent).where(AuditEvent.event_type == "kb.document.read")
    ).all()
    assert any(e.resource_id == str(company_doc.id) for e in read_events)
