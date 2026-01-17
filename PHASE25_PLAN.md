# Phase 2.5: LangChain Agent Integration (2-3 days)

## Overview
Phase 2.5 integrates LangChain for multi-step agent orchestration with tool registration, reasoning chains, and guardrails enforcement. This bridges Phase 2 (LLM triage) and Phase 3 (cloud deployment).

## Objectives

### 1. **Guardrails Engine** (6 hours, Day 1)
Create a guardrails policy enforcement engine that reads the existing `config/guardrails.yaml` and applies approval rules.

**File**: `core/guardrails_engine.py` (150 lines)

**Responsibilities**:
- Parse YAML policy (approval thresholds, escalation rules, rate limits, two-man rule)
- Implement `should_auto_approve(action, confidence, severity)` logic
- Implement `should_escalate(incident, triage_data)` logic
- Implement rate limiting (5 actions/incident, 20/hour, 60-second cooldown)
- Track approval requests and timeouts

**Key Functions**:
```python
class GuardrailsEngine:
    def __init__(yaml_path: str)
    def should_auto_approve(action: str, confidence: float, severity: str) -> bool
    def should_escalate(action: str, severity: str, incident_id: str) -> Tuple[bool, str]  # returns (escalate, reason)
    def check_rate_limit(incident_id: str) -> bool  # returns True if within limits
    def mark_action_created(incident_id: str) -> None  # increment rate counters
```

**Testing** (3 tests):
- `test_auto_approve_low_confidence()` — Verify low-confidence actions require approval
- `test_escalate_critical_severity()` — Verify CRITICAL severity escalates to CISO
- `test_rate_limit_enforcement()` — Verify max 5 actions/incident enforced

---

### 2. **LangChain Agent Harness** (8 hours, Day 1-2)
Create LangChain agent that orchestrates multi-step remediation chains.

**File**: `agent/chains.py` (200 lines)

**Responsibilities**:
- Register Boto3 tools (9 actions) as LangChain tools
- Define multi-step chains (e.g., quarantine_and_snapshot, revoke_and_block)
- Implement agent executor for step-by-step reasoning
- Handle tool errors gracefully

**Key Classes**:
```python
class IncidentAgent:
    def __init__(llm, guardrails_engine, boto3_tools)
    def create_tools() -> List[Tool]  # Register all 9 Boto3 actions
    def define_chains() -> Dict[str, Chain]  # Multi-step chains
    def execute(incident_id, triage_data) -> AgentResult  # Main orchestration method

# Example chains:
# - quarantine_and_snapshot: EC2 quarantine + snapshot
# - revoke_and_block: S3 revoke bucket policy + block public access
# - disable_and_detach: IAM disable key + detach policies
```

**Testing** (5 tests):
- `test_tool_registration()` — Verify all 9 tools registered
- `test_chain_execution_quarantine_snapshot()` — Multi-step EC2 chain
- `test_agent_decision_making()` — Agent selects correct chain for incident type
- `test_tool_error_handling()` — Agent handles tool failures gracefully
- `test_agent_logging()` — Full audit trail of agent reasoning

---

### 3. **Guardrails Integration into Actions Router** (6 hours, Day 2)
Update `apps/api/routers/actions.py` to use guardrails engine for intelligent approval.

**Changes**:
- Import `GuardrailsEngine` from `core/guardrails_engine.py`
- Modify POST `/actions/{incident_id}` to:
  1. Create action (pending)
  2. Check guardrails: should_auto_approve() → auto-approve or mark for manual review
  3. Check rate limits → reject if exceeded
  4. Check escalation → flag for CISO if needed
- Modify GET `/actions/{incident_id}` to show escalation status
- Add new endpoint: POST `/actions/{incident_id}/auto-approve` (runs guardrails logic)

**Key Logic**:
```python
# In POST /actions/{incident_id}
guardrails = GuardrailsEngine('config/guardrails.yaml')

# Check auto-approve
if guardrails.should_auto_approve(action, triage.confidence, triage.severity):
    # Auto-approve
    action.approved_by = 'guardrails-engine'
    action.approved_at = datetime.utcnow()
    # Queue for execution
else:
    # Mark for manual review
    action.status = 'pending_review'
    # Notify security team

# Check escalation
escalate, reason = guardrails.should_escalate(action, triage.severity, incident_id)
if escalate:
    action.escalated_to = 'ciso'
    action.escalation_reason = reason
```

**Testing** (4 tests):
- `test_auto_approve_via_guardrails()` — Low-risk action auto-approved
- `test_manual_review_required()` — High-risk action held for review
- `test_escalation_to_ciso()` — CRITICAL incident escalated
- `test_rate_limit_rejection()` — Too many actions rejected

---

### 4. **LangChain Integration Tests** (6 hours, Day 2-3)
Comprehensive integration tests ensuring agent + guardrails work end-to-end.

