from fastapi import APIRouter, Depends, BackgroundTasks
from core.models.schemas import AlertIn, IncidentOut
from apps.api.deps import get_db
from sqlalchemy.orm import Session
from core.models import models
import uuid
import datetime
from apps.worker import worker

router = APIRouter()

@router.post("/ingest", response_model=IncidentOut)
async def ingest(alert: AlertIn, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Normalize incoming alert and create an incident stub.

    This is a lightweight stub: it returns an incident object but does not
    persist to a database yet. Next step will add DB models and persistence.
    """
    incident_id = str(uuid.uuid4())
    inc = models.Incident(
        id=incident_id,
        source=alert.source,
        severity=alert.severity,
        status="new",
        resource_ref=alert.resource,
        actor=alert.principal,
        raw_alert_json=alert.raw,
    )
    db.add(inc)
    db.commit()
    db.refresh(inc)

    # enqueue background triage worker (non-blocking)
    background_tasks.add_task(worker.process_incident, inc.id)

    return IncidentOut(
        id=inc.id,
        created_at=inc.created_at.isoformat() if inc.created_at is not None else None,
        source=inc.source,
        severity=inc.severity,
        status=inc.status,
        resource_ref=inc.resource_ref,
        actor=inc.actor,
        raw_alert_json=inc.raw_alert_json,
    )
