#!/bin/bash

# ECS Service Deployment Script
# Usage: ./deploy-ecs.sh <environment> <image_tag>

set -e

ENVIRONMENT=${1:-prod}
IMAGE_TAG=${2:-latest}
REGION=${AWS_REGION:-us-east-1}
PROJECT_NAME="incident-agent"
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)

echo "🚀 Deploying Incident Agent to ECS"
echo "Environment: $ENVIRONMENT"
echo "Image Tag: $IMAGE_TAG"
echo "Region: $REGION"
echo "Account ID: $ACCOUNT_ID"
echo ""

# Get ECR repository URL
ECR_REPO=$(aws ecr describe-repositories \
  --repository-names $PROJECT_NAME \
  --region $REGION \
  --query 'repositories[0].repositoryUri' \
  --output text 2>/dev/null || echo "")

if [ -z "$ECR_REPO" ]; then
  echo "📦 Creating ECR repository..."
  ECR_REPO=$(aws ecr create-repository \
    --repository-name $PROJECT_NAME \
    --region $REGION \
    --query 'repository.repositoryUri' \
    --output text)
fi

IMAGE_URI="$ECR_REPO:$IMAGE_TAG"
echo "📦 Image URI: $IMAGE_URI"
echo ""

# Build Docker image
echo "🐳 Building Docker image..."
docker build -f docker/Dockerfile -t $PROJECT_NAME:$IMAGE_TAG .
echo "✅ Docker image built successfully"
echo ""

# Tag and push to ECR
echo "🔐 Logging in to ECR..."
aws ecr get-login-password --region $REGION | \
  docker login --username AWS --password-stdin $ACCOUNT_ID.dkr.ecr.$REGION.amazonaws.com

echo "📤 Pushing image to ECR..."
docker tag $PROJECT_NAME:$IMAGE_TAG $IMAGE_URI
docker push $IMAGE_URI
echo "✅ Image pushed successfully"
echo ""

# Get ECS cluster and service names
CLUSTER_NAME="${PROJECT_NAME}-cluster"
SERVICE_NAME="${PROJECT_NAME}-service"

echo "📋 Updating ECS service..."
# Register new task definition
TASK_REVISION=$(aws ecs register-task-definition \
  --family $PROJECT_NAME \
  --container-definitions "$(cat ecs/task-definition.json | sed "s|IMAGE_URI|$IMAGE_URI|g")" \
  --region $REGION \
  --query 'taskDefinition.revision' \
  --output text)

echo "✅ Task definition registered: revision $TASK_REVISION"
echo ""

# Update service
echo "🔄 Updating service..."
aws ecs update-service \
  --cluster $CLUSTER_NAME \
  --service $SERVICE_NAME \
  --task-definition $PROJECT_NAME:$TASK_REVISION \
  --region $REGION

echo "✅ Service updated successfully"
echo ""

# Wait for service to stabilize
echo "⏳ Waiting for service to stabilize (this may take 2-5 minutes)..."
aws ecs wait services-stable \
  --cluster $CLUSTER_NAME \
  --services $SERVICE_NAME \
  --region $REGION

echo "✅ Service is stable"
echo ""

# Get load balancer endpoint
echo "🔍 Retrieving load balancer endpoint..."
ALB_DNS=$(aws elbv2 describe-load-balancers \
  --query "LoadBalancers[?LoadBalancerName=='incident-agent-alb'].DNSName" \
  --region $REGION \
  --output text)

echo "✅ Deployment complete!"
echo ""
echo "📍 API Endpoint: http://$ALB_DNS"
echo "📊 Check status: aws ecs describe-services --cluster $CLUSTER_NAME --services $SERVICE_NAME --region $REGION"
