"""
S3 action tools: block public access, update bucket policies, etc.
"""
import boto3
from typing import Dict, Any, Optional
from agent.tools.base import AWSActionBase
import logging

logger = logging.getLogger(__name__)


class S3Actions(AWSActionBase):
    """AWS S3 action tools with dry-run support."""

    def _init_client(self):
        """Initialize S3 client."""
        self.client = boto3.client("s3", region_name=self.region)

    def block_public_access(self, bucket_name: str) -> Dict[str, Any]:
        """Enable all S3 Block Public Access settings on a bucket.

        Args:
            bucket_name: S3 bucket name

        Returns:
            Action result dict
        """
        def _do_block(**kwargs):
            self.client.put_public_access_block(
                Bucket=bucket_name,
                PublicAccessBlockConfiguration={
                    "BlockPublicAcls": True,
                    "IgnorePublicAcls": True,
                    "BlockPublicPolicy": True,
                    "RestrictPublicBuckets": True,
                },
            )
            return {"bucket_name": bucket_name, "status": "public_access_blocked"}

        return self._safe_execute(
            "block_public_access",
            _do_block,
            bucket_name=bucket_name,
        )

    def dry_run_diff(self, **kwargs) -> Dict[str, Any]:
        """Preview what would change."""
        bucket_name = kwargs.get("bucket_name")
        return {
            "action": "block_public_access",
            "target": bucket_name,
            "change": "Enable Block Public Access (all settings)",
            "effect": "All public access will be blocked; existing public ACLs/policies remain but will be ignored",
        }

    def revoke_public_bucket_policy(self, bucket_name: str) -> Dict[str, Any]:
        """Remove public access grants from bucket policy.

        Args:
            bucket_name: S3 bucket name

        Returns:
            Action result dict
        """
        def _do_revoke(**kwargs):
            # Get current policy
            try:
                policy = self.client.get_bucket_policy(Bucket=bucket_name)
                logger.info(f"Current bucket policy for {bucket_name}: {policy}")
            except self.client.exceptions.NoSuchBucketPolicy:
                logger.info(f"No bucket policy found for {bucket_name}")
                return {"bucket_name": bucket_name, "status": "no_policy"}

            # Delete the policy (aggressive but safe for quarantine)
            self.client.delete_bucket_policy(Bucket=bucket_name)
            return {"bucket_name": bucket_name, "status": "policy_removed"}

        return self._safe_execute(
            "revoke_public_bucket_policy",
            _do_revoke,
            bucket_name=bucket_name,
        )

    def enable_versioning(self, bucket_name: str) -> Dict[str, Any]:
        """Enable versioning on a bucket (for immutability + forensics).

        Args:
            bucket_name: S3 bucket name

        Returns:
            Action result dict
        """
        def _do_enable(**kwargs):
            self.client.put_bucket_versioning(
                Bucket=bucket_name,
                VersioningConfiguration={"Status": "Enabled"},
            )
            return {"bucket_name": bucket_name, "versioning": "enabled"}

        return self._safe_execute(
            "enable_versioning",
            _do_enable,
            bucket_name=bucket_name,
        )

    def execute(self, action: str, **kwargs) -> Dict[str, Any]:
        """Dispatch to the appropriate action method."""
        if action == "block_public_access":
            return self.block_public_access(**kwargs)
        elif action == "revoke_public_bucket_policy":
            return self.revoke_public_bucket_policy(**kwargs)
        elif action == "enable_versioning":
            return self.enable_versioning(**kwargs)
        else:
            return {
                "status": "failed",
                "message": f"Unknown S3 action: {action}",
                "error": f"Action '{action}' not supported",
            }
