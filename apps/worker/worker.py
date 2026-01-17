import uuid
from core.db.session import SessionLocal
from core.models import models
from core.evidence import package_evidence
from core.llm import llm_triage


def _stub_get_actor_profile(principal: str):
    # return a simple stubbed actor profile
    return {"principal": principal, "last_active_days": 3, "mfa_enabled": True}


def _stub_get_resource_context(resource: str):
    return {"resource": resource, "tags": {"env": "dev"}, "public": False}


def _stub_get_recent_logs(resource: str, time_range: str = "7d"):
    return [{"ts": "2025-11-02T12:00:00Z", "msg": "example log line"}]


def process_incident(incident_id: str):
    """Background worker to gather context, package evidence and create a triage record.

    This is a lightweight stub implementation that would be replaced by real
    lookups (OpenSearch, CloudTrail, AWS APIs) and an LLM triage step.
    """
    db = SessionLocal()
    try:
        inc = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
        if not inc:
            return

        incident_dict = {
            "id": inc.id,
            "created_at": inc.created_at.isoformat() if inc.created_at else None,
            "source": inc.source,
            "severity": inc.severity,
            "resource_ref": inc.resource_ref,
            "actor": inc.actor,
            "raw": inc.raw_alert_json,
        }

        # perform stubbed lookups
        actor_profile = _stub_get_actor_profile(inc.actor)
        resource_context = _stub_get_resource_context(inc.resource_ref)
        recent_logs = _stub_get_recent_logs(inc.resource_ref)

        lookups = {
            "actor_profile": actor_profile,
            "resource_context": resource_context,
            "recent_logs": recent_logs,
        }

        # package evidence (local file for now)
        pack = package_evidence(incident_dict, lookups)

        # record evidence
        evidence_id = str(uuid.uuid4())
        ev = models.Evidence(id=evidence_id, incident_id=inc.id, s3_uri=pack.get("uri"), hash=pack.get("hash"))
        db.add(ev)

        # call LLM triage (or fallback to stub)
        triage_result = llm_triage(incident_dict, lookups)

        triage_id = str(uuid.uuid4())
        triage = models.Triage(
            id=triage_id,
            incident_id=inc.id,
            mitre_tags=triage_result.get("mitre_tags"),
            llm_summary=triage_result.get("llm_summary"),
            recommendations=triage_result.get("recommendations"),
            confidence=triage_result.get("confidence"),
            model=triage_result.get("model"),
            tokens=triage_result.get("tokens"),
        )
        db.add(triage)

        # update incident status to triaged
        inc.status = "triaged"

        db.commit()
    finally:
        db.close()
