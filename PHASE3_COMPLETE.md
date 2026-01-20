# Phase 3 Complete: Cloud Deployment with Terraform & ECS

**Status**: ✅ **COMPLETE** - Production-ready cloud infrastructure  
**Date**: January 20, 2026  
**Infrastructure**: AWS (VPC, RDS Aurora, ECS Fargate, ALB, CloudWatch)  
**Deployment**: GitHub Actions CI/CD with automated testing and deployment

---

## 🎯 Phase 3 Objectives - All Achieved

| Component | Status | Files | Description |
|-----------|--------|-------|-------------|
| **Infrastructure as Code** | ✅ | `terraform/*.tf` | VPC, RDS, ECS, ALB, Auto-scaling, Monitoring |
| **Container Orchestration** | ✅ | `ecs/task-definition.json` | ECS task definitions with secrets management |
| **Deployment Automation** | ✅ | `ecs/deploy-ecs.sh` | Bash script for manual/automated deployments |
| **CI/CD Pipeline** | ✅ | `.github/workflows/` | GitHub Actions for testing, building, and deployment |
| **Monitoring & Logging** | ✅ | `terraform/ecs.tf` | CloudWatch alarms, logs, and metrics |

---

## 🏗️ Architecture Overview

### **Production Deployment Stack**

```
GitHub Push
     ↓
GitHub Actions (CI/CD Pipeline)
     ├─ Run Tests (pytest, coverage, security)
     ├─ Build Docker Image (docker build)
     ├─ Push to ECR (Amazon Elastic Container Registry)
     └─ Deploy to ECS Fargate
              ↓
Load Balancer (ALB)
     ↓
ECS Cluster (2+ tasks with auto-scaling)
     ├─ Incident Agent Service
     ├─ Health Checks
     └─ Auto-scaling (CPU: 70%, Memory: 80%)
              ↓
RDS Aurora PostgreSQL (Multi-AZ)
     ├─ Cluster endpoint (write)
     ├─ Reader endpoint (read)
     └─ Automated backups (7-day retention)
              ↓
CloudWatch Logs & Alarms
     ├─ ECS logs
     ├─ API logs
     └─ CPU/Memory/Database alerts
```

---

## 📋 Terraform Configuration

### **Main Infrastructure** (`terraform/main.tf`, 440 lines)

**VPC & Networking**:
- VPC CIDR: `10.0.0.0/16`
- 2 public subnets (ALB placement)
- 2 private subnets (ECS task placement)
- NAT gateways for outbound traffic
- Internet gateway for public access
- Route tables with proper segmentation

**RDS Aurora PostgreSQL**:
- Engine: `aurora-postgresql` v15.3
- High availability (Multi-AZ, 2 instances)
- Database: `incident_db`
- User: `incident_admin` (password in AWS Secrets Manager)
- Backup retention: 7 days
- Automated backups and snapshots

**Security Groups**:
- **ALB SG**: Ingress HTTP (80) and HTTPS (443)
- **ECS Tasks SG**: Ingress port 8000 from ALB, egress to all
- **RDS SG**: Ingress port 5432 from ECS tasks

**AWS Secrets Manager**:
- Stores database credentials
- Accessible by ECS task via IAM role
- Encrypted with AWS KMS

**S3 Bucket**:
- Stores Terraform state artifacts
- Versioning enabled
- Server-side encryption enabled

**IAM Roles**:
- **ECS Task Execution Role**: Pull images, write logs, access secrets
- **ECS Task Role**: EC2, IAM, S3 permissions for incident response

---

### **ECS & Load Balancing** (`terraform/ecs.tf`, 350 lines)

**Application Load Balancer**:
- Public endpoint for API access
- Health checks on `/health` (HTTP 200)
- Target group routing to ECS tasks

**ECS Cluster**:
- Name: `incident-agent-cluster`
- Capacity providers: FARGATE (base 1) + FARGATE_SPOT (burst)
- Container Insights enabled

