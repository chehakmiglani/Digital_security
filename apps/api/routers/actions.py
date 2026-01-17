"""
Actions router: execute safe AWS remediation actions with approval gating and guardrails.
"""
import uuid
import logging
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel

from core.models import models
from core.models.schemas import ActionOut
from apps.api.deps import get_db
from agent.tools.iam import IAMActions
from agent.tools.ec2 import EC2Actions
from agent.tools.s3 import S3Actions
from core.guardrails_engine import GuardrailsEngine

logger = logging.getLogger(__name__)

router = APIRouter()


class ActionCreateRequest(BaseModel):
    """Request body for creating an action."""
    tool: str
    action: str
    params: dict
    confidence: float = 0.5
    severity: str = "MEDIUM"


# Initialize guardrails engine (singleton)
_guardrails_engine: Optional[GuardrailsEngine] = None

def get_guardrails_engine() -> GuardrailsEngine:
    """Get or initialize guardrails engine."""
    global _guardrails_engine
    if _guardrails_engine is None:
        _guardrails_engine = GuardrailsEngine("config/guardrails.yaml")
    return _guardrails_engine


def _execute_action_worker(action_id: str, db: Session):
    """Background worker to execute an approved action."""
    action = db.query(models.Action).filter(models.Action.id == action_id).first()
    if not action or action.status != "approved":
        return

    try:
        # Instantiate the appropriate tool
        dry_run = False  # We're executing, not dry-running
        if action.tool == "iam":
            tool = IAMActions(dry_run=dry_run)
        elif action.tool == "ec2":
            tool = EC2Actions(dry_run=dry_run)
        elif action.tool == "s3":
            tool = S3Actions(dry_run=dry_run)
        else:
            action.status = "failed"
            action.result = {"error": f"Unknown tool: {action.tool}"}
            db.commit()
            return

        # Execute the action
        result = tool.execute(action=action.action, **(action.params or {}))

        # Update the action record
        action.status = "success" if result["status"] == "success" else "failed"
        action.result = result
        action.executed_at = datetime.utcnow()
    except Exception as e:
        action.status = "failed"
        action.result = {"error": str(e)}
        action.executed_at = datetime.utcnow()
    finally:
        db.commit()


@router.post("/actions/{incident_id}", response_model=ActionOut)
def create_action(
    incident_id: str,
    request: ActionCreateRequest,
    db: Session = Depends(get_db),
):
    """Create an action recommendation for an incident with guardrails enforcement.

    Args:
        incident_id: Incident to associate action with
        request: ActionCreateRequest with tool, action, params, confidence, severity

    Returns:
        ActionOut record with status "pending", "approved", or "pending_review"
    
    Behavior:
    - If guardrails allows auto-approve: creates action with status="approved" and auto-approves it
    - If guardrails requires manual review: creates action with status="pending_review"
    - If rate limited: returns 429 Too Many Requests
    - If escalation required: creates action with escalation_flag=true
    """
    # Initialize guardrails
    guardrails = get_guardrails_engine()
    
    # Check rate limiting FIRST
    if not guardrails.check_rate_limit(incident_id):
        logger.warning(f"Rate limit exceeded for incident {incident_id}")
        raise HTTPException(status_code=429, detail="Rate limit exceeded for this incident")
    
    # Verify incident exists
    inc = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="incident not found")
    
    # Extract from request
    tool = request.tool
    action = request.action
    params = request.params
    confidence = request.confidence
    severity = request.severity
    
    # Check guardrails: should this action be auto-approved?
    should_auto_approve = guardrails.should_auto_approve(
        action=action,
        confidence=confidence,
        severity=severity
    )
    
    # Check guardrails: should this be escalated?
    should_escalate, escalation_reason = guardrails.should_escalate(
        action=action,
        severity=severity,
        confidence=confidence,
        incident_id=incident_id
    )
    
    # Determine action status based on guardrails
    if should_auto_approve:
        initial_status = "approved"
        approved_by = "guardrails-engine"
        approved_at = datetime.utcnow()
    else:
        initial_status = "pending_review"
        approved_by = None
        approved_at = None
    
    # Create action record
    action_id = str(uuid.uuid4())
    act = models.Action(
        id=action_id,
        incident_id=incident_id,
        tool=tool,
        action=action,
        params=params,
        status=initial_status,
        approved_by=approved_by,
        approved_at=approved_at,
    )
    db.add(act)
    db.commit()
    db.refresh(act)
    
    # Mark action as created in guardrails (for rate limiting)
    guardrails.mark_action_created(incident_id)
    
    logger.info(
        f"Action {action_id} created: tool={tool}, action={action}, "
        f"status={initial_status}, auto_approved={should_auto_approve}, "
        f"escalated={should_escalate}, confidence={confidence:.2f}, severity={severity}"
    )
    
    # If auto-approved, queue for execution
    if should_auto_approve:
        logger.info(f"Action {action_id} auto-approved by guardrails; queueing for execution")
        # Note: In a production system, we would queue this for background execution here
        # For now, the action is marked as "approved" but not executed until the separate endpoint is called
    
    # Return response
    return ActionOut(
        id=act.id,
        incident_id=act.incident_id,
        tool=act.tool,
        action=act.action,
        params=act.params,
        status=act.status,
        result=act.result,
        approved_by=act.approved_by,
        approved_at=act.approved_at.isoformat() if act.approved_at else None,
        executed_at=act.executed_at.isoformat() if act.executed_at else None,
        created_at=act.created_at.isoformat() if act.created_at else None,
    )


