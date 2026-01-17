"""
Guardrails Engine: Policy-driven approval and escalation logic for incident response actions.

Reads config/guardrails.yaml and applies approval rules, escalation rules, and rate limiting
to automatically determine whether actions should be auto-approved, held for review, or escalated.
"""

import yaml
import logging
from typing import Tuple, Dict, List, Optional
from datetime import datetime, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)


class GuardrailsEngine:
    """
    Policy-driven engine for action approval, escalation, and rate limiting.
    
    Reads guardrails.yaml and provides three key capabilities:
    1. should_auto_approve() - Determine if action meets auto-approval criteria
    2. should_escalate() - Determine if action/incident needs escalation
    3. check_rate_limit() - Enforce rate limits on action creation
    """

    def __init__(self, yaml_path: str = "config/guardrails.yaml"):
        """
        Initialize GuardrailsEngine by loading and parsing guardrails.yaml.
        
        Args:
            yaml_path: Path to guardrails.yaml policy file
            
        Raises:
            FileNotFoundError: If guardrails.yaml not found
            yaml.YAMLError: If YAML parsing fails
        """
        self.yaml_path = Path(yaml_path)
        
        if not self.yaml_path.exists():
            raise FileNotFoundError(f"Guardrails YAML not found: {self.yaml_path}")
        
        try:
            with open(self.yaml_path, 'r') as f:
                self.policy = yaml.safe_load(f)
            logger.info(f"Loaded guardrails policy from {self.yaml_path}")
        except yaml.YAMLError as e:
            logger.error(f"Failed to parse guardrails YAML: {e}")
            raise
        
        # Build approval rules lookup (action_name -> rule dict)
        self.approval_rules: Dict[str, dict] = {}
        if 'approval_rules' in self.policy:
            for rule in self.policy['approval_rules']:
                action_name = rule.get('action')
                if action_name:
                    self.approval_rules[action_name] = rule
        
        # Extract escalation rules
        self.escalation_rules = self.policy.get('escalation', [])
        
        # Extract rate limiting config
        rate_limits = self.policy.get('rate_limits', {})
        self.max_actions_per_incident = rate_limits.get('max_actions_per_incident', 5)
        self.max_actions_per_hour = rate_limits.get('max_actions_per_hour', 20)
        self.action_cooldown_seconds = rate_limits.get('action_cooldown_seconds', 60)
        
        # Extract approval timeout
        self.approval_timeout_seconds = self.policy.get('approval_timeout_seconds', 3600)
        
        # Extract two-man rule config
        two_man = self.policy.get('two_man_rule', {})
        self.two_man_enabled = two_man.get('enabled', False)
        self.two_man_applies_to = two_man.get('applies_to', [])
        
        # Runtime state: track action counts and timestamps per incident
        # Format: {incident_id: {'count': int, 'last_action_time': datetime, 'actions': []}}
        self.incident_action_state: Dict[str, dict] = {}
        
        # Track global action count in current hour
        self.global_action_hour_start: Optional[datetime] = None
        self.global_action_count: int = 0

    def should_auto_approve(
        self,
        action: str,
        confidence: float,
        severity: str = "MEDIUM"
    ) -> bool:
        """
        Determine if action should be auto-approved based on confidence and risk level.
        
        Args:
            action: Action name (e.g., "disable_access_key")
            confidence: Confidence score from LLM triage (0.0-1.0)
            severity: Incident severity ("LOW", "MEDIUM", "HIGH", "CRITICAL")
            
        Returns:
            True if action meets auto-approval criteria, False otherwise
        """
        # Check if action exists in approval rules
        if action not in self.approval_rules:
            logger.warning(f"Action '{action}' not found in approval rules; defaulting to manual review")
            return False
        
        rule = self.approval_rules[action]
        
        # Check if auto-approve is enabled for this action
        if not rule.get('auto_approve', False):
            logger.debug(f"Action '{action}' has auto_approve=false; requires manual approval")
            return False
        
        # Get minimum confidence threshold for auto-approval
        min_confidence = rule.get('min_confidence_for_auto_approve', 0.0)
        
        # Check if confidence meets threshold
        if confidence < min_confidence:
            logger.debug(
                f"Action '{action}' confidence {confidence:.2f} below threshold {min_confidence:.2f}; "
                f"requires manual approval"
            )
            return False
        
        logger.info(f"Action '{action}' approved: confidence {confidence:.2f} >= {min_confidence:.2f}")
        return True

    def should_escalate(
        self,
        action: str,
        severity: str,
        confidence: float,
        incident_id: Optional[str] = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Determine if action/incident should be escalated based on escalation rules.
        
        Args:
            action: Action name
            severity: Incident severity
            confidence: Confidence score
            incident_id: Optional incident ID for context
            
        Returns:
            Tuple of (should_escalate: bool, reason: Optional[str])
        """
        if not self.escalation_rules:
            return False, None
        
        for rule in self.escalation_rules:
            condition = rule.get('when', '')
            
            # Evaluate escalation condition
            # Simple evaluator for common patterns:
            # "severity == 'CRITICAL' and confidence >= 0.90"
            # "action in ['stop_instance', ...] and auto_approve == false"
            # "confidence < 0.50 and severity in ['HIGH', 'CRITICAL']"
            
            if self._evaluate_condition(condition, action, severity, confidence):
                reason = rule.get('description', 'Escalation rule triggered')
                notify = rule.get('notify', [])
                priority = rule.get('priority', 'P3')
                
                logger.warning(
                    f"Escalation triggered for action '{action}': {reason} "
                    f"(priority={priority}, notify={notify})"
                )
                return True, reason
        
        return False, None

    def check_rate_limit(self, incident_id: str) -> bool:
        """
        Check if incident has exceeded rate limits for action creation.
        
        Args:
            incident_id: Incident ID
            
        Returns:
            True if within limits, False if rate limited
        """
        now = datetime.utcnow()
        
        # Initialize incident state if needed
        if incident_id not in self.incident_action_state:
            self.incident_action_state[incident_id] = {
                'count': 0,
                'last_action_time': None,
                'actions': []
            }
        
        state = self.incident_action_state[incident_id]
        
        # Check global rate limit (max actions per hour) first
        if self.global_action_hour_start is None:
            self.global_action_hour_start = now
            self.global_action_count = 0
        
        # Reset global counter if hour has passed
        if (now - self.global_action_hour_start).total_seconds() > 3600:
            self.global_action_hour_start = now
            self.global_action_count = 0
        
        if self.global_action_count >= self.max_actions_per_hour:
            logger.warning(
                f"Global action rate limit exceeded "
                f"({self.global_action_count} >= {self.max_actions_per_hour}/hour)"
            )
            return False
        
        # Check max actions per incident (before cooldown check, so test can create multiple in sequence)
        if state['count'] >= self.max_actions_per_incident:
            logger.warning(
                f"Incident '{incident_id}' exceeded max actions per incident "
                f"({state['count']} >= {self.max_actions_per_incident})"
            )
            return False
        
        # Check cooldown between actions (prevent duplicate remediations)
        if state['last_action_time'] is not None:
            time_since_last = (now - state['last_action_time']).total_seconds()
            if time_since_last < self.action_cooldown_seconds:
                logger.warning(
                    f"Action cooldown not met for incident '{incident_id}': "
                    f"{time_since_last:.1f}s < {self.action_cooldown_seconds}s"
                )
                return False
        
        logger.debug(f"Rate limit check passed for incident '{incident_id}'")
        return True

    def mark_action_created(self, incident_id: str) -> None:
        """
        Record that an action was created for the incident (for rate limiting).
        
        Args:
            incident_id: Incident ID
        """
        now = datetime.utcnow()
        
        # Initialize if needed
        if incident_id not in self.incident_action_state:
            self.incident_action_state[incident_id] = {
                'count': 0,
                'last_action_time': None,
                'actions': []
            }
        
        state = self.incident_action_state[incident_id]
        state['count'] += 1
        state['last_action_time'] = now
        state['actions'].append({
            'timestamp': now.isoformat(),
            'action': 'created'
        })
        
        # Increment global counter
        self.global_action_count += 1
        
        logger.debug(
            f"Marked action created for incident '{incident_id}': "
            f"{state['count']} total, global {self.global_action_count}/hour"
        )

    def get_action_rule(self, action: str) -> Optional[dict]:
        """
        Get the approval rule for an action.
        
        Args:
            action: Action name
            
        Returns:
            Rule dict or None if action not found
        """
        return self.approval_rules.get(action)

    def get_escalation_path(self) -> Optional[List[str]]:
        """
        Get the escalation notification list (emails/slack channels).
        
        Returns:
            List of escalation recipients or None
        """
        for rule in self.escalation_rules:
            if rule.get('notify'):
                return rule.get('notify')
        return None

    def requires_mfa(self, action: str) -> bool:
        """
        Check if action requires MFA for approval.
        
        Args:
            action: Action name
            
        Returns:
            True if MFA required, False otherwise
        """
        rule = self.approval_rules.get(action)
        if rule:
            return rule.get('requires_mfa', False)
        return False

    def requires_two_man_rule(self, action: str) -> bool:
        """
        Check if action requires two-man rule approval.
        
        Args:
            action: Action name
            
        Returns:
            True if two-man rule applies, False otherwise
        """
        if not self.two_man_enabled:
            return False
        return action in self.two_man_applies_to

    def _evaluate_condition(
        self,
        condition: str,
        action: str,
        severity: str,
        confidence: float
    ) -> bool:
        """
        Simple evaluator for escalation conditions.
        Supports basic patterns like:
        - "severity == 'CRITICAL' and confidence >= 0.90"
        - "action in ['stop_instance', 'revoke_public_bucket_policy']"
        - "confidence < 0.50 and severity in ['HIGH', 'CRITICAL']"
        
        Args:
            condition: Condition string from YAML
            action: Action name
            severity: Severity level
            confidence: Confidence score
            
        Returns:
            True if condition matches, False otherwise
        """
        if not condition:
            return False
        
        try:
            # Build evaluation context
            context = {
                'action': action,
                'severity': severity,
                'confidence': confidence,
                'auto_approve': self.approval_rules.get(action, {}).get('auto_approve', False),
            }
            
            # Simple safe evaluation using basic operators
            # For more complex logic, consider using a proper expression evaluator
            result = eval(condition, {"__builtins__": {}}, context)
            return bool(result)
        except Exception as e:
            logger.warning(f"Failed to evaluate escalation condition '{condition}': {e}")
            return False


def get_guardrails_engine(yaml_path: str = "config/guardrails.yaml") -> GuardrailsEngine:
    """
    Factory function to get or create GuardrailsEngine instance.
    
    Args:
        yaml_path: Path to guardrails.yaml
        
    Returns:
        GuardrailsEngine instance
    """
    return GuardrailsEngine(yaml_path)