**ECS Task Definition**:
- CPU: 512 units (0.5 vCPU)
- Memory: 1024 MB (1 GB)
- Image: ECR repository (auto-updated)
- Environment variables:
  - `DATABASE_URL` (PostgreSQL connection)
  - `AWS_REGION` (us-east-1)
  - `ENVIRONMENT` (prod)
  - `LOG_LEVEL` (INFO)
- Secrets:
  - `DATABASE_PASSWORD` (from Secrets Manager)
- Logging:
  - Driver: awslogs
  - Log group: `/ecs/incident-agent`
  - Stream prefix: `ecs`

**ECS Service**:
- Desired count: 2 tasks (configurable)
- Launch type: FARGATE (serverless)
- Network: Private subnets (no public IP)
- Load balancer target group attachment
- Automatic task replacement on failure

**Auto-Scaling**:
- Min: 2 tasks
- Max: 4 tasks
- CPU Target: 70% utilization
- Memory Target: 80% utilization

**CloudWatch Alarms**:
- ECS CPU > 80% (2 periods of 300 seconds)
- ECS Memory > 85% (2 periods of 300 seconds)
- RDS CPU > 80% (2 periods of 300 seconds)

---

### **Variables & Outputs**

**Key Variables** (`terraform/variables.tf`):
- `aws_region` (default: us-east-1)
- `environment` (default: prod)
- `vpc_cidr` (default: 10.0.0.0/16)
- `db_instance_class` (default: db.t4g.medium)
- `ecs_task_cpu` (default: 512)
- `ecs_task_memory` (default: 1024)
- `ecs_desired_count` (default: 2)

**Key Outputs** (`terraform/outputs.tf`):
- VPC ID
- ALB DNS name (API endpoint)
- RDS cluster endpoint
- ECS cluster and service names
- CloudWatch log group names
- API endpoint URL

---

## 🐳 Container Orchestration

### **ECS Task Definition** (`ecs/task-definition.json`)

```json
{
  "name": "incident-agent",
  "image": "ACCOUNT_ID.dkr.ecr.us-east-1.amazonaws.com/incident-agent:latest",
  "cpu": 512,
  "memory": 1024,
  "portMappings": [
    {"containerPort": 8000, "hostPort": 8000, "protocol": "tcp"}
  ],
  "environment": [
    {"name": "DATABASE_URL", "value": "postgresql://..."},
    {"name": "AWS_REGION", "value": "us-east-1"},
    {"name": "ENVIRONMENT", "value": "prod"},
    {"name": "LOG_LEVEL", "value": "INFO"}
  ],
  "secrets": [
    {"name": "DATABASE_PASSWORD", "valueFrom": "arn:aws:secretsmanager:..."}
  ],
  "logConfiguration": {
    "logDriver": "awslogs",
    "options": {
      "awslogs-group": "/ecs/incident-agent",
      "awslogs-region": "us-east-1",
      "awslogs-stream-prefix": "ecs"
    }
  }
}
```

---

## 🚀 Deployment Automation

### **Manual Deployment Script** (`ecs/deploy-ecs.sh`)

**Features**:
- Build Docker image
- Login to ECR
- Push image to ECR
- Register ECS task definition
- Update ECS service
- Wait for service stability
- Print API endpoint

**Usage**:
```bash
# Deploy production image
./ecs/deploy-ecs.sh prod v1.0.0

# Deploy development image
./ecs/deploy-ecs.sh dev latest
```

---

## 🔄 CI/CD Pipeline

### **Deployment Workflow** (`.github/workflows/deploy.yml`)

**Triggers**:
- Push to `main` branch → Auto-deploy to production
- Push to `develop` branch → Auto-deploy to staging
- Manual workflow dispatch → Choose environment

**Jobs**:

#### 1. **Test Job** (Parallel)
- Python 3.10, 3.11, 3.12
- PostgreSQL service container
- Unit tests (guardrails + agent)
- Integration tests
- Code coverage reporting

