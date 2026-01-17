"""
LangChain agent for multi-step incident response orchestration.
Registers Boto3 tools and implements guardrails-based approval logic.
"""

from typing import Dict, Any, List, Optional
import logging
import json
import yaml
from pathlib import Path

try:
    from langchain_core.tools import tool, Tool
    from langchain.agents import AgentExecutor, initialize_agent, AgentType
    from langchain_openai import OpenAI
    from langchain.memory import ConversationBufferMemory
except ImportError:
    raise ImportError("LangChain not installed. Run: pip install langchain langchain-core langchain-openai openai")

from agent.tools.iam import IAMActions
from agent.tools.ec2 import EC2Actions
from agent.tools.s3 import S3Actions

logger = logging.getLogger(__name__)

# Load guardrails policy
GUARDRAILS_PATH = Path(__file__).parent.parent / "config" / "guardrails.yaml"


class GuardrailsPolicy:
    """Load and enforce guardrails YAML policy."""

    def __init__(self, yaml_path: Path = GUARDRAILS_PATH):
        with open(yaml_path, "r") as f:
            self.policy = yaml.safe_load(f)
        self.approval_rules = {rule["action"]: rule for rule in self.policy["approval_rules"]}
        self.escalation_rules = self.policy.get("escalation", [])
        self.rate_limits = self.policy.get("rate_limits", {})

    def get_approval_rule(self, action: str, tool: str) -> Optional[Dict[str, Any]]:
        """Get approval rule for an action."""
        for rule in self.policy["approval_rules"]:
            if rule["action"] == action and rule["tool"] == tool:
                return rule
        return None

    def can_auto_approve(self, action: str, tool: str, confidence: float) -> bool:
        """Check if action can be auto-approved based on guardrails."""
        rule = self.get_approval_rule(action, tool)
        if not rule:
            return False
        
        if not rule.get("auto_approve", False):
            return False
        
        min_confidence = rule.get("min_confidence_for_auto_approve", 0.0)
        return confidence >= min_confidence

    def requires_mfa(self, action: str, tool: str) -> bool:
        """Check if action requires MFA approval."""
        rule = self.get_approval_rule(action, tool)
        return rule.get("requires_mfa", False) if rule else False

    def get_escalation_recipients(self, incident: Dict[str, Any]) -> List[str]:
        """Get escalation recipients based on incident severity/confidence."""
        recipients = []
        for rule in self.escalation_rules:
            # Simplified: just check severity
            if incident.get("severity") == "CRITICAL":
                recipients.extend(rule.get("notify", []))
        return list(set(recipients))


