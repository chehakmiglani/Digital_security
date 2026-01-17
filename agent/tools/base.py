"""
Base class for AWS action tools with dry-run, idempotency, and logging.
"""
import json
import logging
from typing import Dict, Any, Optional
from enum import Enum
from datetime import datetime

logger = logging.getLogger(__name__)


class ActionStatus(str, Enum):
    """Action execution status."""
    PENDING = "pending"
    DRY_RUN = "dry_run"
    APPROVED = "approved"
    EXECUTING = "executing"
    SUCCESS = "success"
    FAILED = "failed"
    DENIED = "denied"


class AWSActionBase:
    """Base class for safe AWS actions with dry-run and logging."""

    def __init__(self, dry_run: bool = True, region: str = "us-east-1"):
        """
        Args:
            dry_run: If True, show what would happen without actually doing it.
            region: AWS region for the action.
        """
        self.dry_run = dry_run
        self.region = region
        self.client = None
        self._init_client()

    def _init_client(self):
        """Initialize AWS client (to be overridden by subclasses)."""
        raise NotImplementedError

    def execute(self, **kwargs) -> Dict[str, Any]:
        """Execute the action with logging and optional dry-run.

        Returns:
            {
                "status": "success" | "failed" | "dry_run",
                "message": str,
                "data": dict (result or diff),
                "before": dict (state before action, if captured),
                "after": dict (state after action, if captured),
                "error": str (if failed),
            }
        """
        raise NotImplementedError

    def dry_run_diff(self, **kwargs) -> Dict[str, Any]:
        """Return a diff of what would change (for dry-run preview)."""
        raise NotImplementedError

    def log_action(self, action_name: str, params: Dict[str, Any], result: Dict[str, Any]):
        """Log action execution for audit trail."""
        log_entry = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "action": action_name,
            "dry_run": self.dry_run,
            "region": self.region,
            "params": params,
            "result": result,
        }
        logger.info(f"ACTION: {json.dumps(log_entry)}")

    def _safe_execute(self, action_name: str, action_func, **kwargs) -> Dict[str, Any]:
        """Safely execute an AWS action with dry-run and error handling."""
        try:
            if self.dry_run:
                diff = self.dry_run_diff(**kwargs)
                result = {
                    "status": "dry_run",
                    "message": f"{action_name} would execute with the following changes",
                    "data": diff,
                }
                self.log_action(action_name, kwargs, result)
                return result

            # real execution
            logger.info(f"Executing {action_name} with params: {kwargs}")
            data = action_func(**kwargs)
            result = {
                "status": "success",
                "message": f"{action_name} completed successfully",
                "data": data,
            }
            self.log_action(action_name, kwargs, result)
            return result
        except Exception as e:
            logger.exception(f"{action_name} failed: {e}")
            result = {
                "status": "failed",
                "message": f"{action_name} failed",
                "error": str(e),
            }
            self.log_action(action_name, kwargs, result)
            return result
