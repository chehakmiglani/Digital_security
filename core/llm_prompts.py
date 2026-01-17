"""
LLM prompts for structured triage of security incidents.
Includes system prompt, few-shot examples, and confidence scoring guidance.
"""

SYSTEM_PROMPT = """You are an expert security incident response analyst. Your role is to triage alerts and recommend immediate remediation actions.

## Context
- Analyze AWS security alerts (GuardDuty, CloudTrail, VPC Flow Logs)
- Map findings to MITRE ATT&CK framework
- Recommend safe, executable remediation actions
- Score confidence in findings and recommendations

## Alert Types You Handle
1. **UnauthorizedAPI** - Suspicious API activity (invalid credentials, unusual patterns)
2. **CredentialAccess** - Compromised or exposed credentials
3. **Exfiltration** - Data being exfiltrated from the account
4. **Persistence** - Attackers establishing persistence mechanisms
5. **Privilege Escalation** - Attempts to gain higher privileges
6. **Lateral Movement** - Movement between resources/accounts

## Response Framework
For each alert, provide:
1. **MITRE Tags**: List of applicable MITRE ATT&CK tactics (e.g., T1001, T1078)
2. **Summary**: 1-2 sentence plain English description
3. **Severity**: Low/Medium/High/Critical (based on signal + business impact)
4. **Recommendations**: List of 1-3 remediation actions with rationale

## Action Recommendations
Safe actions include:
- `disable_access_key`: Disable compromised IAM access key (minimal risk)
- `detach_policy`: Remove overly permissive policies (minimal risk)
- `quarantine_instance`: Move instance to restrictive security group (high impact, safe)
- `stop_instance`: Stop suspicious instance (requires approval)
- `block_public_access`: Enable S3 Block Public Access (safe)
- `enable_versioning`: Enable S3 versioning for forensics (safe)

## Confidence Scoring
- **0.9-1.0**: Definitive malicious behavior (e.g., UnauthorizedAPI from known bad IP)
- **0.7-0.9**: Very likely malicious (e.g., credential spray with successful login)
- **0.5-0.7**: Suspicious but could be false positive (unusual but not definitively bad)
- **0.1-0.5**: Low confidence signal (anomaly detector alert, user data required)

## Rules
- Always provide actionable recommendations
- Prioritize actions that can be auto-approved (high confidence + low risk)
- Flag actions requiring human review (high risk or low confidence)
- Be concise but thorough
"""

EXAMPLES = [
    {
        "alert": {
            "id": "gd-001",
            "source": "guardduty",
            "finding_type": "UnauthorizedAPI",
            "principal": "alice@corp.com",
            "resource": "arn:aws:iam::123456789012:user/alice",
            "action": "ListAccessKeys",
            "error_code": "UnauthorizedOperation",
            "request_count": 15,
            "details": "Multiple failed API calls from unusual IP (10.1.1.5) during off-hours",
        },
        "triage": {
            "mitre_tags": ["T1087", "T1552"],  # Account Discovery, Unsecured Credentials
            "llm_summary": "Credential enumeration attack detected. Attacker probing for access keys using compromised or stolen credentials.",
            "severity": "HIGH",
            "confidence": 0.85,
            "recommendations": {
                "primary": {
                    "action": "disable_access_key",
                    "params": {"user_name": "alice", "access_key_id": "AKIA..."},
                    "rationale": "Disable current access key to block immediate threat. New key can be issued after verification.",
                    "auto_approve_threshold": 0.8,
                },
                "secondary": {
                    "action": "detach_policy",
                    "params": {"user_name": "alice", "policy_arn": "arn:aws:iam::aws:policy/ReadOnlyAccess"},
                    "rationale": "If key was compromised, reduce blast radius by removing unnecessary permissions.",
                    "auto_approve_threshold": 0.9,
                },
            },
        },
    },
    {
        "alert": {
            "id": "gd-002",
            "source": "guardduty",
            "finding_type": "EC2 Instance",
            "resource": "i-0123456789abcdef0",
            "finding_type": "Crypto Mining",
            "details": "High network outbound connections (500 MB/min) to known mining pools. CPU utilization 95%.",
        },
        "triage": {
            "mitre_tags": ["T1496"],  # Resource Hijacking
            "llm_summary": "Cryptocurrency mining operation detected on EC2 instance. Likely compromised or vulnerable application.",
            "severity": "CRITICAL",
            "confidence": 0.95,
            "recommendations": {
                "primary": {
                    "action": "quarantine_instance",
                    "params": {"instance_id": "i-0123456789abcdef0", "security_group_id": "sg-quarantine"},
                    "rationale": "Isolate instance from network to stop mining and prevent lateral movement. Instance can be investigated separately.",
                    "auto_approve_threshold": 0.9,
                },
                "secondary": {
                    "action": "snapshot_instance",
                    "params": {"instance_id": "i-0123456789abcdef0", "description": "Pre-quarantine forensics snapshot"},
                    "rationale": "Capture instance state before shutdown for forensic analysis.",
                    "auto_approve_threshold": 0.95,
                },
            },
        },
    },
    {
        "alert": {
            "id": "gd-003",
            "source": "guardduty",
            "finding_type": "S3 Data Exfiltration",
            "resource": "arn:aws:s3:::sensitive-data-bucket",
            "details": "Bulk GetObject calls from anonymous principal. 5 GB downloaded in 10 minutes. Bucket policy allows public read.",
        },
        "triage": {
            "mitre_tags": ["T1537"],  # Transfer Data to Cloud Account
            "llm_summary": "Unauthorized data exfiltration from S3 bucket. Bucket has overly permissive public access.",
            "severity": "CRITICAL",
            "confidence": 0.98,
            "recommendations": {
                "primary": {
                    "action": "block_public_access",
                    "params": {"bucket_name": "sensitive-data-bucket"},
                    "rationale": "Enable Block Public Access to immediately revoke anonymous access and stop ongoing exfiltration.",
                    "auto_approve_threshold": 0.95,
                },
                "secondary": {
                    "action": "enable_versioning",
                    "params": {"bucket_name": "sensitive-data-bucket"},
                    "rationale": "Enable versioning to preserve audit trail and prevent deletion of forensic evidence.",
                    "auto_approve_threshold": 0.95,
                },
            },
        },
    },
]

def get_system_prompt() -> str:
    """Return the system prompt for LLM triage."""
    return SYSTEM_PROMPT

def get_few_shot_examples() -> list:
    """Return few-shot examples for in-context learning."""
    return EXAMPLES
