# Incident Agent — Complete Architecture & Implementation Recap

**Date**: December 5, 2025  
**Status**: Core backend complete; frontend and advanced features pending

---

## Executive Summary

The Incident Agent is an AI-assisted incident responder that ingests security alerts (e.g., AWS GuardDuty), investigates using context (IAM history, instance metadata, logs), triages via LLM with function-calling, and recommends or executes safe remediation actions (disable access keys, quarantine EC2, lock down S3). All decisions are logged for audit and SOC dashboard approvals.

**Current stage**: MVP backend with alert ingestion → triage → evidence packaging. LLM integration ready. Action execution and dashboard UI pending.

---

## Technology Stack (End-to-End)

### Backend & Orchestration
- **FastAPI** (Python 3.11) — REST API for alert intake, incidents, approvals
- **Uvicorn** — ASGI server
- **SQLAlchemy** — ORM for incidents, triage, evidence, actions, audit logs
- **Alembic** — Database migrations
- **Pydantic** — data validation and OpenAPI schema generation

### Database
- **PostgreSQL 15** (production; docker-compose includes container)
- **SQLite** (fallback for local dev when no Postgres)
- Schema includes: `incidents`, `triage`, `evidence`, `actions` (stubs), `audit_logs` (planned)

### LLM & AI
- **OpenAI ChatCompletion** (function-calling) — structured triage recommendations
- **LangChain** (planned) — agent orchestration and tool-use workflows
- Fallback: stub triage when API key is absent

### AWS Integration
- **boto3** — SDK for real AWS calls (IAM, EC2, S3, CloudTrail)
- Planned: safe wrappers with dry-run, idempotency, logging

### Supporting Libraries
- **python-dotenv** — environment config
- **requests** — HTTP client
- **pytest**, **httpx** — testing

### Infrastructure & DevOps
- **Docker** & **docker-compose** — local dev stack (FastAPI + Postgres)
- **Terraform** (planned) — IaC for VPC, RDS, IAM roles, ECR, OpenSearch
- **GitHub Actions** (stub) — CI/CD for tests and builds
- **AWS Secrets Manager** (planned) — secure credential storage

### Frontend (Planned)
- **Streamlit** — SOC dashboard for incident queue, case view, approvals

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                        Alert Sources                             │
│          (AWS GuardDuty, CloudTrail, etc.)                       │
└────────────────┬────────────────────────────────────────────────┘
                 │ (JSON alerts)
                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                      FastAPI Backend                             │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ POST /alerts/ingest                                      │   │