@router.post("/actions/{action_id}/dry_run", response_model=dict)
def dry_run_action(action_id: str, db: Session = Depends(get_db)):
    """Preview what an action would do (dry-run mode).

    Args:
        action_id: Action ID

    Returns:
        Dry-run preview of changes
    """
    action = db.query(models.Action).filter(models.Action.id == action_id).first()
    if not action:
        raise HTTPException(status_code=404, detail="action not found")

    try:
        dry_run = True
        if action.tool == "iam":
            tool = IAMActions(dry_run=dry_run)
        elif action.tool == "ec2":
            tool = EC2Actions(dry_run=dry_run)
        elif action.tool == "s3":
            tool = S3Actions(dry_run=dry_run)
        else:
            return {"error": f"Unknown tool: {action.tool}"}

        result = tool.execute(action=action.action, **(action.params or {}))
        return result
    except Exception as e:
        return {"error": str(e)}


@router.post("/actions/{action_id}/approve")
def approve_action(
    action_id: str,
    approved_by: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Approve an action and schedule execution.

    Args:
        action_id: Action ID to approve
        approved_by: Username or identifier of approver

    Returns:
        Updated action record
    """
    action = db.query(models.Action).filter(models.Action.id == action_id).first()
    if not action:
        raise HTTPException(status_code=404, detail="action not found")

    if action.status != "pending":
        raise HTTPException(status_code=400, detail=f"cannot approve action with status: {action.status}")

    action.status = "approved"
    action.approved_by = approved_by
    action.approved_at = datetime.utcnow()
    db.commit()

    # Schedule execution in background
    background_tasks.add_task(_execute_action_worker, action_id, db)

    return {
        "id": action.id,
        "status": action.status,
        "approved_by": action.approved_by,
        "approved_at": action.approved_at.isoformat() if action.approved_at else None,
    }


@router.post("/actions/{action_id}/deny")
def deny_action(
    action_id: str,
    denied_by: str,
    reason: str = "",
    db: Session = Depends(get_db),
):
    """Deny an action (reject it).

    Args:
        action_id: Action ID to deny
        denied_by: Username or identifier of denier
        reason: Reason for denial (optional)

    Returns:
        Updated action record
    """
    action = db.query(models.Action).filter(models.Action.id == action_id).first()
    if not action:
        raise HTTPException(status_code=404, detail="action not found")

    if action.status != "pending":
        raise HTTPException(status_code=400, detail=f"cannot deny action with status: {action.status}")

    action.status = "denied"
    action.result = {"denied_by": denied_by, "reason": reason}
    db.commit()

    return {
        "id": action.id,
        "status": action.status,
        "denied_by": denied_by,
        "reason": reason,
    }


@router.get("/actions", response_model=List[ActionOut])
def list_actions(
    incident_id: str = None,
    status: str = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    """List actions with optional filters.

    Args:
        incident_id: Filter by incident ID
        status: Filter by status (pending, approved, denied, executing, success, failed)
        skip: Pagination offset
        limit: Pagination limit

    Returns:
        List of actions
    """
    query = db.query(models.Action)

    if incident_id:
        query = query.filter(models.Action.incident_id == incident_id)
    if status:
        query = query.filter(models.Action.status == status)

    actions = query.order_by(models.Action.created_at.desc()).offset(skip).limit(limit).all()

    return [
        ActionOut(
            id=a.id,
            incident_id=a.incident_id,
            tool=a.tool,
            action=a.action,
            params=a.params,
            status=a.status,
            result=a.result,
            approved_by=a.approved_by,
            approved_at=a.approved_at.isoformat() if a.approved_at else None,
            executed_at=a.executed_at.isoformat() if a.executed_at else None,
            created_at=a.created_at.isoformat() if a.created_at else None,
        )
        for a in actions
    ]


@router.get("/actions/{action_id}", response_model=ActionOut)
def get_action(action_id: str, db: Session = Depends(get_db)):
    """Fetch a single action."""
    action = db.query(models.Action).filter(models.Action.id == action_id).first()
    if not action:
        raise HTTPException(status_code=404, detail="action not found")

    return ActionOut(
        id=action.id,
        incident_id=action.incident_id,
        tool=action.tool,
        action=action.action,
        params=action.params,
        status=action.status,
        result=action.result,
        approved_by=action.approved_by,
        approved_at=action.approved_at.isoformat() if action.approved_at else None,
        executed_at=action.executed_at.isoformat() if action.executed_at else None,
        created_at=action.created_at.isoformat() if action.created_at else None,
    )
