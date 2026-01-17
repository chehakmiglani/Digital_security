import json
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from apps.api.main import app
from core.db.session import Base
from core.models import models
from apps.api.deps import get_db


# create an in-memory SQLite DB for testing
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db

client = TestClient(app)


def setup_module(module):
    # create tables
    Base.metadata.create_all(bind=engine)


def teardown_module(module):
    Base.metadata.drop_all(bind=engine)


def test_case_endpoint_returns_incident_with_triage_and_evidence():
    db = TestingSessionLocal()

    # create incident
    inc = models.Incident(
        id="test-1",
        source="guardduty",
        severity="HIGH",
        status="new",
        resource_ref="i-123",
        actor="alice@example.com",
        raw_alert_json={"foo": "bar"},
    )
    db.add(inc)

    # create evidence
    ev = models.Evidence(
        id="ev-1",
        incident_id="test-1",
        s3_uri="file:///tmp/ev-1.json",
        hash="abc123",
    )
    db.add(ev)

    # create triage
    tri = models.Triage(
        id="tr-1",
        incident_id="test-1",
        mitre_tags=["T1001"],
        llm_summary="Test summary",
        recommendations={"actions": ["no-op"]},
        confidence="0.9",
        model="test-model",
    )
    db.add(tri)

    db.commit()

    # call the case endpoint
    resp = client.get("/incidents/test-1/case")
    assert resp.status_code == 200
    data = resp.json()

    assert "incident" in data
    assert data["incident"]["id"] == "test-1"
    assert "triage" in data and data["triage"]["id"] == "tr-1"
    assert "evidence" in data and data["evidence"]["id"] == "ev-1"

    db.close()