class IncidentResponseAgent:
    """LangChain agent for incident response with tool registration and guardrails."""

    def __init__(self, openai_api_key: Optional[str] = None, dry_run: bool = False):
        import os
        
        self.openai_api_key = openai_api_key or os.getenv("OPENAI_API_KEY")
        self.dry_run = dry_run
        self.llm = None
        self.agent_executor = None
        self.guardrails = GuardrailsPolicy()
        self.action_history = []  # Track actions for rate limiting
        
        if self.openai_api_key:
            self._initialize_agent()
    
    def _initialize_agent(self):
        """Initialize LangChain agent with registered tools."""
        try:
            from langchain.llms import OpenAI
            from langchain.agents import initialize_agent, AgentType, Tool
            
            self.llm = OpenAI(
                openai_api_key=self.openai_api_key,
                model_name="gpt-4o-mini",
                temperature=0.0,
            )
            
            # Register Boto3 tools
            tools = self._register_tools()
            
            # Initialize agent with memory
            memory = ConversationBufferMemory(memory_key="chat_history", return_messages=True)
            
            self.agent_executor = initialize_agent(
                tools=tools,
                llm=self.llm,
                agent=AgentType.OPENAI_FUNCTIONS,
                memory=memory,
                verbose=True,
                max_iterations=3,  # Limit multi-step chains
            )
            
            logger.info("LangChain agent initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize LangChain agent: {e}")
            self.agent_executor = None
    
    def _register_tools(self) -> List[Tool]:
        """Register Boto3 action tools for LangChain agent."""
        iam_actions = IAMActions(dry_run=self.dry_run)
        ec2_actions = EC2Actions(dry_run=self.dry_run)
        s3_actions = S3Actions(dry_run=self.dry_run)
        
        tools = [
            # IAM Tools
            Tool(
                name="disable_access_key",
                func=lambda user_name, access_key_id: iam_actions.disable_access_key(user_name, access_key_id),
                description="Disable an IAM access key for a user. Use when credentials are compromised.",
            ),
            Tool(
                name="detach_policy",
                func=lambda user_name, policy_arn: iam_actions.detach_policy(user_name, policy_arn),
                description="Detach a policy from a user to reduce permissions. Use to implement least privilege.",
            ),
            Tool(
                name="list_user_access_keys",
                func=lambda user_name: iam_actions.get_user_access_keys(user_name),
                description="List all access keys for a user for investigation.",
            ),
            
            # EC2 Tools
            Tool(
                name="quarantine_instance",
                func=lambda instance_id, security_group_id: ec2_actions.quarantine_instance(instance_id, security_group_id),
                description="Quarantine an EC2 instance by applying a restrictive security group to prevent lateral movement.",
            ),
            Tool(
                name="snapshot_instance",
                func=lambda instance_id, description: ec2_actions.snapshot_instance(instance_id, description),
                description="Create a snapshot of an EC2 instance for forensic analysis before termination.",
            ),
            Tool(
                name="stop_instance",
                func=lambda instance_id: ec2_actions.stop_instance(instance_id),
                description="Stop an EC2 instance. Use for suspicious or compromised instances.",
            ),
            
            # S3 Tools
            Tool(
                name="block_public_access",
                func=lambda bucket_name: s3_actions.block_public_access(bucket_name),
                description="Enable Block Public Access on an S3 bucket to prevent unauthorized access.",
            ),
            Tool(
                name="enable_s3_versioning",
                func=lambda bucket_name: s3_actions.enable_versioning(bucket_name),
                description="Enable versioning on an S3 bucket for immutability and forensic preservation.",
            ),
            Tool(
                name="revoke_bucket_policy",
                func=lambda bucket_name: s3_actions.revoke_public_bucket_policy(bucket_name),
                description="Remove public access from an S3 bucket policy. Use cautiously as it may disrupt applications.",
            ),
        ]
        
        return tools
    
    def recommend_actions(self, incident: Dict[str, Any]) -> Dict[str, Any]:
        """Use LangChain agent to recommend multi-step response actions."""
        if not self.agent_executor:
            logger.warning("LangChain agent not initialized. Returning empty recommendations.")
            return {"actions": [], "reason": "Agent not available"}
        
        try:
            # Build incident summary for agent
            prompt = f"""
You are a security incident response expert. Analyze this incident and recommend a sequence of 1-3 remediation actions.

Incident:
- Severity: {incident.get('severity', 'UNKNOWN')}
- Type: {incident.get('finding_type', 'UNKNOWN')}
- Description: {incident.get('description', 'No description')}
- Resource: {incident.get('resource_id', 'UNKNOWN')}
- Actor: {incident.get('actor', 'UNKNOWN')}

Context:
{json.dumps(incident.get('context', {}), indent=2)}

Recommend 1-3 remediation actions in order of priority. For each action, explain why it's needed.
Use tools available to you (disable_access_key, quarantine_instance, block_public_access, etc.).
"""
            
            response = self.agent_executor.run(input=prompt)
            
            return {
                "status": "success",
                "recommendation": response,
                "actions": self._parse_recommendations(response),
            }
        except Exception as e:
            logger.exception(f"Agent recommendation failed: {e}")
            return {"status": "failed", "error": str(e), "actions": []}
    
    def _parse_recommendations(self, response: str) -> List[Dict[str, Any]]:
        """Parse agent response to extract recommended actions."""
        # Simplified parsing - in production, use structured output
        actions = []
        
        # Look for tool names in response
        tool_names = [
            "disable_access_key", "detach_policy", "quarantine_instance",
            "snapshot_instance", "block_public_access", "enable_s3_versioning"
        ]
        
        for tool_name in tool_names:
            if tool_name in response.lower():
                actions.append({
                    "tool": tool_name,
                    "status": "recommended",
                    "reason": "Identified in agent recommendation"
                })
        
        return actions
    
    def execute_with_guardrails(
        self,
        action: str,
        tool: str,
        params: Dict[str, Any],
        confidence: float,
        incident_id: str,
    ) -> Dict[str, Any]:
        """Execute action with guardrails enforcement."""
        
        # Check guardrails
        if self.guardrails.can_auto_approve(action, tool, confidence):
            logger.info(f"Auto-approving {action} (confidence: {confidence})")
            return {
                "auto_approved": True,
                "reason": f"Confidence {confidence} exceeds auto-approval threshold",
                "requires_mfa": False,
            }
        
        # Check if action requires MFA
        requires_mfa = self.guardrails.requires_mfa(action, tool)
        
        # Get escalation recipients if needed
        escalation_recipients = []
        if not self.guardrails.can_auto_approve(action, tool, confidence):
            # Incident data needed for escalation - simplified here
            escalation_recipients = ["security-team@corp.com"]
        
        return {
            "auto_approved": False,
            "reason": f"Action requires human review (confidence: {confidence})",
            "requires_mfa": requires_mfa,
            "escalation_recipients": escalation_recipients,
        }


def create_agent(dry_run: bool = False) -> Optional[IncidentResponseAgent]:
    """Factory function to create incident response agent."""
    try:
        return IncidentResponseAgent(dry_run=dry_run)
    except Exception as e:
        logger.error(f"Failed to create agent: {e}")
        return None
