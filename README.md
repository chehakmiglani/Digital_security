# Incident Agent — AI-Assisted Security Incident Responder

An LLM-powered incident response platform that ingests security alerts (AWS GuardDuty, CloudTrail), triages via OpenAI function-calling, packages evidence, and recommends/executes safe remediation actions with human-in-the-loop approvals.

**Status**: MVP complete (alert → triage → evidence packaging). Action execution & dashboard UI in progress.

## Quick Start (Windows PowerShell)

```powershell
# 1. Copy env template
copy .env.example .env

# 2. Start Docker Compose (FastAPI + Postgres)
docker compose up --build -d

# 3. Create DB schema
alembic upgrade head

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

# 5. Fetch combined case (incident + triage + evidence)
curl http://localhost:8000/incidents/<incident_id>/case

# 6. View OpenAPI docs
# Open http://localhost:8000/docs in your browser
```

## What's Implemented ✅

- **Alert Ingestion** — `POST /alerts/ingest` persists and triages alerts
- **Background Worker** — gathers context, packages evidence, calls LLM
- **LLM Triage** — OpenAI function-calling (falls back to stub if key absent)
- **Query APIs** — list/fetch incidents, triage results, evidence, combined case view
- **Local Dev Stack** — Docker Compose with Postgres, Alembic migrations, pytest tests
- **Evidence Packaging** — local JSON files with SHA256 hashing

## What's Planned ⏳

- **Action Execution** — safe boto3 wrappers (dry-run, idempotency, approval gating)
- **Approvals API** — two-man rule enforcement for risky actions
- **Streamlit Dashboard** — incident queue, case view, approval panel, metrics
- **LangChain Agent** — multi-step reasoning (triage → recommend → approve → execute)
- **Guardrails YAML** — policy definitions for allowed actions and approval rules
- **Terraform IaC** — AWS deployment (VPC, RDS, IAM, ECR, optional OpenSearch)

## Architecture & Full Details

See **[ARCHITECTURE.md](./ARCHITECTURE.md)** for:
- Complete tech stack & data flow
- File structure & module descriptions
- Design decisions & trade-offs
- Environment variable reference
- Next priority tasks
- Useful commands & troubleshooting

## Key Features

1. **Alert Normalization** — maps GuardDuty, CloudTrail, etc. to a common schema
2. **Context Gathering** — stubs for actor profiles, resource metadata, recent logs
3. **LLM-Driven Triage** — structured MITRE ATT&CK mapping + confidence scoring + recommendations
4. **Evidence Packing** — bundles alert + context + triage → immutable JSON for audit
5. **Human-in-Loop** — approvals required before executing risky actions
6. **Audit Trail** — all decisions logged with before/after state and operator info

## Running Tests

```powershell
pip install -r requirements.txt
pytest -q
```

## Environment Variables

| Variable | Example | Purpose |
|----------|---------|---------|
| `DATABASE_URL` | `postgresql://...` | Postgres connection (defaults to SQLite) |
| `OPENAI_API_KEY` | `sk-...` | OpenAI API key (optional; falls back to stub) |
| `LLM_MODEL` | `gpt-4o-mini` | OpenAI model (defaults to this) |

## Repo Structure

```
incident-agent/
├── apps/api/              # FastAPI routers (alerts, incidents, actions)
├── apps/worker/           # Background triage worker
├── core/                  # Models, schemas, DB session, LLM, evidence
├── agent/                 # (TODO) Boto3 tools, LangChain agent, guardrails
├── dashboard/             # (TODO) Streamlit SOC UI
├── infra/                 # (TODO) Terraform IaC
├── tests/                 # Pytest unit/integration tests
├── docker-compose.yml     # Local dev stack
├── alembic/               # Database migrations
└── ARCHITECTURE.md        # Full technical overview
```

## Contributing

1. Check [ARCHITECTURE.md](./ARCHITECTURE.md) for design context
2. Run tests locally before PR: `pytest -q`
3. Update relevant docs if adding features

## Questions?

Refer to **ARCHITECTURE.md** for:
- Data flow diagrams & examples
- API endpoint reference
- Debugging & troubleshooting
- Next priority tasks
- Contact for security/incident questions

