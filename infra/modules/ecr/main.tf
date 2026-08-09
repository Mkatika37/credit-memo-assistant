resource "aws_ecr_repository" "app" {
  name = var.project_name

  # MUTABLE so CI/CD can keep pushing a moving "latest" tag on every merge
  # to main without a tag-collision error. The tradeoff (a tag no longer
  # uniquely pins one image) is acceptable here since ECS deployments will
  # reference the image by digest at deploy time, not by trusting "latest"
  # to mean one specific build.
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = {
    Project = var.project_name
  }
}

resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Expire untagged images after ${var.untagged_image_expiry_days} days"
        selection = {
          tagStatus   = "untagged"
          countType   = "sinceImagePushed"
          countUnit   = "days"
          countNumber = var.untagged_image_expiry_days
        }
        action = {
          type = "expire"
        }
      }
    ]
  })
}
