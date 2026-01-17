"""
EC2 action tools: quarantine instances, snapshot, terminate, etc.
"""
import boto3
from typing import Dict, Any, List, Optional
from agent.tools.base import AWSActionBase
import logging

logger = logging.getLogger(__name__)


class EC2Actions(AWSActionBase):
    """AWS EC2 action tools with dry-run support."""

    def _init_client(self):
        """Initialize EC2 client."""
        self.client = boto3.client("ec2", region_name=self.region)

    def quarantine_instance(self, instance_id: str, security_group_id: Optional[str] = None) -> Dict[str, Any]:
        """Quarantine an EC2 instance by applying a restrictive security group.

        Args:
            instance_id: EC2 instance ID
            security_group_id: Restrictive SG ID (or create one if not provided)

        Returns:
            Action result dict
        """
        def _do_quarantine(**kwargs):
            # If no SG provided, use a default restrictive one (would be pre-created in prod)
            sg_id = security_group_id or "sg-quarantine-default"
            self.client.modify_instance_attribute(
                InstanceId=instance_id,
                Groups=[sg_id],
            )
            return {"instance_id": instance_id, "security_group_id": sg_id, "status": "quarantined"}

        return self._safe_execute(
            "quarantine_instance",
            _do_quarantine,
            instance_id=instance_id,
            security_group_id=security_group_id,
        )

    def dry_run_diff(self, **kwargs) -> Dict[str, Any]:
        """Preview what would change."""
        instance_id = kwargs.get("instance_id")
        sg_id = kwargs.get("security_group_id", "sg-quarantine-default")
        return {
            "action": "quarantine_instance",
            "target": instance_id,
            "change": f"Apply restricted security group: {sg_id}",
            "effect": "Instance will lose network access; no inbound/outbound traffic",
        }

    def snapshot_instance(self, instance_id: str, description: str = "Forensic snapshot") -> Dict[str, Any]:
        """Create an EBS snapshot of an instance (for forensics).

        Args:
            instance_id: EC2 instance ID
            description: Snapshot description

        Returns:
            Action result dict
        """
        def _do_snapshot():
            # Get all volumes attached to the instance
            instance = self.client.describe_instances(InstanceIds=[instance_id])
            volumes = instance["Reservations"][0]["Instances"][0]["BlockDeviceMappings"]
            snapshot_ids = []
            for vol in volumes:
                vol_id = vol.get("Ebs", {}).get("VolumeId")
                if vol_id:
                    resp = self.client.create_snapshot(
                        VolumeId=vol_id,
                        Description=description,
                    )
                    snapshot_ids.append(resp["SnapshotId"])
            return {"instance_id": instance_id, "snapshot_ids": snapshot_ids}

        return self._safe_execute(
            "snapshot_instance",
            _do_snapshot,
            instance_id=instance_id,
            description=description,
        )

    def stop_instance(self, instance_id: str) -> Dict[str, Any]:
        """Stop an EC2 instance.

        Args:
            instance_id: EC2 instance ID

        Returns:
            Action result dict
        """
        def _do_stop():
            self.client.stop_instances(InstanceIds=[instance_id])
            return {"instance_id": instance_id, "status": "stopped"}

        return self._safe_execute(
            "stop_instance",
            _do_stop,
            instance_id=instance_id,
        )

    def execute(self, action: str, **kwargs) -> Dict[str, Any]:
        """Dispatch to the appropriate action method."""
        if action == "quarantine_instance":
            return self.quarantine_instance(**kwargs)
        elif action == "snapshot_instance":
            return self.snapshot_instance(**kwargs)
        elif action == "stop_instance":
            return self.stop_instance(**kwargs)
        else:
            return {
                "status": "failed",
                "message": f"Unknown EC2 action: {action}",
                "error": f"Action '{action}' not supported",
            }
