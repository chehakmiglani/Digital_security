# Incident Agent: Detailed Project Overview

**Current Status**: Phase 2 Complete (Phase 2.5 LangChain Ready to Start)

---

## Executive Summary

**Incident Agent** is an AI-powered AWS security incident response system that:
1. **Ingests** security alerts (AWS GuardDuty, CloudTrail, VPC Flow Logs)
2. **Triages** incidents using LLM (GPT-4o) with MITRE ATT&CK mapping
3. **Recommends** safe, executable remediation actions (disable IAM keys, quarantine instances, block S3 public access)
4. **Enforces** human-in-the-loop approval with confidence-based auto-approval
5. **Executes** approved actions safely via Boto3 wrappers with dry-run support
6. **Audits** all actions with complete audit trail for compliance

---

## Architecture Overview

### Data Flow
```
AWS Security Alerts (GuardDuty, CloudTrail)
        ↓
POST /alerts/ingest
        ↓
Alert Normalization & Incident Creation
        ↓
Background Worker Triage:
  - Fetch context (AWS lookups: actor profile, resource tags, etc.)
  - Package evidence (incident + context → JSON bundle)
  - LLM analysis (OpenAI function-calling with MITRE mapping)
        ↓
Triage Result stored in DB (mitre_tags, llm_summary, confidence, recommendations)
        ↓
POST /actions/{incident_id} - Create action from recommendation
        ↓
POST /actions/{action_id}/dry_run - Preview changes (non-destructive)
        ↓
Human Review + Approval:
  POST /actions/{action_id}/approve
        ↓
Background Execution Worker:
  - Instantiate Boto3 tool (IAMActions, EC2Actions, S3Actions)
  - Execute action with pre/post logging
  - Mark action.status = "success" or "failed"
        ↓
GET /incidents/{id}/case - View complete case (incident + triage + evidence + actions)
```

---

## Tech Stack (Pinned Versions)

| Component | Technology | Version | Purpose |
|-----------|-----------|---------|---------|
| **API Server** | FastAPI | 0.100.0 | REST API for alert ingestion, incident querying, action approval |
| **Language** | Python | 3.11 | Core implementation |
| **Database** | PostgreSQL | 15 | Incident/triage/evidence/action storage (local: Docker) |
| **ORM** | SQLAlchemy | 1.4.52 | Database models & queries |
| **Migrations** | Alembic | 1.11.1 | Schema versioning |
| **LLM** | OpenAI API | 1.0.0 | GPT-4o for triage (function-calling) |
| **AWS SDK** | boto3 | 1.28.27 | EC2, IAM, S3 remediation actions |
| **Testing** | pytest | 7.4.0 | Unit/integration tests |
| **AWS Mocking** | moto | 4.2.0 | Mock AWS services for testing (no real costs) |
| **HTTP Client** | httpx | 0.24.1 | FastAPI TestClient |
| **Env Mgmt** | python-dotenv | 1.0.0 | .env file loading |
| **ASGI Server** | Uvicorn | 0.23.2 | Production ASGI app server |
| **Validation** | Pydantic | 1.10.12 | Request/response schemas & OpenAPI docs |
| **LangChain** | langchain | 0.1.0 | Multi-step agent orchestration (Phase 2.5) |

---

## Project Structure

