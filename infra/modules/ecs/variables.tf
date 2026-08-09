variable "project_name" {
  type = string
}

variable "aws_region" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "public_subnet_ids" {
  description = "Both the ALB and the Fargate task live here (no NAT, per the cost/complexity decision)"
  type        = list(string)
}

variable "alb_security_group_id" {
  type = string
}

variable "ecs_task_security_group_id" {
  type = string
}

variable "ecr_repository_url" {
  type = string
}

variable "image_tag" {
  type    = string
  default = "latest"
}

variable "execution_role_arn" {
  type = string
}

variable "task_role_arn" {
  type = string
}

variable "app_port" {
  type    = number
  default = 8000
}

variable "cpu" {
  description = "Fargate CPU units. 1024 = 1 vCPU"
  type        = number
  default     = 1024
}

variable "memory" {
  description = "MB. Sized above the minimum for a 1-vCPU task because sentence-transformers/torch load an embedding model in-process"
  type        = number
  default     = 2048
}

variable "desired_count" {
  type    = number
  default = 1
}

variable "log_retention_days" {
  type    = number
  default = 14
}

variable "llm_provider" {
  type    = string
  default = "anthropic"
}

variable "llm_api_key_secret_arn" {
  type = string
}

variable "app_api_key_secret_arn" {
  type = string
}

variable "rds_address" {
  type = string
}

variable "rds_port" {
  type = number
}

variable "rds_db_name" {
  type = string
}

variable "rds_master_username" {
  type = string
}

variable "rds_master_user_secret_arn" {
  type = string
}