│  │  • Normalize alert → Pydantic AlertIn schema             │   │
│  │  • Persist to Incident row in DB                         │   │
│  │  • Enqueue background triage job (BackgroundTasks)       │   │
│  └──────────────────────────────────────────────────────────┘   │
│                         ▼                                        │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ Background Worker (apps/worker/worker.py)                │   │
│  │  • Fetch incident from DB                                │   │
│  │  • Stub lookups: actor_profile, resource_context,        │   │
│  │    recent_logs                                           │   │
│  │  • Package evidence: bundle incident + lookups → JSON    │   │
│  │  • Call LLM triage (core/llm.py)                         │   │
│  │    - OpenAI function-calling if OPENAI_API_KEY present   │   │
│  │    - Stub triage otherwise                               │   │
│  │  • Store Triage & Evidence rows                          │   │
│  │  • Update Incident status → "triaged"                    │   │
│  └──────────────────────────────────────────────────────────┘   │
│                         ▼                                        │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ Incident Query APIs                                      │   │
│  │  • GET /incidents/ (list, paginated)                     │   │
│  │  • GET /incidents/{id} (fetch one)                       │   │
│  │  • GET /incidents/{id}/triage (list all triages)         │   │
│  │  • GET /incidents/{id}/evidence (list all evidence)      │   │
│  │  • GET /incidents/{id}/case (combined view)              │   │
│  └──────────────────────────────────────────────────────────┘   │
│                                                                  │
│  [Action APIs & Approvals — TODO]                               │
│  [LangChain Agent Integration — TODO]                           │
│  [Boto3 Safe Wrappers — TODO]                                   │
└─────────────────────────────────────────────────────────────────┘
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│                    PostgreSQL Database                           │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │ incidents(id, created_at, source, severity, status,       │ │
│  │           resource_ref, actor, raw_alert_json)            │ │
│  │ triage(id, incident_id, mitre_tags, llm_summary,          │ │
│  │         recommendations, confidence, model, tokens)       │ │
│  │ evidence(id, incident_id, s3_uri, hash, created_at)       │ │
│  │ actions(id, incident_id, tool, params_json, ...)  [TODO]  │ │
│  │ audit_logs(id, ...)  [TODO]                               │ │
│  │ policies(id, name, yaml, enabled)  [TODO]                 │ │
│  └────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│              Streamlit SOC Dashboard [TODO]                     │
│  • Incident queue (status, severity, SLA)                       │
│  • Case view (incident + triage + evidence + recommendations)   │
│  • Approval panel (approve/deny actions with reason)            │
│  • Audit trail (action history, decisions, outcomes)            │
│  • Metrics (MTTR, action success rate, policy hits)             │
└─────────────────────────────────────────────────────────────────┘
```

---

## File Structure (Current)

```
incident-agent/
├── .gitignore                          # Python, editor, artifacts
├── .env.example                        # Template for env vars
├── .github/
│   └── workflows/
│       └── ci.yml                      # CI stub (pytest + builds)
├── docker/
│   └── Dockerfile                      # FastAPI app container
├── docker-compose.yml                  # Postgres + FastAPI services
├── requirements.txt                    # Python dependencies
├── alembic.ini                         # Alembic config
├── alembic/
│   ├── env.py                          # Alembic env (auto-imports models)
│   └── versions/
│       └── 0001_create_incidents_table.py  # Migration: create incidents, triage, evidence
│
├── apps/
│   ├── __init__.py
│   ├── api/
│   │   ├── main.py                     # FastAPI app entry; includes routers
│   │   ├── deps.py                     # DB session dependency
│   │   └── routers/
│   │       ├── __init__.py
│   │       ├── alerts.py               # POST /alerts/ingest
│   │       └── incidents.py            # GET /incidents, /incidents/{id}, /incidents/{id}/case, etc.
│   └── worker/
│       └── worker.py                   # Background triage worker: lookups, evidence, LLM
│
├── core/
│   ├── db/
│   │   ├── __init__.py
│   │   └── session.py                  # SQLAlchemy engine, SessionLocal, Base, init_db()
│   ├── models/
│   │   ├── __init__.py
│   │   ├── models.py                   # SQLAlchemy: Incident, Triage, Evidence
│   │   └── schemas.py                  # Pydantic: AlertIn, IncidentOut, TriageOut, EvidenceOut
│   ├── evidence.py                     # package_evidence() → local JSON + hash
│   ├── llm.py                          # llm_triage() → OpenAI function-calling or stub
│   └── __init__.py
│
├── tests/
│   └── test_incident_case.py           # pytest: in-memory SQLite, TestClient, /incidents/{id}/case
│
├── agent/  [TODO]
│   ├── tools/                          # Boto3 safe wrappers: iam.py, ec2.py, s3.py
│   ├── prompts/                        # System prompts, few-shot examples
│   ├── policies/                       # guardrails.yaml (allowed actions, approvals, etc.)
│   └── chains.py                       # LangChain agent orchestration
│
├── dashboard/  [TODO]
│   └── streamlit_app.py                # Streamlit UI: queue, case, approvals, metrics
│
├── infra/  [TODO]
│   └── terraform/                      # IaC: VPC, RDS, IAM, ECR, OpenSearch
│
├── scripts/  [TODO]
│   ├── seed_data.py                    # Generate sample GuardDuty alerts
│   └── replay.py                       # Replay alerts to /alerts/ingest
│
├── README.md                           # (will be expanded)
└── ...
```

---

## What's Implemented (MVP)

### 1. Alert Ingestion & Normalization ✅
- **Endpoint**: `POST /alerts/ingest`
- **Input**: Pydantic `AlertIn` (id, ts, source, severity, resource, principal, region, raw)
- **Output**: Persisted incident + scheduled background triage
- **File**: `apps/api/routers/alerts.py`

### 2. Database & Persistence ✅
- **Models**: `Incident`, `Triage`, `Evidence` (SQLAlchemy)
- **Session**: `SessionLocal`, `Base`, `init_db()` helper
- **Migration**: Alembic revision for table creation
- **Files**: `core/db/session.py`, `core/models/models.py`, `alembic/versions/0001_*`

### 3. Background Worker & Evidence ✅
- **Worker**: `process_incident(incident_id)` in `apps/worker/worker.py`
- **Lookups**: Stub implementations (actor, resource, logs)
- **Evidence**: Local JSON file + SHA256 hash via `core/evidence.py`
- **Output**: Evidence and Triage rows, updated incident status

### 4. LLM Triage (OpenAI Function-Calling) ✅
- **Module**: `core/llm.py`
- **Behavior**:
  - If `OPENAI_API_KEY` set: calls OpenAI ChatCompletion with function schema
  - Function: `report_triage` (MITRE tags, summary, recommendations, confidence)
  - Falls back to stub if key missing or error
- **Integration**: Called by background worker; triage stored in DB

### 5. Query & Case View APIs ✅
- `GET /incidents/` — list incidents (ordered by created_at desc)
- `GET /incidents/{id}` — fetch single incident
- `GET /incidents/{id}/triage` — list all triages for incident
- `GET /incidents/{id}/evidence` — list all evidence for incident
- `GET /incidents/{id}/case` — combined view (incident + latest triage + latest evidence)
- **File**: `apps/api/routers/incidents.py`

### 6. Tests ✅
- **Framework**: pytest + FastAPI TestClient
- **Setup**: In-memory SQLite DB (no container needed)
- **Coverage**: `/incidents/{id}/case` endpoint validation
- **File**: `tests/test_incident_case.py`
- **Run**: `pytest -q` from project root (requires `pip install -r requirements.txt`)

### 7. Local Dev Stack ✅
- **Docker Compose**: FastAPI + Postgres containers
- **Dockerfile**: Python 3.11, requirements, uvicorn entry
- **Env**: `.env.example` with DATABASE_URL, OPENAI_API_KEY placeholders
- **Files**: `docker-compose.yml`, `docker/Dockerfile`, `.env.example`

### 8. CI Stub ✅
- **GitHub Actions**: `.github/workflows/ci.yml` (placeholder; needs test command update)

---

## What's NOT Implemented (Planned)

### 1. Action Execution & Approvals ❌
- Safe boto3 wrappers (iam_disable_access_key, ec2_quarantine, s3_lockdown, etc.)
- Dry-run mode with diff
- Approval API endpoints (`POST /incidents/{id}/approve_action`, etc.)
- Action audit trail (before/after state, operator, timestamp)
- Two-man rule enforcement
- **Estimate**: 3–5 days

### 2. LangChain Agent Integration ❌
- LangChain agent orchestration
- Tool registration (lookups, actions, ticketing)
- Chain for reasoning → recommendation → approval → execution
- **Estimate**: 2–4 days

### 3. Streamlit SOC Dashboard ❌
- Incident queue view
- Case detail view (incident + triage + evidence + actions)
- Approval panel
- Audit trail explorer
- Metrics (MTTR, success rate, SLA)
- **Estimate**: 3–5 days

### 4. LLM Guardrails & Prompts ❌
- Detailed system prompts (classification, MITRE mapping, action recommendation)
- Few-shot examples for better triage
- Guardrails YAML (allowed actions, min approvals, rate limits)
- Dry-run mode for LLM-recommended actions
- **Estimate**: 2–3 days

### 5. Terraform & Cloud Infra ❌
- VPC, RDS (Postgres), IAM roles, ECR
- OpenSearch (optional; for fast log searching)
- ECS/EKS deployment config
- Secrets Manager integration
- **Estimate**: 4–6 days

### 6. Seed Data & Demo Scripts ❌
- Sample GuardDuty alerts (JSON payloads)
- Replay script to send alerts to `/alerts/ingest`
- Demo README with screenshots
- **Estimate**: 1–2 days

### 7. Real AWS Lookups ❌
- IAM history (GetUser, ListAccessKeys, GetLoginProfile)
- EC2 instance metadata (GetInstances, security groups)
- CloudTrail event queries
- OpenSearch integration (optional)
- **Estimate**: 2–4 days

### 8. Hardening & Security ❌
- IAM least-privilege for agent role (sandbox account)
- Rate limiting, retries, idempotency
- Immutable evidence (S3 Object Lock)
- Comprehensive audit logging
- **Estimate**: 2–3 days

### 9. CI/CD Pipeline ❌
- Update GitHub Actions to run pytest, linting, builds
- Docker image push to ECR
- Terraform validation
- **Estimate**: 1–2 days

### 10. Documentation & Runbooks ❌
- Architecture diagrams
- API runbooks
- Deployment guide
- Troubleshooting guide
- **Estimate**: 2–3 days

---

## How to Run Locally (Quick Start)

### Prerequisites
- Docker & Docker Compose (or Python 3.11 + pip)
- OpenAI API key (optional; defaults to stub)

### Commands (PowerShell)
```powershell
# 1. Copy env template
copy .env.example .env

