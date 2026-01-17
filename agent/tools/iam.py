"""
IAM action tools: disable access keys, detach policies, etc.
"""
import boto3
from typing import Dict, Any, Optional
from agent.tools.base import AWSActionBase
import logging

logger = logging.getLogger(__name__)


class IAMActions(AWSActionBase):
    """AWS IAM action tools with dry-run support."""

    def _init_client(self):
        """Initialize IAM client."""
        self.client = boto3.client("iam", region_name=self.region)

    def disable_access_key(self, user_name: str, access_key_id: str) -> Dict[str, Any]:
        """Disable an IAM access key for a user.

        Args:
            user_name: IAM username
            access_key_id: Access key ID to disable

        Returns:
            Action result dict with status, message, and before/after state
        """
        def _do_disable(**kwargs):
            self.client.update_access_key(
                UserName=user_name,
                AccessKeyId=access_key_id,
                Status="Inactive",
            )
            return {"user_name": user_name, "access_key_id": access_key_id, "status": "Inactive"}

        return self._safe_execute(
            "disable_access_key",
            _do_disable,
            user_name=user_name,
            access_key_id=access_key_id,
        )

    def dry_run_diff(self, **kwargs) -> Dict[str, Any]:
        """Preview what would change."""
        user_name = kwargs.get("user_name")
        access_key_id = kwargs.get("access_key_id")
        return {
            "action": "disable_access_key",
            "target": f"{user_name}:{access_key_id}",
            "change": "Status: Active → Inactive",
        }

    def detach_policy(self, user_name: str, policy_arn: str) -> Dict[str, Any]:
        """Detach a policy from a user.

        Args:
            user_name: IAM username
            policy_arn: Policy ARN to detach

        Returns:
            Action result dict
        """
        def _do_detach(**kwargs):
            self.client.detach_user_policy(
                UserName=user_name,
                PolicyArn=policy_arn,
            )
            return {"user_name": user_name, "policy_arn": policy_arn}

        return self._safe_execute(
            "detach_policy",
            _do_detach,
            user_name=user_name,
            policy_arn=policy_arn,
        )

    def get_user_access_keys(self, user_name: str) -> Dict[str, Any]:
        """Fetch all access keys for a user (for evidence/context)."""
        try:
            response = self.client.list_access_keys(UserName=user_name)
            return {
                "status": "success",
                "user_name": user_name,
                "access_keys": response.get("AccessKeyMetadata", []),
            }
        except Exception as e:
            logger.exception(f"Failed to list access keys for {user_name}: {e}")
            return {"status": "failed", "error": str(e)}

    def execute(self, action: str, **kwargs) -> Dict[str, Any]:
        """Dispatch to the appropriate action method."""
        if action == "disable_access_key":
            return self.disable_access_key(**kwargs)
        elif action == "detach_policy":
            return self.detach_policy(**kwargs)
        elif action == "list_access_keys":
            return self.get_user_access_keys(**kwargs)
        else:
            return {
                "status": "failed",
                "message": f"Unknown IAM action: {action}",
                "error": f"Action '{action}' not supported",
            }
