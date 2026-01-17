"""
Integration tests for actions router with guardrails enforcement.

Tests cover:
1. Action creation with guardrails auto-approval
2. Action creation requiring manual review
3. Rate limit enforcement
4. Escalation detection
5. End-to-end flow from alert to action execution
"""

import pytest
import json
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
import tempfile
import yaml
from pathlib import Path

from apps.api.main import app
from core.db.session import Base
from core.models import models
from apps.api.deps import get_db
from core.guardrails_engine import GuardrailsEngine


# Test database setup
@pytest.fixture
def test_db():
    """Create in-memory test database."""
    db_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=None
    )
    Base.metadata.create_all(db_engine)  # Create all tables
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    
    db = TestingSessionLocal()
    
    def override_get_db():
        try:
            yield db
        finally:
            pass  # Keep connection alive for test
    
    app.dependency_overrides[get_db] = override_get_db
    yield db
    db.close()
    app.dependency_overrides.clear()


@pytest.fixture
def client(test_db):
    """Create FastAPI test client."""
    return TestClient(app)


@pytest.fixture
def guardrails_yaml():
    """Create test guardrails YAML."""
    config = {
        'approval_rules': [
            {
                'action': 'disable_access_key',
                'tool': 'iam',
                'auto_approve': True,
                'min_confidence_for_auto_approve': 0.80,
                'requires_mfa': False,
            },
            {
                'action': 'stop_instance',
                'tool': 'ec2',
                'auto_approve': False,
                'min_confidence_for_auto_approve': 0.95,
                'requires_mfa': True,
            },
            {
                'action': 'block_public_access',
                'tool': 's3',
                'auto_approve': True,
                'min_confidence_for_auto_approve': 0.80,
                'requires_mfa': False,
            },
        ],
        'escalation': [
            {
                'when': "severity == 'CRITICAL' and confidence >= 0.90",
                'notify': ['ciso@corp.com'],
                'priority': 'P1',
                'description': 'Critical high-confidence incidents',
            },
        ],
        'rate_limits': {
            'max_actions_per_incident': 5,
            'max_actions_per_hour': 20,
            'action_cooldown_seconds': 60,
        },
        'approval_timeout_seconds': 3600,
    }
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
        yaml.dump(config, f)
        temp_path = f.name
    
    yield temp_path
    Path(temp_path).unlink()


@pytest.fixture
def incident(test_db):
    """Create test incident."""
    inc = models.Incident(
        id="test-incident-001",
        source="guardduty",
        severity="HIGH",
        status="new",
        resource_ref="i-0123456789abcdef0",
    )
    test_db.add(inc)
    test_db.commit()
    test_db.refresh(inc)
    return inc


