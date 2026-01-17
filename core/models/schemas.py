from pydantic import BaseModel
from typing import Any, Dict, Optional


class AlertIn(BaseModel):
    id: str
    ts: str
    source: str
    severity: str
    resource: Optional[str]
    principal: Optional[str]
    region: Optional[str]
    raw: Dict[str, Any]


class IncidentOut(BaseModel):
    id: str
    created_at: str
    source: str
    severity: str
    status: str
    resource_ref: Optional[str]
    actor: Optional[str]
    raw_alert_json: Dict[str, Any]


class TriageOut(BaseModel):
    id: str
    incident_id: str
    mitre_tags: Optional[Dict[str, Any]]
    llm_summary: Optional[str]
    recommendations: Optional[Dict[str, Any]]
    confidence: Optional[str]
    model: Optional[str]
    tokens: Optional[Dict[str, Any]]
    created_at: Optional[str]


class EvidenceOut(BaseModel):
    id: str
    incident_id: str
    s3_uri: Optional[str]
    hash: Optional[str]
    created_at: Optional[str]


class ActionOut(BaseModel):
    id: str
    incident_id: str
    tool: str
    action: str
    params: Optional[Dict[str, Any]]
    status: str
    result: Optional[Dict[str, Any]]
    approved_by: Optional[str]
    approved_at: Optional[str]
    executed_at: Optional[str]
    created_at: Optional[str]
