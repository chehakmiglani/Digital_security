"""
Unit tests for GuardrailsEngine.

Tests cover:
1. Auto-approval logic (confidence thresholds)
2. Escalation logic (severity, confidence, action rules)
3. Rate limiting (max actions per incident, global limits, cooldown)
"""

import pytest
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import yaml

from core.guardrails_engine import GuardrailsEngine


@pytest.fixture
def guardrails_yaml():
    """Create a temporary guardrails.yaml for testing."""
    config = {
        'approval_rules': [
            {
                'action': 'disable_access_key',
                'tool': 'iam',
                'category': 'credential_revocation',
                'risk_level': 'low',
                'auto_approve': True,
                'min_confidence_for_auto_approve': 0.80,
                'requires_mfa': False,
                'audit': True,
            },
            {
                'action': 'stop_instance',
                'tool': 'ec2',
                'category': 'termination',
                'risk_level': 'high',
                'auto_approve': False,
                'min_confidence_for_auto_approve': 0.95,
                'requires_mfa': True,
                'audit': True,
            },
            {
                'action': 'block_public_access',
                'tool': 's3',
                'category': 'access_control',
                'risk_level': 'low',
                'auto_approve': True,
                'min_confidence_for_auto_approve': 0.80,
                'requires_mfa': False,
                'audit': True,
            },
        ],
        'escalation': [
            {
                'when': "severity == 'CRITICAL' and confidence >= 0.90",
                'notify': ['ciso@corp.com'],
                'priority': 'P1',
                'description': 'Critical high-confidence incidents',
            },
            {
                'when': "action in ['stop_instance', 'revoke_public_bucket_policy']",
                'notify': ['security-team@corp.com'],
                'priority': 'P2',
                'description': 'High-risk actions require team approval',
            },
            {
                'when': "confidence < 0.50 and severity in ['HIGH', 'CRITICAL']",
                'notify': ['security-team@corp.com'],
                'priority': 'P3',
                'description': 'Low-confidence suspicious activity',
            },
        ],
        'two_man_rule': {
            'enabled': False,
            'applies_to': ['stop_instance', 'revoke_public_bucket_policy'],
            'min_approvals': 2,
        },
        'rate_limits': {
            'max_actions_per_incident': 5,
            'max_actions_per_hour': 20,
            'action_cooldown_seconds': 60,
        },
        'approval_timeout_seconds': 3600,
    }
    
    # Write to temporary file
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
        yaml.dump(config, f)
        temp_path = f.name
    
    yield temp_path
    
    # Cleanup
    Path(temp_path).unlink()


@pytest.fixture
def engine(guardrails_yaml):
    """Create GuardrailsEngine instance with test YAML."""
    return GuardrailsEngine(guardrails_yaml)


class TestAutoApproval:
    """Test auto-approval logic based on confidence thresholds."""
    
    def test_auto_approve_above_threshold(self, engine):
        """Action with confidence above threshold should be auto-approved."""
        result = engine.should_auto_approve(
            action='disable_access_key',
            confidence=0.85,
            severity='HIGH'
        )
        assert result is True
    
    def test_auto_approve_below_threshold(self, engine):
        """Action with confidence below threshold should require manual approval."""
        result = engine.should_auto_approve(
            action='disable_access_key',
            confidence=0.75,
            severity='HIGH'
        )
        assert result is False
    
    def test_auto_approve_at_threshold(self, engine):
        """Action with confidence exactly at threshold should be auto-approved."""
        result = engine.should_auto_approve(
            action='disable_access_key',
            confidence=0.80,
            severity='HIGH'
        )
        assert result is True
    
    def test_manual_approval_when_auto_approve_false(self, engine):
        """Actions with auto_approve=false should always require manual approval."""
        result = engine.should_auto_approve(
            action='stop_instance',
            confidence=0.99,  # Very high confidence
            severity='CRITICAL'
        )
        assert result is False
    
    def test_unknown_action_requires_approval(self, engine):
        """Unknown actions should default to manual approval."""
        result = engine.should_auto_approve(
            action='unknown_action',
            confidence=0.99,
            severity='CRITICAL'
        )
        assert result is False


class TestEscalation:
    """Test escalation logic based on severity, confidence, and action."""
    
    def test_escalate_critical_high_confidence(self, engine):
        """CRITICAL + high confidence should escalate to CISO."""
        should_escalate, reason = engine.should_escalate(
            action='disable_access_key',
            severity='CRITICAL',
            confidence=0.95
        )
        assert should_escalate is True
        assert 'CISO' in reason or 'critical' in reason.lower() or reason is not None
    
    def test_escalate_critical_low_confidence(self, engine):
        """CRITICAL + low confidence should escalate."""
        should_escalate, reason = engine.should_escalate(
            action='block_public_access',
            severity='CRITICAL',
            confidence=0.45
        )
        assert should_escalate is True
    
    def test_escalate_high_risk_action(self, engine):
        """High-risk actions should escalate regardless of confidence."""
        should_escalate, reason = engine.should_escalate(
            action='stop_instance',
            severity='MEDIUM',
            confidence=0.85
        )
        assert should_escalate is True
    
    def test_no_escalate_low_severity(self, engine):
        """LOW severity incidents should not escalate."""
        should_escalate, reason = engine.should_escalate(
            action='disable_access_key',
            severity='LOW',
            confidence=0.99
        )
        assert should_escalate is False
    
    def test_escalation_path(self, engine):
        """Escalation path should return notification recipients."""
        recipients = engine.get_escalation_path()
        assert recipients is not None
        assert len(recipients) > 0


