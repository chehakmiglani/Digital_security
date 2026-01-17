from sqlalchemy import Column, String, DateTime, JSON
from sqlalchemy.sql import func
from core.db.session import Base
from datetime import datetime


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(String, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    source = Column(String, nullable=False)
    severity = Column(String, nullable=True)
    status = Column(String, nullable=False, default="new")
    resource_ref = Column(String, nullable=True)
    actor = Column(String, nullable=True)
    raw_alert_json = Column(JSON, nullable=True)


class Triage(Base):
    __tablename__ = "triage"

    id = Column(String, primary_key=True, index=True)
    incident_id = Column(String, nullable=False, index=True)
    mitre_tags = Column(JSON, nullable=True)
    llm_summary = Column(String, nullable=True)
    recommendations = Column(JSON, nullable=True)
    confidence = Column(String, nullable=True)
    model = Column(String, nullable=True)
    tokens = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Evidence(Base):
    __tablename__ = "evidence"

    id = Column(String, primary_key=True, index=True)
    incident_id = Column(String, nullable=False, index=True)
    s3_uri = Column(String, nullable=True)
    hash = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Action(Base):
    __tablename__ = "actions"

    id = Column(String, primary_key=True, index=True)
    incident_id = Column(String, nullable=False, index=True)
    tool = Column(String, nullable=False)  # e.g., "iam", "ec2", "s3"
    action = Column(String, nullable=False)  # e.g., "disable_access_key"
    params = Column(JSON, nullable=True)
    status = Column(String, nullable=False, default="pending")  # pending, approved, denied, executing, success, failed
    result = Column(JSON, nullable=True)
    approved_by = Column(String, nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    executed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