```
incident-agent/
├── .github/
│   └── workflows/
│       └── test-build.yml                 # CI/CD: test + build + deploy
├── agent/
│   ├── __init__.py
│   └── tools/
│       ├── __init__.py                    # Exports IAMActions, EC2Actions, S3Actions
│       ├── base.py                        # AWSActionBase: dry-run, logging, idempotency
│       ├── iam.py                         # IAMActions: disable_access_key, detach_policy
│       ├── ec2.py                         # EC2Actions: quarantine_instance, snapshot, stop
│       └── s3.py                          # S3Actions: block_public_access, enable_versioning
├── apps/
│   ├── api/
│   │   ├── main.py                        # FastAPI app entry point, routers wiring
│   │   ├── deps.py                        # Dependency injection (get_db, get_session)
│   │   └── routers/
│   │       ├── __init__.py
│   │       ├── alerts.py                  # POST /alerts/ingest endpoint
│   │       ├── incidents.py               # GET /incidents, /{id}, /{id}/triage, /{id}/evidence, /{id}/case
│   │       └── actions.py                 # POST/GET /actions, /dry_run, /approve, /deny
│   └── worker/
│       └── worker.py                      # Background triage worker: lookups → evidence → LLM → DB
├── config/
│   └── guardrails.yaml                    # Approval policy: 9 actions, thresholds, escalation, rate limits
├── core/
│   ├── db/
│   │   └── session.py                     # SQLAlchemy engine, SessionLocal, Base declarative
│   ├── llm.py                             # OpenAI function-calling wrapper (with new prompts)
│   ├── llm_prompts.py                     # System prompt + 3 few-shot examples (Phase 2)
│   ├── evidence.py                        # Package incident + lookups → JSON + hash
│   └── models/
│       ├── models.py                      # SQLAlchemy ORM: Incident, Triage, Evidence, Action
│       └── schemas.py                     # Pydantic: AlertIn, IncidentOut, TriageOut, EvidenceOut, ActionOut
├── data/
│   └── sample_alerts/                     # 3 realistic GuardDuty alerts (Phase 2)
│       ├── alert_unauthorized_api.json    # UnauthorizedAPI: credential enumeration
│       ├── alert_crypto_mining.json       # Cryptomining on EC2
│       └── alert_s3_exfiltration.json     # Data exfiltration from S3
├── scripts/
│   ├── demo.py                            # End-to-end demo (alert → triage → action → approve → execute)
│   └── replay_alerts.py                   # Send sample alerts to /alerts/ingest (Phase 2)
├── tests/
│   ├── __pycache__/
│   ├── test_boto3_tools.py                # 8 tests: dry-run + execution for IAM/EC2/S3 (all passing)
│   └── test_incident_case.py              # Combined incident case endpoint test
├── alembic/
│   ├── versions/
│   │   ├── 0001_create_incidents_table.py # Initial schema: incidents, triage, evidence
│   │   └── 0002_add_actions_table.py      # Actions table with approval workflow
│   ├── env.py
│   ├── script.py.mako
│   └── alembic.ini
├── docker/
│   └── Dockerfile                         # Python 3.11-slim, pip install, uvicorn
├── .env.example                           # FASTAPI_ENV, DATABASE_URL, OPENAI_API_KEY
├── .env                                   # Local copy (created during setup)
├── .gitignore
├── docker-compose.yml                     # FastAPI (8000) + Postgres (5432)
├── ARCHITECTURE.md                        # 15-section technical reference (Phase 1)
├── PHASE1_COMPLETE.md                     # Phase 1 summary with usage examples
├── PHASE1_TESTING.md                      # 13-step testing guide (set up, send alerts, approve, execute)
├── PHASE2_COMPLETE.md                     # Phase 2 summary: LLM prompts, guardrails, seed data, CI/CD
├── PROJECT_OVERVIEW.md                    # This file
├── README.md                              # Project overview
└── requirements.txt                       # Pinned Python dependencies (14 packages)
```

---

## Core Entities & Data Model

### **Incident**
```python
id: UUID (primary key)
created_at: DateTime
source: String ("guardduty", "cloudtrail", etc.)
severity: String ("LOW", "MEDIUM", "HIGH", "CRITICAL")
status: String ("new", "triaged", "investigating", "resolved")
resource_ref: String (ARN of affected resource)
actor: String (principal/user who triggered alert)
raw_alert_json: JSON (full alert payload)
```

### **Triage**
```python
id: UUID (primary key)
incident_id: UUID (FK → Incident)
mitre_tags: List[String] (["T1078", "T1001", ...])
llm_summary: String (1-2 sentence plain English summary)
recommendations: JSON ({"primary": {...}, "secondary": {...}})
confidence: Float (0.0-1.0, 0.9+ definitive, 0.5-0.7 suspicious)
model: String ("gpt-4o-mini")
tokens: JSON ({"prompt_tokens": X, "completion_tokens": Y})
created_at: DateTime
```

