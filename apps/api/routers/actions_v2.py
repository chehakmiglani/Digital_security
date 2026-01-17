"""
Updated actions router with guardrails enforcement.
Integrates config/guardrails.yaml to auto-approve or escalate actions.
"""

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List, Optional
import uuid
import logging
from datetime import datetime

from core.db.session import get_db
from core.models import models, schemas
from core.guardrails_enforcer import GuardrailsEnforcer, ApprovalDecision
from agent.tools.iam import IAMActions
from agent.tools.ec2 import EC2Actions
from agent.tools.s3 import S3Actions

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/actions", tags=["actions"])
guardrails = GuardrailsEnforcer()


@router.post("/{incident_id}", response_model=schemas.ActionOut)
async def create_action(
    incident_id: str,
    action_request: dict,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Create an action with guardrails evaluation."""
    try:
        # Get incident context
        incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
        if not incident:
            raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")
        
        # Get latest triage for confidence
        triage = (
            db.query(models.Triage)
            .filter(models.Triage.incident_id == incident_id)
            .order_by(models.Triage.created_at.desc())
            .first()
        )
        confidence = float(triage.confidence) if triage else 0.0
        
        # Evaluate action with guardrails
        action_name = action_request.get("action")
        tool_name = action_request.get("tool")
        
        approval_decision = guardrails.evaluate_approval(
            action=action_name,
            tool=tool_name,
            confidence=confidence,
            severity=incident.severity,
            incident_context={"incident_id": incident_id},
        )
        
        # Create action record
        action = models.Action(
            id=str(uuid.uuid4()),
            incident_id=incident_id,
            tool=tool_name,
            action=action_name,
            params=action_request.get("params", {}),
            status="approved" if approval_decision.approved else "pending",
            approved_by="guardrails-auto" if approval_decision.approved else None,
            approved_at=datetime.utcnow() if approval_decision.approved else None,
        )
        
        db.add(action)
        db.commit()
        db.refresh(action)
        
        # Track for rate limiting
        guardrails.track_action(incident_id, action_name, tool_name)
        
        # If auto-approved, execute immediately
        if approval_decision.approved:
            background_tasks.add_task(_execute_action_worker, action.id, db)
            logger.info(f"Action {action.id} auto-approved by guardrails")
        else:
            # Escalate if needed
            if approval_decision.escalate_to:
                logger.warning(
                    f"Action {action.id} escalated to {approval_decision.escalate_to}: "
                    f"{approval_decision.reason}"
                )
        
        return action
    
    except Exception as e:
        logger.exception(f"Failed to create action: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{action_id}/dry_run", response_model=dict)
async def dry_run_action(action_id: str, db: Session = Depends(get_db)):
    """Preview action without executing."""
    action = db.query(models.Action).filter(models.Action.id == action_id).first()
    if not action:
        raise HTTPException(status_code=404, detail=f"Action {action_id} not found")
    
    try:
        # Instantiate tool with dry_run=True
        if action.tool == "iam":
            tool = IAMActions(dry_run=True)
        elif action.tool == "ec2":
            tool = EC2Actions(dry_run=True)
        elif action.tool == "s3":
            tool = S3Actions(dry_run=True)
        else:
            raise ValueError(f"Unknown tool: {action.tool}")
        
        result = tool.execute(action.action, **action.params)
        return result
    
    except Exception as e:
        logger.exception(f"Dry-run failed for action {action_id}: {e}")
        return {
            "status": "failed",
            "message": "Dry-run failed",
            "error": str(e),
        }


@router.post("/{action_id}/approve", response_model=schemas.ActionOut)
async def approve_action(
    action_id: str,
    approval_data: dict,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Approve action and execute."""
    action = db.query(models.Action).filter(models.Action.id == action_id).first()
    if not action:
        raise HTTPException(status_code=404, detail=f"Action {action_id} not found")
    
    # Update approval info
    action.status = "approved"
    action.approved_by = approval_data.get("approved_by", "unknown")
    action.approved_at = datetime.utcnow()
    
    db.commit()
    
    # Enqueue execution
    background_tasks.add_task(_execute_action_worker, action.id, db)
    
    return action


@router.post("/{action_id}/deny", response_model=schemas.ActionOut)
async def deny_action(
    action_id: str,
    denial_data: dict,
    db: Session = Depends(get_db),
):
    """Deny an action."""
    action = db.query(models.Action).filter(models.Action.id == action_id).first()
    if not action:
        raise HTTPException(status_code=404, detail=f"Action {action_id} not found")
    
    action.status = "denied"
    action.result = {
        "status": "denied",
        "reason": denial_data.get("reason", "No reason provided"),
        "denied_by": denial_data.get("denied_by", "unknown"),
        "denied_at": datetime.utcnow().isoformat() + "Z",
    }
    
    db.commit()
    return action


@router.get("", response_model=List[schemas.ActionOut])
async def list_actions(
    incident_id: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """List actions with optional filters."""
    query = db.query(models.Action)
    
    if incident_id:
        query = query.filter(models.Action.incident_id == incident_id)
    
    if status:
        query = query.filter(models.Action.status == status)
    
    return query.order_by(models.Action.created_at.desc()).all()


@router.get("/{action_id}", response_model=schemas.ActionOut)
async def get_action(action_id: str, db: Session = Depends(get_db)):
    """Get single action details."""
    action = db.query(models.Action).filter(models.Action.id == action_id).first()
    if not action:
        raise HTTPException(status_code=404, detail=f"Action {action_id} not found")
    return action


async def _execute_action_worker(action_id: str, db: Session):
    """Background task to execute approved action."""
    try:
        action = db.query(models.Action).filter(models.Action.id == action_id).first()
        if not action:
            logger.error(f"Action {action_id} not found during execution")
            return
        
        # Instantiate tool
        if action.tool == "iam":
            tool = IAMActions(dry_run=False)
        elif action.tool == "ec2":
            tool = EC2Actions(dry_run=False)
        elif action.tool == "s3":
            tool = S3Actions(dry_run=False)
        else:
            raise ValueError(f"Unknown tool: {action.tool}")
        
        # Execute
        result = tool.execute(action.action, **action.params)
        
        # Update action record
        action.status = result.get("status", "failed")
        action.result = result
        action.executed_at = datetime.utcnow()
        
        db.commit()
        logger.info(f"Action {action_id} executed: {result.get('status')}")
    
    except Exception as e:
        logger.exception(f"Action execution failed for {action_id}: {e}")
        action.status = "failed"
        action.result = {"status": "failed", "error": str(e)}
        db.commit()