#### 2. **Build Job** (Depends on: Test)
- AWS IAM role assumption (OIDC)
- ECR login
- Docker image build
- Push to ECR
- Output image URI

#### 3. **Deploy Job** (Depends on: Build, only on main)
- AWS IAM role assumption (OIDC)
- Register new ECS task definition
- Update ECS service
- Wait for service stability
- Verify deployment (running_count == desired_count)

#### 4. **Notify Job** (Always)
- Report deployment status

---

### **Tests Workflow** (`.github/workflows/tests.yml`)

**Triggers**:
- Push to `main` or `develop`
- Pull requests to `main` or `develop`

**Jobs**:

#### 1. **Test Matrix** (Python 3.10, 3.11, 3.12)
- PostgreSQL 15 service
- Run guardrails tests
- Run agent tests
- Run integration tests
- Generate coverage reports
- Upload to codecov

#### 2. **Lint Job**
- flake8 (style checking)
- black (formatting)
- isort (import ordering)
- mypy (type checking)

#### 3. **Security Job**
- bandit (code security)
- safety (dependency security)

---

## 📊 Monitoring & Logging

### **CloudWatch Log Groups**

**ECS Logs** (`/ecs/incident-agent`):
- Application output
- Startup logs
- Error traces

**API Logs** (`/api/incident-agent`):
- HTTP requests/responses
- API errors
- Performance metrics

### **CloudWatch Alarms**

| Alarm | Metric | Threshold | Action |
|-------|--------|-----------|--------|
| ECS CPU High | CPUUtilization | > 80% | SNS notification |
| ECS Memory High | MemoryUtilization | > 85% | SNS notification |
| RDS CPU High | CPUUtilization | > 80% | SNS notification |

---

## 📈 Performance & Scalability

### **Auto-Scaling Configuration**

| Metric | Current | Min | Max | Target |
|--------|---------|-----|-----|--------|
| ECS Tasks | 2 | 2 | 4 | N/A |
| CPU Util | - | - | - | 70% |
| Memory Util | - | - | - | 80% |

---

## 🔐 Security Best Practices

1. **Network Isolation**:
   - ECS tasks in private subnets
   - NAT gateways for outbound access
   - Security groups restrict traffic

2. **Secrets Management**:
   - Database password in AWS Secrets Manager
   - IAM role-based access (no hardcoded credentials)
   - Encryption with KMS

3. **IAM Least Privilege**:
   - Task execution role: Only pull images + logs + secrets
   - Task role: Only required AWS API permissions
   - No wildcard (*) permissions

4. **Database Security**:
   - VPC-only access (no public endpoint)
   - Multi-AZ for high availability
   - Automated backups (7-day retention)

5. **Container Image Security**:
   - Image pulled from private ECR
   - Ephemeral containers (no persistent storage)
   - Health checks enforce readiness

6. **Audit & Compliance**:
   - CloudWatch logs all API calls
   - Git history tracks all changes
   - GitHub Actions logs all deployments

---

## 📝 Deployment Instructions

### **1. Prerequisites**

```bash
# Install Terraform
terraform version  # >= 1.0

# Install AWS CLI
aws --version

# Configure AWS credentials
aws configure

# Git setup
git init
git remote add origin https://github.com/chehakmiglani/Digital_security.git
```

### **2. Terraform Deployment**

```bash
cd terraform

# Initialize Terraform
terraform init

# Plan infrastructure
terraform plan -out=tfplan

# Apply infrastructure
terraform apply tfplan

# Get outputs
terraform output
```

### **3. ECR Repository Setup**

```bash
# Login to ECR
aws ecr get-login-password --region us-east-1 | \
  docker login --username AWS --password-stdin ACCOUNT_ID.dkr.ecr.us-east-1.amazonaws.com

# Build and push initial image
cd ..
./ecs/deploy-ecs.sh prod latest
```

