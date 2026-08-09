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

  # Without this, `terraform destroy` refuses to delete a repo that still
  # holds an image (found the hard way: a real teardown failed on exactly
  # this). This is a demo project meant to be destroyed and redeployed
  # repeatedly -- losing a cached image on destroy is the right tradeoff,
  # not a real production repo you'd want this protection on.
  force_delete = true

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
