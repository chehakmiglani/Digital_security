"""
Tests for LangChain incident response agent and guardrails enforcement.
"""

import pytest
import yaml
from pathlib import Path
from unittest.mock import Mock, patch

from agent.incident_response_agent import IncidentResponseAgent, GuardrailsPolicy
from core.guardrails_enforcer import GuardrailsEnforcer, ApprovalDecision


def test_guardrails_policy_load():
    """Test loading guardrails YAML policy."""
    policy = GuardrailsPolicy()
    
    assert policy.policy is not None
    assert len(policy.approval_rules) > 0
    assert "disable_access_key" in policy.approval_rules
    assert "quarantine_instance" in policy.approval_rules


def test_guardrails_auto_approve_low_risk():
    """Test auto-approval of low-risk actions at high confidence."""
    policy = GuardrailsPolicy()
    
    # disable_access_key should auto-approve at 0.80+ confidence
    assert policy.can_auto_approve("disable_access_key", "iam", confidence=0.85) is True
    assert policy.can_auto_approve("disable_access_key", "iam", confidence=0.79) is False


def test_guardrails_auto_approve_medium_risk():
    """Test auto-approval of medium-risk actions at higher confidence threshold."""
    policy = GuardrailsPolicy()
    
    # quarantine_instance should auto-approve at 0.85+ confidence
    assert policy.can_auto_approve("quarantine_instance", "ec2", confidence=0.85) is True
    assert policy.can_auto_approve("quarantine_instance", "ec2", confidence=0.84) is False


def test_guardrails_requires_mfa():
    """Test MFA requirement for high-risk actions."""
    policy = GuardrailsPolicy()
    
    # stop_instance requires MFA
    assert policy.requires_mfa("stop_instance", "ec2") is True
    
    # disable_access_key does not require MFA
    assert policy.requires_mfa("disable_access_key", "iam") is False


def test_guardrails_enforcer_evaluation():
    """Test GuardrailsEnforcer decision logic."""
    enforcer = GuardrailsEnforcer()
    
    # High confidence, low-risk action should auto-approve
    decision = enforcer.evaluate_approval(
        action="disable_access_key",
        tool="iam",
        confidence=0.90,
        severity="MEDIUM",
    )
    
    assert decision.approved is True
    assert decision.requires_mfa is False


def test_guardrails_enforcer_manual_approval():
    """Test GuardrailsEnforcer requiring manual approval."""
    enforcer = GuardrailsEnforcer()
    
    # Low confidence action should require manual approval
    decision = enforcer.evaluate_approval(
        action="stop_instance",
        tool="ec2",
        confidence=0.6,
        severity="HIGH",
    )
    
    assert decision.approved is False
    assert decision.requires_mfa is True


def test_guardrails_enforcer_escalation():
    """Test escalation recipient determination."""
    enforcer = GuardrailsEnforcer()
    
    # CRITICAL severity should escalate
    decision = enforcer.evaluate_approval(
        action="disable_access_key",
        tool="iam",
        confidence=0.85,
        severity="CRITICAL",
    )
    
    # Even if auto-approved, critical incidents may escalate
    assert decision.priority in ["P1", "P2", "P3"]


def test_guardrails_enforcer_unknown_action():
    """Test handling of unknown action."""
    enforcer = GuardrailsEnforcer()
    
    decision = enforcer.evaluate_approval(
        action="unknown_action",
        tool="unknown_tool",
        confidence=0.9,
    )
    
    assert decision.approved is False
    assert decision.requires_mfa is True


def test_guardrails_enforcer_rate_limiting():
    """Test rate limit checking."""
    enforcer = GuardrailsEnforcer()
    
    # First 5 actions should be allowed
    for i in range(5):
        assert enforcer.check_rate_limits("incident-1") is True
        enforcer.track_action("incident-1", "action-1", "iam")
    
    # 6th action should be rejected
    assert enforcer.check_rate_limits("incident-1") is False
    
    # Different incident should have its own limit
    assert enforcer.check_rate_limits("incident-2") is True


def test_guardrails_enforcer_two_man_rule():
    """Test two-man rule requirement."""
    enforcer = GuardrailsEnforcer()
    
    # stop_instance should be in two-man rule applies_to list if enabled
    # For now, two_man_rule is disabled in the YAML
    assert enforcer.requires_two_man_rule("stop_instance") is False


@patch("agent.incident_response_agent.OpenAI")
def test_incident_response_agent_initialization(mock_openai):
    """Test agent initialization."""
    agent = IncidentResponseAgent(openai_api_key="test-key", dry_run=True)
    
    assert agent.dry_run is True
    assert agent.openai_api_key == "test-key"
    assert agent.guardrails is not None


def test_incident_response_agent_without_openai():
    """Test agent initialization without OpenAI key."""
    agent = IncidentResponseAgent(openai_api_key=None, dry_run=True)
    
    assert agent.openai_api_key is None
    assert agent.agent_executor is None
    assert agent.guardrails is not None


@patch("agent.incident_response_agent.OpenAI")
def test_incident_response_agent_guardrails_enforcement(mock_openai):
    """Test guardrails enforcement in agent."""
    agent = IncidentResponseAgent(openai_api_key="test-key", dry_run=True)
    
    # Test auto-approval
    decision = agent.guardrails.can_auto_approve(
        action="disable_access_key",
        tool="iam",
        confidence=0.85
    )
    assert decision is True
    
    # Test manual approval requirement
    decision = agent.guardrails.can_auto_approve(
        action="stop_instance",
        tool="ec2",
        confidence=0.75
    )
    assert decision is False


def test_approval_decision_to_dict():
    """Test ApprovalDecision serialization."""
    decision = ApprovalDecision(
        approved=True,
        reason="Test approval",
        confidence_threshold=0.80,
        requires_mfa=False,
        escalate_to=["security-team@corp.com"],
        priority="P2",
    )
    
    result = decision.to_dict()
    
    assert result["approved"] is True
    assert result["reason"] == "Test approval"
    assert result["confidence_threshold"] == 0.80
    assert result["requires_mfa"] is False
    assert "security-team@corp.com" in result["escalate_to"]
    assert result["priority"] == "P2"
    assert "decision_time" in result