### **4. Database Migration**

```bash
# Get RDS endpoint from Terraform outputs
RDS_ENDPOINT=$(terraform output -raw rds_cluster_endpoint)

# Run Alembic migrations
alembic upgrade head -x sqlalchemy.url="postgresql://incident_admin:PASSWORD@$RDS_ENDPOINT:5432/incident_db"
```

### **5. GitHub Actions Setup**

1. Create AWS IAM role for GitHub OIDC
2. Add secrets to GitHub repository:
   - `AWS_ROLE_TO_ASSUME`: IAM role ARN
   - `ECS_TASK_EXECUTION_ROLE_ARN`: ECS execution role ARN
   - `ECS_TASK_ROLE_ARN`: ECS task role ARN

3. Push to main branch:
```bash
git push origin main
```

4. Monitor deployment:
   - GitHub Actions → Actions tab
   - AWS ECS → Services → incident-agent-service

---

## ✅ Deployment Checklist

- [ ] Terraform state bucket created
- [ ] VPC and subnets provisioned
- [ ] RDS Aurora cluster running
- [ ] ECS cluster and service created
- [ ] Application Load Balancer healthy
- [ ] Docker image built and pushed to ECR
- [ ] ECS tasks running (2+ instances)
- [ ] Health checks passing
- [ ] API endpoint accessible
- [ ] Database migrations completed
- [ ] CloudWatch logs configured
- [ ] CloudWatch alarms created
- [ ] GitHub Actions configured
- [ ] Auto-scaling policies active

---

## 🎓 What's Next?

### **Post-Deployment**

1. **Production Testing**:
   - Test `/health` endpoint
   - Send sample alerts via `/alerts/ingest`
   - Verify action execution and approvals

2. **Performance Tuning**:
   - Monitor CloudWatch metrics
   - Adjust auto-scaling thresholds
   - Optimize RDS instance class if needed

3. **Monitoring Enhancements**:
   - Setup SNS/PagerDuty alerts
   - Create CloudWatch dashboards
   - Configure log aggregation (ELK, Datadog)

4. **Security Hardening**:
   - Enable WAF on ALB
   - Configure VPC Flow Logs
   - Implement GuardDuty integration

5. **Disaster Recovery**:
   - Test RDS backup/restore
   - Document recovery procedures
   - Setup cross-region replication

---

## 📚 Documentation Files

- [PROJECT_OVERVIEW.md](../PROJECT_OVERVIEW.md) - High-level project summary
- [ARCHITECTURE.md](../ARCHITECTURE.md) - Detailed system architecture
- [PHASE1_COMPLETE.md](../PHASE1_COMPLETE.md) - Phase 1: Core API
- [PHASE2_COMPLETE.md](../PHASE2_COMPLETE.md) - Phase 2: LLM & Guardrails
- [PHASE25_COMPLETE.md](../PHASE25_COMPLETE.md) - Phase 2.5: Agent Integration
- [PHASE3_COMPLETE.md](../PHASE3_COMPLETE.md) - This file

---

## 📞 Support & Troubleshooting

### **Common Issues**

**ECS tasks not starting**:
```bash
# Check task logs
aws logs tail /ecs/incident-agent --follow

# Check service events
aws ecs describe-services --cluster incident-agent-cluster \
  --services incident-agent-service \
  --query 'services[0].events[:5]'
```

**RDS connection issues**:
```bash
# Test connection
psql -h CLUSTER_ENDPOINT -U incident_admin -d incident_db

# Check security group
aws ec2 describe-security-groups --group-ids sg-xxxxx
```

**Image not found in ECR**:
```bash
# List ECR images
aws ecr describe-images --repository-name incident-agent

# Push new image
docker push ACCOUNT_ID.dkr.ecr.us-east-1.amazonaws.com/incident-agent:latest
```

---

**Version**: 3.0.0  
**Last Updated**: January 20, 2026  
**Status**: Production Ready ✅