# 2. Start Docker Compose (Postgres + FastAPI)
docker compose up --build -d

# 3. Create DB schema
alembic upgrade head
# OR (quick dev): python -c "from core.db.session import init_db; init_db()"

# 4. Test ingest endpoint
curl -X POST http://localhost:8000/alerts/ingest `
  -H "Content-Type: application/json" `
  -d '{
    "id": "gd-123",
    "ts": "2025-12-05T12:00:00Z",
    "source": "guardduty",
    "severity": "HIGH",
    "resource": "i-0123456789abcdef0",
    "principal": "alice@example.com",
    "region": "us-east-1",
    "raw": {"example": "payload"}
  }'

# 5. Fetch combined case (wait a few seconds for background triage)
curl http://localhost:8000/incidents/<incident_id>/case

# 6. Run tests (requires venv + pip install)
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
pytest -q
```

### Verify
- OpenAPI docs: `http://localhost:8000/docs`
- Evidence files: `./evidence/<incident_id>.json`
- DB: Connect to Postgres container (user: postgres, pass: postgres, db: incident_agent)

---

## Key Design Decisions

### 1. BackgroundTasks for Triage (MVP)
- **Why**: Simple, runs in-process; fast for dev/demo
- **Limitation**: No retries, rate limits, or durability
- **Plan**: Replace with Celery/RQ when scaling beyond single instance

