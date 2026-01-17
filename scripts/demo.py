#!/usr/bin/env python
"""
Quick demo script showing the full incident response flow:
alert ingest → triage → action recommendation → approval → execution
"""
import json
import requests
import time

BASE_URL = "http://localhost:8000"

# Step 1: Ingest an alert
print("=" * 80)
print("STEP 1: Ingest GuardDuty Alert")
print("=" * 80)

alert = {
    "id": "gd-demo-001",
    "ts": "2025-12-05T12:00:00Z",
    "source": "guardduty",
    "severity": "HIGH",
    "resource": "i-0123456789abcdef0",
    "principal": "alice@example.com",
    "region": "us-east-1",
    "raw": {
        "finding": "AccessKey abuse detected",
        "count": 5,
        "resource_type": "EC2_INSTANCE"
    }
}

resp = requests.post(f"{BASE_URL}/alerts/ingest", json=alert)
incident = resp.json()
incident_id = incident["id"]
print(f"✓ Incident created: {incident_id}")
print(json.dumps(incident, indent=2))

# Step 2: Wait for background triage & then fetch case view
print("\n" + "=" * 80)
print("STEP 2: Fetch Triage Results (after background processing)")
print("=" * 80)
print("(waiting 2 seconds for background worker...)")
time.sleep(2)

resp = requests.get(f"{BASE_URL}/incidents/{incident_id}/case")
case = resp.json()
print(f"✓ Case retrieved with triage summary: {case['triage']['llm_summary']}")
print(f"  Confidence: {case['triage']['confidence']}")
print(f"  Recommendations: {case['triage']['recommendations']}")

# Step 3: Create an action (disable access key)
print("\n" + "=" * 80)
print("STEP 3: Create Action (Disable Access Key)")
print("=" * 80)

action_data = {
    "tool": "iam",
    "action": "disable_access_key",
    "params": {
        "user_name": "alice",
        "access_key_id": "AKIA123456789ABCDEF"
    }
}

resp = requests.post(f"{BASE_URL}/actions/{incident_id}", json=action_data)
action = resp.json()
action_id = action["id"]
print(f"✓ Action created: {action_id}")
print(f"  Status: {action['status']}")
print(json.dumps(action, indent=2))

# Step 4: Preview what the action would do (dry-run)
print("\n" + "=" * 80)
print("STEP 4: Dry-Run (Preview Action)")
print("=" * 80)

resp = requests.post(f"{BASE_URL}/actions/{action_id}/dry_run")
dry_run = resp.json()
print(f"✓ Dry-run preview:")
print(json.dumps(dry_run, indent=2))

# Step 5: Approve the action
print("\n" + "=" * 80)
print("STEP 5: Approve Action (Human-in-Loop)")
print("=" * 80)

resp = requests.post(f"{BASE_URL}/actions/{action_id}/approve", json={"approved_by": "security-team@company.com"})
approval = resp.json()
print(f"✓ Action approved by: {approval['approved_by']}")
print(f"  Status: {approval['status']}")
print(json.dumps(approval, indent=2))

# Step 6: Wait for execution & check status
print("\n" + "=" * 80)
print("STEP 6: Check Execution Status (in mock mode)")
print("=" * 80)
print("(waiting 1 second for background execution...)")
time.sleep(1)

resp = requests.get(f"{BASE_URL}/actions/{action_id}")
executed = resp.json()
print(f"✓ Action status: {executed['status']}")
print(f"  Executed at: {executed['executed_at']}")
print(f"  Result: {executed['result']}")

# Step 7: List all actions for the incident
print("\n" + "=" * 80)
print("STEP 7: List All Actions for Incident")
print("=" * 80)

resp = requests.get(f"{BASE_URL}/actions", params={"incident_id": incident_id})
actions = resp.json()
print(f"✓ Total actions: {len(actions)}")
for act in actions:
    print(f"  - {act['action']} ({act['status']})")

print("\n" + "=" * 80)
print("DEMO COMPLETE!")
print("=" * 80)
print(f"""
Summary:
  - Alert ingested: {incident_id}
  - Triage completed with LLM recommendations
  - Action created and approved: {action_id}
  - Action executed (mocked/dry-run in this demo)

Next steps:
  1. Streamlit dashboard for incident queue & approvals
  2. Real AWS execution (requires sandbox account)
  3. LangChain agent for multi-step automation
""")
