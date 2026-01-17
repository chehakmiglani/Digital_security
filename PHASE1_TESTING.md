# Phase 1 Testing Guide

**Objective**: Verify the complete incident response flow locally: alert ingest → triage → action creation → dry-run → approval → execution.

---

## Prerequisites

- Docker & Docker Compose installed
- Git repo cloned and ready (`cd incident-agent`)
- ~10 minutes

---

## Step 1: Start the Local Stack

```powershell
# From repo root
cd c:\Users\Dell\Digital Security Analyst\incident-agent

# Copy env template
copy .env.example .env

# Start Docker Compose (Postgres + FastAPI)
docker compose up --build -d

# Wait for services to start (check logs)
docker compose logs -f web

# Press Ctrl+C once you see "Uvicorn running on 0.0.0.0:8000"
```

Expected output:
```
web_1    | INFO:     Application startup complete
db_1     | database system is ready to accept connections
```

---

## Step 2: Create Database Schema

Run Alembic migrations to create tables:

```powershell
# Option A: Use Alembic (recommended for Postgres)
# (Make sure you have Python 3.11 + alembic installed locally, or run in Docker)

# If using Docker (inside container shell):
docker compose exec web alembic upgrade head

# If running Python locally (in a venv):
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
alembic upgrade head

# Verify tables exist
docker compose exec db psql -U postgres -d incident_agent -c "\dt"
```

Expected output:
```
            List of relations
 Schema |    Name     | Type  |  Owner
--------+-------------+-------+----------
 public | incidents   | table | postgres
 public | triage      | table | postgres
 public | evidence    | table | postgres
 public | actions     | table | postgres
```

---

## Step 3: Verify API Health

```powershell
# Check that FastAPI is running
curl http://localhost:8000/health

# Expected response:
# {"status":"ok"}

# View OpenAPI docs (interactive)
# Open http://localhost:8000/docs in your browser
# You should see all endpoints listed
```

---

## Step 4: Send a Test Alert (Manual)

```powershell
# Send an alert to ingest
$alert = @{
    id = "test-alert-001"
    ts = "2025-12-05T12:00:00Z"
    source = "guardduty"
    severity = "HIGH"
    resource = "i-0123456789abcdef0"
    principal = "alice@example.com"
    region = "us-east-1"
    raw = @{ finding = "UnauthorizedAPI"; count = 5 }
} | ConvertTo-Json

curl -X POST http://localhost:8000/alerts/ingest `
  -H "Content-Type: application/json" `
  -d $alert

# Expected response (example):
# {
#   "id": "00a1b2c3-...",
#   "created_at": "2025-12-05T...",
#   "source": "guardduty",
#   "severity": "HIGH",
#   "status": "new",
#   "resource_ref": "i-0123456789abcdef0",
#   "actor": "alice@example.com",
#   "raw_alert_json": {...}
# }

# Save the incident ID for later
$incidentId = "00a1b2c3-..."  # copy from response
```

---

## Step 5: Wait for Background Triage & Fetch Case

```powershell
# Wait for background worker to complete triage (2-3 seconds)
Start-Sleep -Seconds 2

# Fetch the combined case (incident + triage + evidence)
curl http://localhost:8000/incidents/$incidentId/case

# Expected response:
# {
#   "incident": {
#     "id": "...",
#     "source": "guardduty",
#     "severity": "HIGH",
#     "status": "triaged",
#     ...
#   },
#   "triage": {
#     "id": "...",
#     "incident_id": "...",
#     "llm_summary": "Stubbed triage: suspicious activity detected.",
#     "recommendations": {"actions": ["disable_key", "quarantine_instance"]},
#     "confidence": "0.6",
#     ...
#   },
#   "evidence": {
#     "id": "...",
#     "s3_uri": "file:///tmp/evidence/...",
#     "hash": "abc123...",
#     ...
#   }
# }
```

---

## Step 6: Create an Action (Disable IAM Key)

```powershell
# Create an action to disable the suspicious access key
$actionPayload = @{
    tool = "iam"
    action = "disable_access_key"
    params = @{
        user_name = "alice"
        access_key_id = "AKIA123456789ABCDEF"
    }
} | ConvertTo-Json

curl -X POST http://localhost:8000/actions/$incidentId `
  -H "Content-Type: application/json" `
  -d $actionPayload

# Expected response:
# {
#   "id": "action-uuid",
#   "incident_id": "incident-uuid",
#   "tool": "iam",
#   "action": "disable_access_key",
#   "params": {"user_name": "alice", "access_key_id": "..."},
#   "status": "pending",
#   "result": null,
#   "approved_by": null,
#   "approved_at": null,
#   "executed_at": null,
#   "created_at": "2025-12-05T..."
# }

# Save the action ID
$actionId = "action-uuid"  # copy from response
```

---

## Step 7: Preview Action with Dry-Run

```powershell
# Dry-run shows what the action would do WITHOUT executing it
curl -X POST http://localhost:8000/actions/$actionId/dry_run

# Expected response (no AWS call made):
# {
#   "status": "dry_run",
#   "message": "disable_access_key would execute with the following changes",
#   "data": {
#     "action": "disable_access_key",
#     "target": "alice:AKIA123456789ABCDEF",
#     "change": "Status: Active → Inactive"
#   }
# }
```

---

## Step 8: Approve the Action (Human-in-Loop)

```powershell
# Approve the action (simulating human review)
$approvalPayload = @{
    approved_by = "soc-team@company.com"
} | ConvertTo-Json

curl -X POST http://localhost:8000/actions/$actionId/approve `
  -H "Content-Type: application/json" `
  -d $approvalPayload

# Expected response:
# {
#   "id": "action-uuid",
#   "status": "approved",
#   "approved_by": "soc-team@company.com",
#   "approved_at": "2025-12-05T12:00:30Z"
# }
```