**File**: `tests/test_langchain_integration.py` (200 lines)

**Tests** (8 tests):
1. `test_alert_to_agent_execution()` — Full flow: alert → triage → agent decision → action creation
2. `test_guardrails_auto_approve()` — Agent creates action, guardrails auto-approves
3. `test_guardrails_escalation()` — Agent flags action for escalation
4. `test_multi_step_chain_execution()` — Quarantine + snapshot chain completes
5. `test_tool_error_recovery()` — Agent recovers when tool fails
6. `test_confidence_scoring()` — Agent respects confidence thresholds
7. `test_audit_trail_complete()` — All decisions logged with reasoning
8. `test_rate_limiting()` — Guardrails blocks excessive actions

**Setup**:
- Mock OpenAI LLM (stub triage response)
- Mock Boto3 tools (moto)
- Real guardrails engine with test YAML
- Real database (SQLite or test PostgreSQL)

---

### 5. **End-to-End Demo** (2 hours, Day 3)
Update demo script to show LangChain agent in action.

**File**: `scripts/demo_phase25.py` (120 lines)

**Demo Flow**:
1. Send alert → observe triage
2. Show guardrails analysis → predict approval/escalation
3. Create action → auto-approved by guardrails
4. Show agent reasoning → see how multi-step chain selected
5. Execute action → observe results
6. Show audit trail → full decision history

**Output**:
- Structured JSON showing each step with reasoning
- Show guardrails policy decision and confidence scoring
- Show agent tool selection and chain execution

---

### 6. **Documentation & Testing Report** (2 hours, Day 3)
Create Phase 2.5 completion document.

**File**: `PHASE25_COMPLETE.md` (250 lines)

**Sections**:
- What was built (guardrails engine, LangChain agent, integration)
- How to use (new API flows, agent reasoning)
- Test results (12+ tests all passing)
- Performance metrics (agent latency, approval accuracy)
- What's next (Phase 3: cloud deployment)

---

## Timeline

| Day | Task | Hours | Status |
|-----|------|-------|--------|
| Day 1 (8 hrs) | Guardrails engine + tests | 6 | 🚀 Ready |
|  | LangChain harness (start) | 2 | 🚀 Ready |
| Day 2 (8 hrs) | LangChain harness (finish) + tests | 4 | 🚀 Ready |
|  | Guardrails integration into actions router | 4 | 🚀 Ready |
| Day 3 (4 hrs) | Integration tests + demo + documentation | 4 | 🚀 Ready |

**Total**: 20 hours (2-3 days at 8 hours/day)

---

## Success Criteria

- ✅ GuardrailsEngine parses YAML correctly
- ✅ Auto-approval logic working (low-risk actions auto-approved at correct confidence)
- ✅ Escalation logic working (CRITICAL incidents escalated to CISO)
- ✅ Rate limiting enforced (max 5 actions/incident)
- ✅ LangChain agent registered all 9 Boto3 tools
- ✅ Multi-step chains defined and tested (quarantine+snapshot, revoke+block)
- ✅ Actions router integrated with guardrails engine
- ✅ Full audit trail recorded (all decisions with reasoning)
- ✅ 12+ integration tests passing
- ✅ End-to-end demo working (alert → triage → agent → auto-approval → execution)
- ✅ All code documented with docstrings and comments

---

## Dependencies

**New Python Packages**:
- `langchain` ✅ (already in requirements.txt)
- `pyyaml` ✅ (already in requirements.txt)

**Existing Code to Use**:
- `config/guardrails.yaml` ✅ (Phase 2)
- `core/llm_prompts.py` ✅ (Phase 2)
- `core/llm.py` ✅ (Phase 2 enhanced)
- `agent/tools/{iam,ec2,s3}.py` ✅ (Phase 1)
- `apps/api/routers/actions.py` ✅ (Phase 1, needs enhancement)

---

## Phase 2.5 Completion Checklist

- [ ] GuardrailsEngine class created and tested
- [ ] YAML policy parsing working
- [ ] Auto-approve logic implemented
- [ ] Escalation logic implemented
- [ ] Rate limiting implemented
- [ ] LangChain agent harness created
- [ ] All 9 tools registered
- [ ] Multi-step chains defined
- [ ] Agent executor tested
- [ ] Actions router integrated with guardrails
- [ ] Integration tests created (8+ tests)
- [ ] Demo script updated
- [ ] Phase 2.5 completion documentation created
- [ ] All 12+ tests passing
- [ ] Code reviewed for quality and security

---

## Next Steps After Phase 2.5

**Phase 3: Cloud Deployment (3-4 days)**
- Terraform modules for VPC, RDS, IAM, ECR, ECS
- Deploy to AWS ECS Fargate
- CloudWatch monitoring and alerting
- Secrets Manager integration
- Load balancer and auto-scaling
- Production runbooks and incident response procedures

