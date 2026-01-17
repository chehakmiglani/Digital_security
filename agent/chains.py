"""
LangChain Agent Harness: Orchestrates multi-step incident response chains.

Registers Boto3 tools, defines multi-step chains (e.g., quarantine+snapshot, revoke+block),
and implements the agent executor for step-by-step reasoning and action selection.
"""

import logging
import json
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime

from agent.tools.iam import IAMActions
from agent.tools.ec2 import EC2Actions
from agent.tools.s3 import S3Actions
from core.guardrails_engine import GuardrailsEngine

logger = logging.getLogger(__name__)


class IncidentAgent:
    """
    LangChain-based agent for multi-step incident response orchestration.
    
    Responsibilities:
    1. Register all 9 Boto3 action tools as LangChain tools
    2. Define multi-step chains (e.g., quarantine_and_snapshot, revoke_and_block)
    3. Execute chains with step-by-step reasoning and logging
    4. Apply guardrails enforcement (auto-approval, escalation, rate limits)
    """

    # Define multi-step chains: each chain specifies a sequence of actions
    CHAINS = {
        'quarantine_and_snapshot': {
            'name': 'Quarantine and Snapshot Instance',
            'description': 'Isolate EC2 instance and capture disk state for forensics',
            'actions': [
                {'tool': 'ec2', 'action': 'quarantine_instance'},
                {'tool': 'ec2', 'action': 'snapshot_instance'},
            ],
            'applies_to_severity': ['MEDIUM', 'HIGH', 'CRITICAL'],
            'applies_to_type': ['EC2_MALWARE', 'EC2_CRYPTOMINING', 'EC2_UNAUTHORIZED_ACCESS'],
        },
        'disable_and_detach': {
            'name': 'Disable Key and Revoke Permissions',
            'description': 'Immediately revoke compromised AWS credentials and remove permissions',
            'actions': [
                {'tool': 'iam', 'action': 'disable_access_key'},
                {'tool': 'iam', 'action': 'detach_policy'},
            ],
            'applies_to_severity': ['HIGH', 'CRITICAL'],
            'applies_to_type': ['CREDENTIAL_COMPROMISE', 'UNAUTHORIZED_API'],
        },
        'revoke_and_block': {
            'name': 'Revoke Bucket Policy and Block Public Access',
            'description': 'Remove public access to S3 bucket and enable protective settings',
            'actions': [
                {'tool': 's3', 'action': 'revoke_public_bucket_policy'},
                {'tool': 's3', 'action': 'block_public_access'},
                {'tool': 's3', 'action': 'enable_versioning'},
            ],
            'applies_to_severity': ['HIGH', 'CRITICAL'],
            'applies_to_type': ['S3_EXFILTRATION', 'DATA_EXPOSURE'],
        },
    }

    def __init__(
        self,
        guardrails_engine: GuardrailsEngine,
        dry_run: bool = True,
        region: str = "us-east-1"
    ):
        """
        Initialize IncidentAgent with guardrails engine.
        
        Args:
            guardrails_engine: GuardrailsEngine for approval/escalation logic
            dry_run: If True, all actions are dry-run (preview mode)
            region: AWS region for actions
        """
        self.guardrails = guardrails_engine
        self.dry_run = dry_run
        self.region = region
        
        # Initialize tool instances
        self.iam_tools = IAMActions(dry_run=dry_run, region=region)
        self.ec2_tools = EC2Actions(dry_run=dry_run, region=region)
        self.s3_tools = S3Actions(dry_run=dry_run, region=region)
        
        # Create LangChain tools
        self.tools = self._create_tools()
        
        logger.info(f"IncidentAgent initialized with {len(self.tools)} tools, dry_run={dry_run}")

    def _create_tools(self) -> Dict[str, Dict]:
        """
        Create tool definitions for all 9 Boto3 actions.
        
        Returns:
            Dict of tool definitions keyed by tool name
        """
        tools = {
            'iam_disable_access_key': {
                'name': 'iam_disable_access_key',
                'description': 'Disable a compromised AWS access key (IAM)',
                'params': ['user_name', 'access_key_id'],
            },
            'iam_detach_policy': {
                'name': 'iam_detach_policy',
                'description': 'Detach a policy from an IAM user (removes permissions)',
                'params': ['user_name', 'policy_arn'],
            },
            'iam_list_access_keys': {
                'name': 'iam_list_access_keys',
                'description': 'List all access keys for a user (investigation)',
                'params': ['user_name'],
            },
            'ec2_quarantine_instance': {
                'name': 'ec2_quarantine_instance',
                'description': 'Isolate EC2 instance by modifying security groups',
                'params': ['instance_id'],
            },
            'ec2_snapshot_instance': {
                'name': 'ec2_snapshot_instance',
                'description': 'Create EBS snapshots of instance volumes for forensics',
                'params': ['instance_id'],
            },
            'ec2_stop_instance': {
                'name': 'ec2_stop_instance',
                'description': 'Stop an EC2 instance (requires high confidence)',
                'params': ['instance_id'],
            },
            's3_block_public_access': {
                'name': 's3_block_public_access',
                'description': 'Enable S3 Block Public Access settings',
                'params': ['bucket_name'],
            },
            's3_revoke_public_bucket_policy': {
                'name': 's3_revoke_public_bucket_policy',
                'description': 'Remove public access from S3 bucket policy',
                'params': ['bucket_name'],
            },
            's3_enable_versioning': {
                'name': 's3_enable_versioning',
                'description': 'Enable versioning on S3 bucket for protection',
                'params': ['bucket_name'],
            },
        }
        
        logger.info(f"Created {len(tools)} tool definitions")
        return tools


    def execute(
        self,
        incident_id: str,
        alert_type: str,
        severity: str,
        confidence: float,
        resource_id: str,
        context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Execute agent to respond to incident.
        
        Args:
            incident_id: Incident ID
            alert_type: Type of alert (e.g., CREDENTIAL_COMPROMISE, EC2_CRYPTOMINING)
            severity: Severity level (LOW, MEDIUM, HIGH, CRITICAL)
            confidence: Confidence score (0.0-1.0)
            resource_id: Resource ID (user_name, instance_id, bucket_name)
            context: Optional additional context
            
        Returns:
            {
                'incident_id': str,
                'actions_executed': list,  # List of executed actions
                'reasoning': str,  # Agent reasoning
                'status': 'success' | 'partial' | 'failed',
                'recommendations': list,
                'escalated': bool,
                'timestamp': str,
            }
        """
        logger.info(f"Agent executing for incident {incident_id}: type={alert_type}, severity={severity}, confidence={confidence:.2f}")
        
        result = {
            'incident_id': incident_id,
            'actions_executed': [],
            'reasoning': '',
            'status': 'pending',
            'recommendations': [],
            'escalated': False,
            'timestamp': datetime.utcnow().isoformat(),
        }
        
        # Check rate limiting
        if not self.guardrails.check_rate_limit(incident_id):
            logger.warning(f"Incident {incident_id} exceeded rate limits")
            result['status'] = 'failed'
            result['reasoning'] = 'Rate limit exceeded'
            return result
        
        # Select chain based on alert type
        chain = self._select_chain(alert_type, severity)
        
        if not chain:
            logger.warning(f"No chain found for alert type {alert_type}")
            result['reasoning'] = f'No applicable chain for alert type {alert_type}'
            result['status'] = 'failed'
            return result
        
        logger.info(f"Selected chain: {chain['name']}")
        result['reasoning'] = f"Executing chain: {chain['name']}"
        
        # Execute each action in the chain
        executed_actions = []
        for action_spec in chain['actions']:
            tool_name = action_spec['tool']
            action_name = action_spec['action']
            
            # Check guardrails: should we auto-approve this action?
            should_auto_approve = self.guardrails.should_auto_approve(
                action=action_name,
                confidence=confidence,
                severity=severity
            )
            
            # Check escalation
            should_escalate, escalation_reason = self.guardrails.should_escalate(
                action=action_name,
                severity=severity,
                confidence=confidence,
                incident_id=incident_id
            )
            
            action_result = {
                'tool': tool_name,
                'action': action_name,
                'resource_id': resource_id,
                'auto_approved': should_auto_approve,
                'escalated': should_escalate,
                'escalation_reason': escalation_reason,
                'execution_status': 'pending',
                'result': None,
            }
            
            # Execute action if auto-approved
            if should_auto_approve:
                try:
                    exec_result = self._execute_action(tool_name, action_name, resource_id)
                    action_result['execution_status'] = exec_result.get('status', 'failed')
                    action_result['result'] = exec_result
                    logger.info(f"Action {action_name} executed: {exec_result.get('status')}")
                except Exception as e:
                    action_result['execution_status'] = 'failed'
                    action_result['result'] = {'error': str(e)}
                    logger.error(f"Action {action_name} failed: {e}")
            else:
                action_result['execution_status'] = 'pending_approval'
                logger.info(f"Action {action_name} awaiting approval")
            
            executed_actions.append(action_result)
            
            # Mark action created for rate limiting
            self.guardrails.mark_action_created(incident_id)
            
            # Track escalations
            if should_escalate:
                result['escalated'] = True
        
        result['actions_executed'] = executed_actions
        result['status'] = 'success' if executed_actions else 'failed'
        result['recommendations'] = self._generate_recommendations(executed_actions, severity)
        
        logger.info(f"Agent execution complete: {len(executed_actions)} actions, escalated={result['escalated']}")
        return result

    def _select_chain(self, alert_type: str, severity: str) -> Optional[Dict[str, Any]]:
        """
        Select appropriate chain based on alert type and severity.
        
        Args:
            alert_type: Alert type (e.g., CREDENTIAL_COMPROMISE)
            severity: Severity level
            
        Returns:
            Chain dict or None
        """
        # Simple heuristic-based chain selection
        alert_type_upper = alert_type.upper().replace(' ', '_')
        
        for chain_name, chain_spec in self.CHAINS.items():
            # Check if alert type matches
            if any(t in alert_type_upper for t in chain_spec['applies_to_type']):
                if severity in chain_spec['applies_to_severity']:
                    return chain_spec
        
        # Fallback to matching first action set
        return None

    def _execute_action(self, tool: str, action: str, resource_id: str, **kwargs) -> Dict[str, Any]:
        """
        Execute a single action via Boto3 tools.
        
        Args:
            tool: Tool name (iam, ec2, s3)
            action: Action name
            resource_id: Resource identifier
            **kwargs: Additional parameters
            
        Returns:
            Execution result dict
        """
        try:
            if tool == 'iam':
                result = self.iam_tools.execute(action, user_name=resource_id, **kwargs)
            elif tool == 'ec2':
                result = self.ec2_tools.execute(action, instance_id=resource_id, **kwargs)
            elif tool == 's3':
                result = self.s3_tools.execute(action, bucket_name=resource_id, **kwargs)
            else:
                return {'status': 'failed', 'error': f'Unknown tool: {tool}'}
            
            return result
        except Exception as e:
            logger.error(f"Error executing {tool}.{action}: {e}")
            return {'status': 'failed', 'error': str(e)}

    def _generate_recommendations(
        self,
        executed_actions: List[Dict],
        severity: str
    ) -> List[str]:
        """
        Generate post-execution recommendations based on actions taken.
        
        Args:
            executed_actions: List of executed actions
            severity: Incident severity
            
        Returns:
            List of recommendation strings
        """
        recommendations = []
        
        # Check what actions were taken
        actions_taken = [a['action'] for a in executed_actions if a['execution_status'] == 'success']
        
        if 'disable_access_key' in actions_taken:
            recommendations.append("Rotate any credentials that may have been exposed")
        
        if 'quarantine_instance' in actions_taken:
            recommendations.append("Perform memory forensics on isolated instance before termination")
        
        if any('snapshot' in a for a in actions_taken):
            recommendations.append("Preserve snapshots for forensic investigation and compliance")
        
        if severity in ['CRITICAL']:
            recommendations.append("Notify security leadership and incident response team immediately")
            recommendations.append("Document all remediation actions for post-incident review")
        
        if not actions_taken:
            recommendations.append("Manual review required; automated actions were not approved")
        
        return recommendations