---

## Step 9: Check Execution Status

```powershell
# Wait for background execution (1-2 seconds)
Start-Sleep -Seconds 1

# Fetch the action to see execution result
curl http://localhost:8000/actions/$actionId

# Expected response:
# {
#   "id": "action-uuid",
#   "incident_id": "incident-uuid",
#   "tool": "iam",
#   "action": "disable_access_key",
#   "status": "success",  # or "failed" in error case
#   "result": {
#     "status": "success",
#     "message": "disable_access_key completed successfully",
#     "data": {
#       "user_name": "alice",
#       "access_key_id": "AKIA...",
#       "status": "Inactive"
#     }
#   },
#   "executed_at": "2025-12-05T12:00:31Z",
#   ...
# }
```

---

## Step 10: List All Actions

```powershell
# List all actions for the incident
curl "http://localhost:8000/actions?incident_id=$incidentId"

# Expected response (array):
# [
#   {
#     "id": "...",
#     "incident_id": "...",
#     "tool": "iam",
#     "action": "disable_access_key",
#     "status": "success",
#     ...
#   }
# ]
```

---

## Step 11: View Complete Case Again

```powershell
# Fetch the incident case view again (should show updated action status)
curl http://localhost:8000/incidents/$incidentId/case

# The case now includes:
# - Incident (status still "triaged")
# - Triage (with recommendations)
# - Evidence (packaged data)
# - (Actions are fetched separately via /actions endpoints)
```

---

## Step 12: Run Unit Tests

```powershell
# Install dependencies (if not already done)
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt

# Run all tests
pytest -q

# Run specific test file
pytest tests/test_boto3_tools.py -v

# Run specific test
pytest tests/test_boto3_tools.py::test_iam_disable_access_key_dry_run -v

# Expected output:
# tests/test_boto3_tools.py::test_iam_disable_access_key_dry_run PASSED
# tests/test_boto3_tools.py::test_iam_disable_access_key_real PASSED
# tests/test_boto3_tools.py::test_ec2_quarantine_instance_dry_run PASSED
# ...
# ====== 8 passed ========
```

---

## Step 13: Run the Full Demo Script

```powershell
# This automates steps 4-10 above
# Make sure FastAPI is still running, then:

python scripts/demo.py

# Expected output:
# ================================================================================
# STEP 1: Ingest GuardDuty Alert
# ================================================================================
# ✓ Incident created: 00a1b2c3-...
# {
#   "id": "...",
#   ...
# }
#
# ================================================================================
# STEP 2: Fetch Triage Results (after background processing)
# ================================================================================
# (waiting 2 seconds for background worker...)
# ✓ Case retrieved with triage summary: ...
#
# ================================================================================
# STEP 3: Create Action (Disable Access Key)
# ================================================================================
# ✓ Action created: action-uuid
# ...
#
# ================================================================================
# STEP 4: Dry-Run (Preview Action)
# ================================================================================
# ✓ Dry-run preview:
# ...
#
# ================================================================================
# STEP 5: Approve Action (Human-in-Loop)
# ================================================================================
# ✓ Action approved by: security-team@company.com
# ...
#
# ================================================================================
# STEP 6: Check Execution Status (in mock mode)
# ================================================================================
# ✓ Action status: success
# ...
#
# ================================================================================
# STEP 7: List All Actions for Incident
# ================================================================================
# ✓ Total actions: 1
#   - disable_access_key (success)
#
# ================================================================================
# DEMO COMPLETE!
# ================================================================================
```

---

## Troubleshooting

### Docker containers won't start
```powershell
# Check logs
docker compose logs web
docker compose logs db

# Restart
docker compose down -v
docker compose up --build -d
```

### Alembic migration fails
```powershell
# Check current migration status
alembic current

# If stuck, reset (WARNING: deletes data)
docker compose down -v
docker compose up -d db
alembic upgrade head
```

### FastAPI not responding
```powershell
# Check if container is running
docker compose ps

# Check logs
docker compose logs web

# Restart web service
docker compose restart web
```

### Test failures
```powershell
# Make sure moto is installed
pip install moto==4.2.0

# Run with verbose output
pytest -vv

# Run one test at a time
pytest tests/test_boto3_tools.py::test_iam_disable_access_key_dry_run -vv
```

### Database connection errors
```powershell
# Verify Postgres is running
docker compose exec db psql -U postgres -d incident_agent -c "SELECT 1"

# Check DATABASE_URL in .env
cat .env | findstr DATABASE_URL

# Should be: postgresql://postgres:postgres@db:5432/incident_agent
```

---

## Success Checklist ✅

- [ ] Docker stack starts without errors
- [ ] Database tables created (alembic upgrade head)
- [ ] `/health` endpoint returns OK
- [ ] Alert ingest creates incident
- [ ] Background triage completes (incident status → triaged)
- [ ] Case view shows incident + triage + evidence
- [ ] Action created with status "pending"
- [ ] Dry-run preview shows changes
- [ ] Action approved (status → approved, approved_by set)
- [ ] Action executed (status → success, executed_at set)
- [ ] All tests pass (pytest -q)
- [ ] Demo script completes without errors

---

## Next: Phase 2 Testing

Once Phase 1 is verified, Phase 2 will add:
1. **Better LLM prompts** → higher-quality triage summaries
2. **Guardrails YAML** → policy enforcement (which actions are allowed)
3. **Seed data** → realistic GuardDuty alerts for testing
4. **CI automation** → GitHub Actions runs tests on every PR

Proceed to Phase 2 after confirming all Phase 1 tests pass.
