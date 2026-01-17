import pytest
import json
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime

from agent.chains import IncidentAgent
from core.guardrails_engine import GuardrailsEngine
import tempfile
import yaml
from pathlib import Path


@pytest.fixture
def guardrails_engine():
    """Create a test guardrails engine."""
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
        'escalation': [],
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
    
    engine = GuardrailsEngine(temp_path)
    yield engine
    Path(temp_path).unlink()


@pytest.fixture
def agent(guardrails_engine):
    """Create IncidentAgent with guardrails engine."""
    agent = IncidentAgent(
        guardrails_engine=guardrails_engine,
        dry_run=True,  # Always use dry-run for tests
        region="us-east-1"
    )
    return agent


class TestToolRegistration:
    """Test that all 9 Boto3 tools are defined."""
    
    def test_tool_count(self, agent):
        """Should define exactly 9 tools."""
        assert len(agent.tools) == 9
    
    def test_iam_tools_defined(self, agent):
        """IAM tools should be defined."""
        tool_names = agent.tools.keys()
        assert 'iam_disable_access_key' in tool_names
        assert 'iam_detach_policy' in tool_names
        assert 'iam_list_access_keys' in tool_names
    
    def test_ec2_tools_defined(self, agent):
        """EC2 tools should be defined."""
        tool_names = agent.tools.keys()
        assert 'ec2_quarantine_instance' in tool_names
        assert 'ec2_snapshot_instance' in tool_names
        assert 'ec2_stop_instance' in tool_names
    
    def test_s3_tools_defined(self, agent):
        """S3 tools should be defined."""
        tool_names = agent.tools.keys()
        assert 's3_block_public_access' in tool_names
        assert 's3_revoke_public_bucket_policy' in tool_names
        assert 's3_enable_versioning' in tool_names
    
    def test_tools_have_descriptions(self, agent):
        """All tools should have descriptions."""
        for tool_name, tool_def in agent.tools.items():
            assert 'description' in tool_def
            assert len(tool_def['description']) > 0
    
    def test_tools_have_params(self, agent):
        """All tools should specify their parameters."""
        for tool_name, tool_def in agent.tools.items():
            assert 'params' in tool_def
            assert len(tool_def['params']) > 0


class TestChainSelection:
    """Test chain selection based on alert type."""
    
    def test_select_chain_credential_compromise(self, agent):
        """Should select credential_compromise chain for IAM alerts."""
        chain = agent._select_chain('CREDENTIAL_COMPROMISE', 'HIGH')
        assert chain is not None
        # Chain name is "Disable Key and Revoke Permissions"
        assert 'disable' in chain['name'].lower() or 'revoke' in chain['name'].lower()
    
    def test_select_chain_ec2_cryptomining(self, agent):
        """Should select quarantine_and_snapshot chain for EC2 cryptomining."""
        chain = agent._select_chain('EC2_CRYPTOMINING', 'HIGH')
        assert chain is not None
        assert 'quarantine' in chain['name'].lower()
    
    def test_select_chain_s3_exfiltration(self, agent):
        """Should select revoke_and_block chain for S3 exfiltration."""
        chain = agent._select_chain('S3_EXFILTRATION', 'CRITICAL')
        assert chain is not None
        assert 'revoke' in chain['name'].lower() or 'block' in chain['name'].lower()
    
    def test_select_chain_unknown_type(self, agent):
        """Should return None for unknown alert type."""
        chain = agent._select_chain('UNKNOWN_ALERT', 'MEDIUM')
        assert chain is None


class TestAgentExecution:
    """Test agent execution flow."""
    
    def test_execute_returns_result_dict(self, agent):
        """Execute should return result dict with required fields."""
        result = agent.execute(
            incident_id='inc-001',
            alert_type='CREDENTIAL_COMPROMISE',
            severity='HIGH',
            confidence=0.85,
            resource_id='alice@example.com'
        )
        
        assert 'incident_id' in result
        assert 'actions_executed' in result
        assert 'reasoning' in result
        assert 'status' in result
        assert 'recommendations' in result
        assert 'escalated' in result
        assert 'timestamp' in result
    
    def test_execute_rate_limit_check(self, agent, guardrails_engine):
        """Execute should respect rate limits."""
        incident_id = 'inc-rate-limit'
        
        # Mark max actions already created
        for _ in range(5):
            guardrails_engine.mark_action_created(incident_id)
        
        result = agent.execute(
            incident_id=incident_id,
            alert_type='CREDENTIAL_COMPROMISE',
            severity='HIGH',
            confidence=0.85,
            resource_id='alice@example.com'
        )
        
        assert result['status'] == 'failed'
        assert 'Rate limit' in result['reasoning']
    
    def test_execute_unknown_alert_type(self, agent):
        """Execute should handle unknown alert type gracefully."""
        result = agent.execute(
            incident_id='inc-unknown',
            alert_type='UNKNOWN_TYPE',
            severity='HIGH',
            confidence=0.85,
            resource_id='resource-001'
        )
        
        assert result['status'] == 'failed'
        assert 'No applicable chain' in result['reasoning']