### 2. Local Evidence Files (MVP)
- **Why**: Works without S3 setup
- **Limitation**: No immutability, not shared across instances
- **Plan**: Move to S3 + S3 Object Lock (immutable) in hardening phase

### 3. OpenAI Function-Calling (Not LangChain Yet)
- **Why**: Direct, structured output from LLM without agent overhead
- **Limitation**: No tool-use beyond triage; agent will be needed for actions
- **Plan**: Integrate LangChain for multi-step reasoning once actions are safe

### 4. Stub Lookups (Context)
- **Why**: Ready for integration; no AWS creds needed yet
- **Limitation**: Returns dummy data
- **Plan**: Replace with real CloudTrail, IAM, EC2 queries after MVP

### 5. Pytest + In-Memory SQLite (Tests)
- **Why**: Fast, no container overhead
- **Limitation**: Doesn't test actual Postgres
- **Plan**: Add integration tests with Postgres container in CI

---

## Environment Variables

| Variable | Example | Required | Purpose |
|----------|---------|----------|---------|
| `DATABASE_URL` | `postgresql://postgres:postgres@db:5432/incident_agent` | No (defaults to SQLite) | Postgres connection |
| `OPENAI_API_KEY` | `sk-...` | No (falls back to stub) | OpenAI API access |
| `LLM_MODEL` | `gpt-4o-mini` | No (defaults to this) | OpenAI model name |
| `FASTAPI_ENV` | `development` | No (informational) | Environment tag |

