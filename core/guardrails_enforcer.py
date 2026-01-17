"""
Guardrails enforcement for action approval.
Reads config/guardrails.yaml and enforces approval rules, thresholds, and escalation.
"""

from typing import Dict, Any, List, Optional
import yaml
from pathlib import Path
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

GUARDRAILS_PATH = Path(__file__).parent.parent / "config" / "guardrails.yaml"


class ApprovalDecision:
    """Result of guardrails-based approval decision."""
    
    def __init__(
        self,
        approved: bool,
        reason: str,
        confidence_threshold: float,
        requires_mfa: bool = False,
        escalate_to: List[str] = None,
        priority: str = "P3",
    ):
        self.approved = approved
        self.reason = reason
        self.confidence_threshold = confidence_threshold
        self.requires_mfa = requires_mfa
        self.escalate_to = escalate_to or []
        self.priority = priority
        self.decision_time = datetime.utcnow()
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "approved": self.approved,
            "reason": self.reason,
            "confidence_threshold": self.confidence_threshold,
            "requires_mfa": self.requires_mfa,
            "escalate_to": self.escalate_to,
            "priority": self.priority,
            "decision_time": self.decision_time.isoformat() + "Z",
        }


class GuardrailsEnforcer:
    """Enforce approval rules, rate limiting, and escalation policies."""
    
    def __init__(self, yaml_path: Path = GUARDRAILS_PATH):
        with open(yaml_path, "r") as f:
            self.policy = yaml.safe_load(f)
        
        self.approval_rules = {
            (rule["tool"], rule["action"]): rule
            for rule in self.policy.get("approval_rules", [])
        }
        self.escalation_rules = self.policy.get("escalation", [])
        self.rate_limits = self.policy.get("rate_limits", {})
        self.two_man_rule = self.policy.get("two_man_rule", {})
        self.action_history = []  # Track recent actions for rate limiting
    
    def evaluate_approval(
        self,
        action: str,
        tool: str,
        confidence: float,
        severity: Optional[str] = None,
        incident_context: Optional[Dict[str, Any]] = None,
    ) -> ApprovalDecision:
        """Evaluate if action should be auto-approved based on guardrails."""
        
        rule = self.approval_rules.get((tool, action))
        
        if not rule:
            # Unknown action - require manual approval
            return ApprovalDecision(
                approved=False,
                reason=f"Unknown action '{action}' for tool '{tool}'. Manual approval required.",
                confidence_threshold=1.0,
                requires_mfa=True,
                escalate_to=["security-team@corp.com"],
                priority="P1",
            )
        
        # Check if action can be auto-approved
        if rule.get("auto_approve", False):
            min_threshold = rule.get("min_confidence_for_auto_approve", 0.0)
            
            if confidence >= min_threshold:
                logger.info(
                    f"AUTO-APPROVED: {action} on {tool} "
                    f"(confidence {confidence:.2f} >= threshold {min_threshold:.2f})"
                )
                return ApprovalDecision(
                    approved=True,
                    reason=f"Auto-approved: confidence {confidence:.2f} exceeds threshold {min_threshold:.2f}",
                    confidence_threshold=min_threshold,
                    requires_mfa=False,
                )
        
        # Action requires manual approval
        requires_mfa = rule.get("requires_mfa", False)
        escalation_recipients = self._get_escalation_recipients(severity, action)
        priority = self._get_priority(severity, action)
        
        return ApprovalDecision(
            approved=False,
            reason=f"Manual approval required for {action}. "
                   f"Confidence {confidence:.2f} below threshold {rule.get('min_confidence_for_auto_approve', 'N/A')}",
            confidence_threshold=rule.get("min_confidence_for_auto_approve", 0.0),
            requires_mfa=requires_mfa,
            escalate_to=escalation_recipients,
            priority=priority,
        )
    
    def _get_escalation_recipients(self, severity: Optional[str], action: str) -> List[str]:
        """Get escalation recipients based on severity and action."""
        recipients = set()
        
        for rule in self.escalation_rules:
            condition = rule.get("when", "")
            
            # Simplified condition matching
            if severity == "CRITICAL" and "CRITICAL" in condition:
                recipients.update(rule.get("notify", []))
            
            if "revoke_public_bucket_policy" in condition and action == "revoke_public_bucket_policy":
                recipients.update(rule.get("notify", []))
            
            if action == "stop_instance" and "stop_instance" in condition:
                recipients.update(rule.get("notify", []))
        
        return list(recipients)
    
    def _get_priority(self, severity: Optional[str], action: str) -> str:
        """Determine escalation priority."""
        if severity == "CRITICAL":
            return "P1"
        
        high_risk_actions = ["stop_instance", "revoke_public_bucket_policy"]
        if action in high_risk_actions:
            return "P2"
        
        return "P3"
    
    def check_rate_limits(self, incident_id: str) -> bool:
        """Check if action rate limits are exceeded."""
        max_actions = self.rate_limits.get("max_actions_per_incident", 5)
        
        # Count recent actions for this incident
        recent_count = sum(
            1 for a in self.action_history
            if a["incident_id"] == incident_id
        )
        
        if recent_count >= max_actions:
            logger.warning(
                f"Rate limit exceeded for incident {incident_id}: "
                f"{recent_count}/{max_actions} actions"
            )
            return False
        
        return True
    
    def track_action(self, incident_id: str, action: str, tool: str) -> None:
        """Track action execution for rate limiting."""
        self.action_history.append({
            "incident_id": incident_id,
            "action": action,
            "tool": tool,
            "timestamp": datetime.utcnow(),
        })
        
        # Clean up old entries (older than 1 hour)
        cutoff = datetime.utcnow().timestamp() - 3600
        self.action_history = [
            a for a in self.action_history
            if a["timestamp"].timestamp() > cutoff
        ]
    
    def requires_two_man_rule(self, action: str) -> bool:
        """Check if action requires two-man rule approval."""
        if not self.two_man_rule.get("enabled", False):
            return False
        
        applies_to = self.two_man_rule.get("applies_to", [])
        return action in applies_to
