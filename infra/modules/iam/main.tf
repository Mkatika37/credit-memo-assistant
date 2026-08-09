data "aws_caller_identity" "current" {}

data "aws_iam_policy_document" "ecs_tasks_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# Used by the ECS AGENT (not application code) to pull the image, write
# logs, and fetch secrets before the container starts. Deliberately a
# hand-written policy instead of the AWS-managed
# AmazonECSTaskExecutionRolePolicy, because that managed policy grants
# ecr:BatchGetImage/logs:PutLogEvents etc. on resource "*" -- every
# statement below is scoped to this one repo / this one log group / this
# one secret-name prefix instead.
resource "aws_iam_role" "execution" {
  name               = "${var.project_name}-ecs-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_trust.json

  tags = {
    Project = var.project_name
  }
}

data "aws_iam_policy_document" "execution" {
  statement {
    sid     = "ECRAuth"
    actions = ["ecr:GetAuthorizationToken"]
    # This specific action has no resource-level permissions in AWS's IAM
    # model -- "*" here is the only valid value, not a scoping gap.
    resources = ["*"]
  }

  statement {
    sid = "ECRPull"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:GetDownloadUrlForLayer",
      "ecr:BatchGetImage",
    ]
    resources = [var.ecr_repository_arn]
  }

  statement {
    sid = "LogsWrite"
    actions = [
      "logs:CreateLogStream",
      "logs:PutLogEvents",
    ]
    resources = [
      "arn:aws:logs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:log-group:/ecs/${var.project_name}:*"
    ]
  }

  statement {
    sid     = "SecretsRead"
    actions = ["secretsmanager:GetSecretValue"]
    # Secrets Manager appends a random 6-character suffix to every secret's
    # ARN, so the exact ARN can't be known before the secret exists. Scoped
    # by name prefix (this project's own secrets) plus the "rds!db-*"
    # prefix RDS's managed-master-password feature always uses (a fixed
    # AWS naming convention, not something this project chose) -- not "*".
    resources = [
      "arn:aws:secretsmanager:${var.aws_region}:${data.aws_caller_identity.current.account_id}:secret:${var.project_name}/*",
      "arn:aws:secretsmanager:${var.aws_region}:${data.aws_caller_identity.current.account_id}:secret:rds!db-*",
    ]
  }
}

resource "aws_iam_role_policy" "execution" {
  name   = "${var.project_name}-ecs-execution-policy"
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.execution.json
}

# Used by the APPLICATION CODE running inside the container (what boto3
# inside app/ would assume, if it called AWS at all). It currently doesn't
# call any AWS API at runtime -- secrets are resolved by the execution role
# before the container starts, not read by the app itself -- so this role
# intentionally has no policy attached. Add one here, narrowly, only if
# the app ever needs to call AWS directly.
resource "aws_iam_role" "task" {
  name               = "${var.project_name}-ecs-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_trust.json

  tags = {
    Project = var.project_name
  }
}
