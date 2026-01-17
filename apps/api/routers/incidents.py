from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from core.models import models
from core.models.schemas import IncidentOut, TriageOut, EvidenceOut
from apps.api.deps import get_db

router = APIRouter()


@router.get("/", response_model=List[IncidentOut])
def list_incidents(skip: int = 0, limit: int = 50, db: Session = Depends(get_db)):
    incidents = db.query(models.Incident).order_by(models.Incident.created_at.desc()).offset(skip).limit(limit).all()
    return [
        IncidentOut(
            id=i.id,
            created_at=i.created_at.isoformat() if i.created_at is not None else None,
            source=i.source,
            severity=i.severity,
            status=i.status,
            resource_ref=i.resource_ref,
            actor=i.actor,
            raw_alert_json=i.raw_alert_json,
        )
        for i in incidents
    ]


@router.get("/{incident_id}", response_model=IncidentOut)
def get_incident(incident_id: str, db: Session = Depends(get_db)):
    inc = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="incident not found")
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


@router.get("/{incident_id}/triage", response_model=List[TriageOut])
def get_incident_triage(incident_id: str, db: Session = Depends(get_db)):
    items = db.query(models.Triage).filter(models.Triage.incident_id == incident_id).order_by(models.Triage.created_at.desc()).all()
    return [
        TriageOut(
            id=t.id,
            incident_id=t.incident_id,
            mitre_tags=t.mitre_tags,
            llm_summary=t.llm_summary,
            recommendations=t.recommendations,
            confidence=t.confidence,
            model=t.model,
            tokens=t.tokens,
            created_at=t.created_at.isoformat() if t.created_at is not None else None,
        )
        for t in items
    ]


@router.get("/{incident_id}/evidence", response_model=List[EvidenceOut])
def get_incident_evidence(incident_id: str, db: Session = Depends(get_db)):
    items = db.query(models.Evidence).filter(models.Evidence.incident_id == incident_id).order_by(models.Evidence.created_at.desc()).all()
    return [
        EvidenceOut(
            id=e.id,
            incident_id=e.incident_id,
            s3_uri=e.s3_uri,
            hash=e.hash,
            created_at=e.created_at.isoformat() if e.created_at is not None else None,
        )
        for e in items
    ]


@router.get("/{incident_id}/case")
def get_incident_case(incident_id: str, db: Session = Depends(get_db)):
    """Return a combined case view: incident + latest triage + latest evidence."""
    inc = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="incident not found")

    # latest triage
    triage = (
        db.query(models.Triage)
        .filter(models.Triage.incident_id == incident_id)
        .order_by(models.Triage.created_at.desc())
        .first()
    )

    # latest evidence
    evidence = (
        db.query(models.Evidence)
        .filter(models.Evidence.incident_id == incident_id)
        .order_by(models.Evidence.created_at.desc())
        .first()
    )

    result = {
        "incident": IncidentOut(
            id=inc.id,
            created_at=inc.created_at.isoformat() if inc.created_at is not None else None,
            source=inc.source,
            severity=inc.severity,
            status=inc.status,
            resource_ref=inc.resource_ref,
            actor=inc.actor,
            raw_alert_json=inc.raw_alert_json,
        ),
        "triage": None,
        "evidence": None,
    }

    if triage:
        result["triage"] = TriageOut(
            id=triage.id,
            incident_id=triage.incident_id,
            mitre_tags=triage.mitre_tags,
            llm_summary=triage.llm_summary,
            recommendations=triage.recommendations,
            confidence=triage.confidence,
            model=triage.model,
            tokens=triage.tokens,
            created_at=triage.created_at.isoformat() if triage.created_at is not None else None,
        )

    if evidence:
        result["evidence"] = EvidenceOut(
            id=evidence.id,
            incident_id=evidence.incident_id,
            s3_uri=evidence.s3_uri,
            hash=evidence.hash,
            created_at=evidence.created_at.isoformat() if evidence.created_at is not None else None,
        )

    return result