### **Evidence**
```python
id: UUID (primary key)
incident_id: UUID (FK → Incident)
s3_uri: String (file:///tmp/evidence/{incident_id}.json or s3://bucket/...)
hash: String (SHA256 of evidence JSON for integrity)
created_at: DateTime
```

### **Action**
```python
id: UUID (primary key)
incident_id: UUID (FK → Incident)
tool: String ("iam", "ec2", "s3")
action: String ("disable_access_key", "quarantine_instance", etc.)
params: JSON ({"user_name": "alice", "access_key_id": "AKIA..."})
status: String ("pending", "approved", "denied", "executing", "success", "failed")
result: JSON ({"status": "success", "data": {...}, "error": null})
approved_by: String (operator email)
approved_at: DateTime
executed_at: DateTime
created_at: DateTime
```

---

## API Endpoints

### **Alerts**
- `POST /alerts/ingest` — Receive alert, normalize, create incident, enqueue triage worker
  - Input: AlertIn Pydantic schema
  - Output: IncidentOut (id, created_at, status, etc.)

### **Incidents**
- `GET /incidents/` — List all incidents (paginated)
- `GET /incidents/{id}` — Fetch single incident
- `GET /incidents/{id}/triage` — List all triage records for incident
- `GET /incidents/{id}/evidence` — List all evidence records for incident
- `GET /incidents/{id}/case` — **Combined view**: incident + latest triage + latest evidence (dashboard use)

### **Actions**
- `POST /actions/{incident_id}` — Create action from recommendation
  - Input: `{tool, action, params}`
  - Output: ActionOut (status="pending")
- `POST /actions/{action_id}/dry_run` — Preview changes WITHOUT executing
  - Output: ActionOut with dry_run preview
- `POST /actions/{action_id}/approve` — Human approval (gating point)
  - Input: `{approved_by}`
  - Triggers background execution worker
  - Output: ActionOut (status="approved", approved_by set, approved_at set)
- `POST /actions/{action_id}/deny` — Reject action with reason
  - Input: `{reason}`
  - Output: ActionOut (status="denied")
- `GET /actions/` — List all actions with optional filters (incident_id, status)
- `GET /actions/{action_id}` — Fetch single action with result/error details

### **Health**
- `GET /health` — Liveness check

---

## Key Features Implemented

### **Phase 1: Action Execution** ✅
- [x] Boto3 safe wrappers (IAMActions, EC2Actions, S3Actions)
  - Dry-run mode for all tools (preview changes without executing)
  - Logging & error handling
  - Support for 9 actions
- [x] Approval gating APIs (6 endpoints)
- [x] Comprehensive tests (8 pytest tests, all passing ✅)

### **Phase 2: Demo & Polish** ✅
- [x] LLM prompts + few-shot examples (3 detailed examples)
- [x] Guardrails YAML policy (9 actions, confidence thresholds, escalation, rate limits)
- [x] Seed data (3 realistic GuardDuty alerts)
- [x] Replay script
- [x] Enhanced LLM integration
- [x] GitHub Actions CI/CD

### **Phase 2.5: LangChain Agent** 🚀 (Ready to Start)
- [ ] LangChain agent orchestration
- [ ] Guardrails enforcement
- [ ] FastAPI integration tests

### **Phase 3: Cloud Deployment** (Not Started)
- [ ] Terraform IaC
- [ ] Streamlit dashboard
- [ ] Security hardening
- [ ] Documentation & runbooks

---

## Quick Start

```bash
# 1. Start Docker stack
docker compose up --build -d

# 2. Run migrations
alembic upgrade head

# 3. Send sample alerts
python scripts/replay_alerts.py --delay 2

# 4. View incidents
curl http://localhost:8000/incidents/

# 5. Run tests
python -m pytest tests/ -v
```

---

**Ready for Phase 2.5?** 🚀