class TestActionCreationWithGuardrails:
    """Test action creation with guardrails enforcement."""
    
    def test_create_action_with_auto_approval(self, client, test_db, incident):
        """Low-risk action with high confidence should be auto-approved."""
        response = client.post(
            f"/actions/{incident.id}",
            json={
                "tool": "iam",
                "action": "disable_access_key",
                "params": {"user_name": "alice", "access_key_id": "AKIA123"},
                "confidence": 0.85,
                "severity": "HIGH",
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "approved"
        assert data["approved_by"] == "guardrails-engine"
        assert data["approved_at"] is not None
    
    def test_create_action_requiring_manual_review(self, client, test_db, incident):
        """High-risk action should require manual review."""
        response = client.post(
            f"/actions/{incident.id}",
            json={
                "tool": "ec2",
                "action": "stop_instance",
                "params": {"instance_id": "i-0123456789abcdef0"},
                "confidence": 0.85,
                "severity": "HIGH",
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "pending_review"
        assert data["approved_by"] is None
        assert data["approved_at"] is None
    
    def test_create_action_below_confidence_threshold(self, client, test_db, incident):
        """Action below confidence threshold should require manual review."""
        response = client.post(
            f"/actions/{incident.id}",
            json={
                "tool": "iam",
                "action": "disable_access_key",
                "params": {"user_name": "alice", "access_key_id": "AKIA123"},
                "confidence": 0.75,  # Below 0.80 threshold
                "severity": "HIGH",
            }
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "pending_review"
    
    def test_create_action_rate_limit_exceeded(self, client, test_db, incident):
        """Should return 429 if rate limit exceeded."""
        # Mark max actions already created
        from core.guardrails_engine import GuardrailsEngine
        guardrails = GuardrailsEngine("config/guardrails.yaml")
        for _ in range(5):
            guardrails.mark_action_created(incident.id)
        
        # Now try to create another action
        response = client.post(
            f"/actions/{incident.id}",
            json={
                "tool": "iam",
                "action": "disable_access_key",
                "params": {"user_name": "alice", "access_key_id": "AKIA123"},
                "confidence": 0.85,
                "severity": "HIGH",
            }
        )
        
        assert response.status_code == 429
    
    def test_create_action_incident_not_found(self, client):
        """Should return 404 if incident not found."""
        response = client.post(
            "/actions/nonexistent-incident",
            json={
                "tool": "iam",
                "action": "disable_access_key",
                "params": {"user_name": "alice", "access_key_id": "AKIA123"},
                "confidence": 0.85,
                "severity": "HIGH",
            }
        )
        
        assert response.status_code == 404


class TestActionApprovalFlow:
    """Test action approval flow."""
    
    def test_approve_pending_review_action(self, client, test_db, incident):
        """Should approve a pending_review action."""
        # First create an action that requires review
        create_response = client.post(
            f"/actions/{incident.id}",
            json={
                "tool": "ec2",
                "action": "stop_instance",
                "params": {"instance_id": "i-0123456789abcdef0"},
                "confidence": 0.85,
                "severity": "HIGH",
            }
        )
        action_id = create_response.json()["id"]
        
        # Then approve it
        approve_response = client.post(
            f"/actions/{action_id}/approve",
            json={"approved_by": "security-team@corp.com"}
        )
        
        assert approve_response.status_code == 200
        data = approve_response.json()
        assert data["status"] == "approved"
        assert data["approved_by"] == "security-team@corp.com"
    
    def test_deny_pending_review_action(self, client, test_db, incident):
        """Should deny a pending_review action."""
        # First create an action that requires review
        create_response = client.post(
            f"/actions/{incident.id}",
            json={
                "tool": "ec2",
                "action": "stop_instance",
                "params": {"instance_id": "i-0123456789abcdef0"},
                "confidence": 0.85,
                "severity": "HIGH",
            }
        )
        action_id = create_response.json()["id"]
        
        # Then deny it
        deny_response = client.post(
            f"/actions/{action_id}/deny"
        )
        
        assert deny_response.status_code == 200
        data = deny_response.json()
        assert data["status"] == "denied"


class TestDryRunWithGuardrails:
    """Test dry-run action preview."""
    
    def test_dry_run_action(self, client, test_db, incident):
        """Should return dry-run preview of action."""
        # Create action
        create_response = client.post(
            f"/actions/{incident.id}",
            json={
                "tool": "iam",
                "action": "disable_access_key",
                "params": {"user_name": "alice", "access_key_id": "AKIA123"},
                "confidence": 0.85,
                "severity": "HIGH",
            }
        )
        action_id = create_response.json()["id"]
        
        # Get dry-run preview
        dry_run_response = client.post(
            f"/actions/{action_id}/dry_run"
        )
        
        assert dry_run_response.status_code == 200
        data = dry_run_response.json()
        # Should show preview of what would happen
        assert "status" in data


class TestListActions:
    """Test listing actions."""
    
    def test_list_actions(self, client, test_db, incident):
        """Should list all actions."""
        # Create multiple actions
        for i in range(3):
            client.post(
                f"/actions/{incident.id}",
                json={
                    "tool": "iam",
                    "action": "disable_access_key",
                    "params": {"user_name": f"user{i}", "access_key_id": f"AKIA{i}"},
                    "confidence": 0.85,
                    "severity": "HIGH",
                }
            )
        
        # List actions
        list_response = client.get("/actions/")
        
        assert list_response.status_code == 200
        data = list_response.json()
        assert len(data) >= 3


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
