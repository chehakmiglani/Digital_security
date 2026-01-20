variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Environment name"
  type        = string
  default     = "prod"
}

variable "project_name" {
  description = "Project name"
  type        = string
  default     = "incident-agent"
}

variable "vpc_cidr" {
  description = "VPC CIDR block"
  type        = string
  default     = "10.0.0.0/16"
}

variable "db_name" {
  description = "Database name"
  type        = string
  default     = "incident_db"
}

variable "db_username" {
  description = "Database master username"
  type        = string
  default     = "incident_admin"
  sensitive   = true
}

variable "db_instance_class" {
  description = "RDS instance class"
  type        = string
  default     = "db.t4g.medium"
}

variable "ecs_cluster_name" {
  description = "ECS cluster name"
  type        = string
  default     = "incident-agent-cluster"
}

variable "ecs_task_cpu" {
  description = "ECS task CPU"
  type        = string
  default     = "512"
}

variable "ecs_task_memory" {
  description = "ECS task memory"
  type        = string
  default     = "1024"
}

variable "ecs_desired_count" {
  description = "Desired number of ECS tasks"
  type        = number
  default     = 2
}

variable "docker_image" {
  description = "Docker image URI"
  type        = string
  default     = "incident-agent:latest"
}

variable "container_port" {
  description = "Container port"
  type        = number
  default     = 8000
}

variable "alb_port" {
  description = "ALB port"
  type        = number
  default     = 80
}

variable "tags" {
  description = "Common tags"
  type        = map(string)
  default = {
    Project = "IncidentResponseAgent"
  }
}