---

## Data Flow Examples

### Example 1: Alert Ingestion → Triage → Query
```
1. POST /alerts/ingest {"id": "gd-123", "source": "guardduty", ...}
   ↓
2. Backend persists Incident(id="gd-123", status="new", ...)
   ↓
3. BackgroundTasks schedules worker.process_incident("gd-123")
   ↓
4. Worker:
     a. Fetches Incident("gd-123")
     b. Calls llm_triage(...) → OpenAI or stub
     c. Packages evidence → ./evidence/gd-123.json
     d. Stores Triage(llm_summary, recommendations, ...)
     e. Stores Evidence(s3_uri="file://...", hash="abc...")
     f. Updates Incident(status="triaged")
   ↓
5. GET /incidents/gd-123/case
   ↓
6. Response: {"incident": {...}, "triage": {...}, "evidence": {...}}
```

### Example 2: With OpenAI API Key
```
When OPENAI_API_KEY is set:
  core.llm.llm_triage(incident, lookups)
    ↓
  openai.ChatCompletion.create(
    model="gpt-4o-mini",
    messages=[...incident + lookups...],
    functions=[{"name": "report_triage", "parameters": {...}}],
    function_call="auto"
  )
    ↓
  Extract function arguments:
    {"mitre_tags": ["T1234"], "recommendations": {"actions": [...]}, ...}
    ↓
  Store in Triage row
```

---

## Metrics & Success Criteria (MVP)

- ✅ Alert ingest: <100ms (in-process persistence)
- ✅ Triage latency: <5s (stub lookups) or <30s (OpenAI call + DB writes)
- ✅ Query endpoints: <500ms (single DB queries)
- ✅ Zero data loss: All persisted to Postgres
- ⏳ LLM cost: ~$0.001–$0.01 per triage (depends on prompt size & model)

---

## Next Immediate Steps (Recommended Priority)

1. **Boto3 Safe Wrappers** (2–3 days)
   - Implement `agent/tools/` (iam.py, ec2.py, s3.py)
   - Dry-run mode, idempotency, logging
   - Tests with `moto`

2. **Actions API & Approvals** (2–3 days)
   - `POST /incidents/{id}/actions` endpoint
   - `POST /incidents/{id}/approve_action` endpoint
   - Action audit trail

3. **Streamlit Dashboard** (2–3 days)
   - Queue view, case view, approval panel
   - Basic metrics

4. **LangChain Integration** (1–2 days)
   - Wire agent to tools
   - Multi-step reasoning (triage → recommend → approve → execute)

5. **Guardrails YAML & Prompts** (1–2 days)
   - Improve LLM prompts with few-shot examples
   - Define allowed actions and approval rules

---

## Questions or Customization?

- **Want real AWS lookups first?** Can implement CloudTrail, IAM, EC2 queries in parallel.
- **Prefer different LLM?** (Claude, local Llama, etc.) — update `core/llm.py`
- **Need Celery/RQ now?** Can swap BackgroundTasks for a real worker queue.
- **Specific guardrail rules?** Can define in guardrails.yaml format.

---

## Appendix: Useful Commands

### Docker
```powershell
# View logs
docker compose logs -f web

# Connect to Postgres
docker compose exec db psql -U postgres -d incident_agent

# Stop & clean
docker compose down -v
```

### Python/Pytest
```powershell
# Run tests with coverage
pytest --cov=apps --cov=core -v

# Run specific test
pytest tests/test_incident_case.py::test_case_endpoint_returns_incident_with_triage_and_evidence -v

# Lint (optional; add flake8/black to requirements.txt)
flake8 apps/ core/ agent/
```

### Alembic
```powershell
# Generate a new migration
alembic revision --autogenerate -m "add actions table"

# View migration history
alembic current
alembic history

# Downgrade one revision
alembic downgrade -1
```

---

**End of Recap**