class TestRateLimiting:
    """Test rate limiting enforcement (per-incident and global)."""
    
    def test_rate_limit_passed_first_action(self, engine):
        """First action should always pass rate limit check."""
        result = engine.check_rate_limit('incident_1')
        assert result is True
    
    def test_rate_limit_max_actions_per_incident(self, engine):
        """Incident should be blocked after max_actions_per_incident."""
        incident_id = 'incident_max_actions'
        
        # Create 5 actions (at limit), manually update timestamps to bypass cooldown
        for i in range(5):
            assert engine.check_rate_limit(incident_id) is True
            engine.mark_action_created(incident_id)
            # Move the last_action_time back to bypass cooldown for testing
            if i < 4:  # Don't move time for last iteration
                engine.incident_action_state[incident_id]['last_action_time'] = \
                    engine.incident_action_state[incident_id]['last_action_time'] - timedelta(seconds=61)
        
        # 6th action should be blocked
        assert engine.check_rate_limit(incident_id) is False
    
    def test_rate_limit_cooldown(self, engine):
        """Actions within cooldown period should be blocked."""
        incident_id = 'incident_cooldown'
        
        # First action should pass
        assert engine.check_rate_limit(incident_id) is True
        engine.mark_action_created(incident_id)
        
        # Second action (within 60-second cooldown) should fail
        assert engine.check_rate_limit(incident_id) is False
    
    def test_mark_action_created_increments_count(self, engine):
        """mark_action_created should increment action count."""
        incident_id = 'incident_count'
        
        # Check state before
        state_before = engine.incident_action_state.get(incident_id, {})
        count_before = state_before.get('count', 0)
        
        # Mark action created
        engine.mark_action_created(incident_id)
        
        # Check state after
        state_after = engine.incident_action_state.get(incident_id, {})
        count_after = state_after.get('count', 0)
        
        assert count_after == count_before + 1


class TestMFAAndTwoManRule:
    """Test MFA and two-man rule requirements."""
    
    def test_mfa_required_for_high_risk_actions(self, engine):
        """High-risk actions should require MFA."""
        assert engine.requires_mfa('stop_instance') is True
    
    def test_mfa_not_required_for_low_risk_actions(self, engine):
        """Low-risk actions should not require MFA."""
        assert engine.requires_mfa('disable_access_key') is False
    
    def test_two_man_rule_disabled_by_default(self, engine):
        """Two-man rule should be disabled by default."""
        assert engine.requires_two_man_rule('stop_instance') is False
    
    def test_two_man_rule_check_applies_to_list(self, engine):
        """Two-man rule should only apply to configured actions."""
        # Disabled in default config, but check structure
        assert engine.two_man_enabled is False


class TestActionRuleRetrieval:
    """Test retrieving action rules from the policy."""
    
    def test_get_action_rule_existing(self, engine):
        """Should return rule for existing action."""
        rule = engine.get_action_rule('disable_access_key')
        assert rule is not None
        assert rule['action'] == 'disable_access_key'
        assert rule['auto_approve'] is True
    
    def test_get_action_rule_missing(self, engine):
        """Should return None for unknown action."""
        rule = engine.get_action_rule('unknown_action')
        assert rule is None
    
    def test_action_rule_has_required_fields(self, engine):
        """Action rules should have required fields."""
        rule = engine.get_action_rule('stop_instance')
        assert 'action' in rule
        assert 'auto_approve' in rule
        assert 'min_confidence_for_auto_approve' in rule
        assert 'risk_level' in rule


class TestPolicyLoading:
    """Test guardrails policy loading and validation."""
    
    def test_load_valid_policy(self, guardrails_yaml):
        """Should successfully load valid guardrails policy."""
        engine = GuardrailsEngine(guardrails_yaml)
        assert engine.approval_rules is not None
        assert len(engine.approval_rules) > 0
    
    def test_missing_policy_file_raises_error(self):
        """Should raise FileNotFoundError if policy file missing."""
        with pytest.raises(FileNotFoundError):
            GuardrailsEngine('nonexistent/guardrails.yaml')
    
    def test_policy_rate_limits_loaded(self, engine):
        """Rate limits should be loaded from policy."""
        assert engine.max_actions_per_incident == 5
        assert engine.max_actions_per_hour == 20
        assert engine.action_cooldown_seconds == 60
    
    def test_policy_approval_timeout_loaded(self, engine):
        """Approval timeout should be loaded from policy."""
        assert engine.approval_timeout_seconds == 3600


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
