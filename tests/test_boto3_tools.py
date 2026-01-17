"""
Tests for AWS action tools using moto to mock AWS services.
"""
import pytest
from moto import mock_aws
from agent.tools.iam import IAMActions
from agent.tools.ec2 import EC2Actions
from agent.tools.s3 import S3Actions


@mock_aws
def test_iam_disable_access_key_dry_run():
    """Test IAM disable_access_key in dry-run mode."""
    iam_actions = IAMActions(dry_run=True)
    result = iam_actions.disable_access_key(user_name="testuser", access_key_id="AKIA123456")
    
    assert result["status"] == "dry_run"
    assert "would execute" in result["message"]
    assert result["data"]["action"] == "disable_access_key"


@mock_aws
def test_iam_disable_access_key_real():
    """Test IAM disable_access_key in real mode (mocked)."""
    # Setup: create a user and access key
    iam_client = IAMActions(dry_run=False).client
    iam_client.create_user(UserName="testuser")
    key_resp = iam_client.create_access_key(UserName="testuser")
    access_key_id = key_resp["AccessKey"]["AccessKeyId"]
    
    # Execute
    iam_actions = IAMActions(dry_run=False)
    result = iam_actions.disable_access_key(user_name="testuser", access_key_id=access_key_id)
    
    assert result["status"] == "success"
    assert result["data"]["status"] == "Inactive"


@mock_aws
def test_ec2_quarantine_instance_dry_run():
    """Test EC2 quarantine_instance in dry-run mode."""
    ec2_actions = EC2Actions(dry_run=True)
    result = ec2_actions.quarantine_instance(
        instance_id="i-1234567890abcdef0",
        security_group_id="sg-quarantine",
    )
    
    assert result["status"] == "dry_run"
    assert "restricted security group" in result["data"]["change"]


@mock_aws
def test_ec2_quarantine_instance_real():
    """Test EC2 quarantine_instance in real mode (mocked)."""
    # Setup: create an instance and security group
    ec2_client = EC2Actions(dry_run=False).client
    
    # Create a security group
    sg_resp = ec2_client.create_security_group(
        GroupName="test-sg",
        Description="Test security group",
    )
    sg_id = sg_resp["GroupId"]
    
    # Create an instance
    resp = ec2_client.run_instances(ImageId="ami-12345", MinCount=1, MaxCount=1)
    instance_id = resp["Instances"][0]["InstanceId"]
    
    # Quarantine it
    ec2_actions = EC2Actions(dry_run=False)
    result = ec2_actions.quarantine_instance(instance_id=instance_id, security_group_id=sg_id)
    
    assert result["status"] == "success"
    assert result["data"]["status"] == "quarantined"


@mock_aws
def test_s3_block_public_access_dry_run():
    """Test S3 block_public_access in dry-run mode."""
    s3_actions = S3Actions(dry_run=True)
    result = s3_actions.block_public_access(bucket_name="test-bucket")
    
    assert result["status"] == "dry_run"
    assert "Block Public Access" in result["data"]["change"]


@mock_aws
def test_s3_block_public_access_real():
    """Test S3 block_public_access in real mode (mocked)."""
    # Setup: create a bucket
    s3_client = S3Actions(dry_run=False).client
    s3_client.create_bucket(Bucket="test-bucket")
    
    # Block public access
    s3_actions = S3Actions(dry_run=False)
    result = s3_actions.block_public_access(bucket_name="test-bucket")
    
    assert result["status"] == "success"
    assert result["data"]["status"] == "public_access_blocked"


@mock_aws
def test_s3_enable_versioning():
    """Test S3 enable_versioning."""
    # Setup
    s3_client = S3Actions(dry_run=False).client
    s3_client.create_bucket(Bucket="test-bucket")
    
    # Enable versioning
    s3_actions = S3Actions(dry_run=False)
    result = s3_actions.enable_versioning(bucket_name="test-bucket")
    
    assert result["status"] == "success"
    assert result["data"]["versioning"] == "enabled"


@mock_aws
def test_iam_action_dispatch():
    """Test IAM action dispatcher."""
    iam_actions = IAMActions(dry_run=True)
    
    # Test unknown action
    result = iam_actions.execute(action="unknown_action", user_name="test")
    assert result["status"] == "failed"
    assert "not supported" in result["error"]
