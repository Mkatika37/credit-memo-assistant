variable "project_name" {
  type = string
}

variable "aws_region" {
  type = string
}

variable "ecr_repository_arn" {
  description = "Scopes the execution role's image-pull permission to this one repo, not all of ECR"
  type        = string
}