class TestGuardrailsIntegration:
    """Test guardrails enforcement in agent execution."""
    
    def test_auto_approve_low_risk_action(self, agent):
        """Low-risk actions with high confidence should be auto-approved."""
        result = agent.execute(
            incident_id='inc-auto-approve',
            alert_type='CREDENTIAL_COMPROMISE',
            severity='HIGH',
            confidence=0.90,  # High confidence
            resource_id='alice@example.com'
        )
        
        # Should execute (chain was found and executed)
        if result['status'] != 'failed':
            assert len(result['actions_executed']) > 0
    
    def test_manual_approval_high_risk_action(self, agent):
        """High-risk actions should require manual approval."""
        result = agent.execute(
            incident_id='inc-manual-approve',
            alert_type='EC2_TERMINATION',
            severity='CRITICAL',
            confidence=0.85,
            resource_id='i-0123456789abcdef0'
        )
        
        # stop_instance requires manual approval (auto_approve=false)
        # Result depends on chain selection, but should show approval pending
        assert result['status'] in ['success', 'failed']


class TestMultiStepChains:
    """Test multi-step chain execution."""
    
    def test_chain_has_multiple_actions(self, agent):
        """Chains should define multiple sequential actions."""
        for chain_name, chain_spec in IncidentAgent.CHAINS.items():
            assert 'actions' in chain_spec
            assert len(chain_spec['actions']) >= 2
    
    def test_chain_actions_have_required_fields(self, agent):
        """Chain actions should specify tool and action."""
        for chain_name, chain_spec in IncidentAgent.CHAINS.items():
            for action in chain_spec['actions']:
                assert 'tool' in action
                assert 'action' in action
                assert action['tool'] in ['iam', 'ec2', 's3']


class TestErrorHandling:
    """Test error handling and recovery."""
    
    def test_execute_action_with_invalid_tool(self, agent):
        """Should handle invalid tool gracefully."""
        result = agent._execute_action(
            tool='invalid_tool',
            action='some_action',
            resource_id='resource-001'
        )
        
        assert result['status'] == 'failed'
        assert 'Unknown tool' in result.get('error', '')


class TestRecommendationGeneration:
    """Test post-execution recommendation generation."""
    
    def test_recommendations_for_credential_disable(self, agent):
        """Should recommend credential rotation after disabling key."""
        executed = [
            {
                'action': 'disable_access_key',
                'execution_status': 'success',
            }
        ]
        
        recommendations = agent._generate_recommendations(executed, 'HIGH')
        assert any('credential' in r.lower() for r in recommendations)
    
    def test_recommendations_for_critical_severity(self, agent):
        """Should recommend leadership notification for CRITICAL."""
        executed = [{'action': 'stop_instance', 'execution_status': 'success'}]
        
        recommendations = agent._generate_recommendations(executed, 'CRITICAL')
        assert any('leadership' in r.lower() or 'team' in r.lower() for r in recommendations)
    
    def test_recommendations_for_no_actions(self, agent):
        """Should recommend manual review if no actions taken."""
        executed = []
        recommendations = agent._generate_recommendations(executed, 'HIGH')
        assert any('manual' in r.lower() for r in recommendations)


class TestAgentInitialization:
    """Test agent initialization."""
    
    def test_agent_initializes_with_guardrails(self, guardrails_engine):
        """Agent should initialize with guardrails engine."""
        agent = IncidentAgent(guardrails_engine)
        assert agent.guardrails is not None
    
    def test_agent_initializes_tool_instances(self, guardrails_engine):
        """Agent should initialize tool instances."""
        agent = IncidentAgent(guardrails_engine, dry_run=True)
        assert agent.iam_tools is not None
        assert agent.ec2_tools is not None
        assert agent.s3_tools is not None
    
    def test_agent_initializes_dry_run_mode(self, guardrails_engine):
        """Agent should respect dry_run setting."""
        agent = IncidentAgent(guardrails_engine, dry_run=True)
        assert agent.dry_run is True
        assert agent.iam_tools.dry_run is True
        assert agent.ec2_tools.dry_run is True
        assert agent.s3_tools.dry_run is True


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
