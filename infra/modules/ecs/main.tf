resource "aws_cloudwatch_log_group" "app" {
  # Must match the log-group ARN pattern the execution role's LogsWrite
  # statement (infra/modules/iam) already scopes itself to.
  name              = "/ecs/${var.project_name}"
  retention_in_days = var.log_retention_days

  tags = {
    Project = var.project_name
  }
}

resource "aws_ecs_cluster" "main" {
  name = "${var.project_name}-cluster"

  tags = {
    Project = var.project_name
  }
}

resource "aws_ecs_task_definition" "app" {
  family                   = "${var.project_name}-task"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.cpu
  memory                   = var.memory
  execution_role_arn       = var.execution_role_arn
  task_role_arn            = var.task_role_arn

  container_definitions = jsonencode([
    {
      name      = "app"
      image     = "${var.ecr_repository_url}:${var.image_tag}"
      essential = true

      portMappings = [
        {
          containerPort = var.app_port
          protocol      = "tcp"
        }
      ]

      # Plain values -- none of these are secret on their own (host/port/
      # db name are not credentials; the password is injected separately
      # below via "secrets", never here).
      environment = [
        { name = "LLM_PROVIDER", value = var.llm_provider },
        { name = "DB_HOST", value = var.rds_address },
        { name = "DB_PORT", value = tostring(var.rds_port) },
        { name = "DB_NAME", value = var.rds_db_name },
        { name = "DB_USER", value = var.rds_master_username },
      ]

      # Resolved by the execution role at container startup (see
      # infra/modules/iam) -- the app itself never calls Secrets Manager.
      # DB_PASSWORD + DB_HOST/PORT/NAME/USER above are assembled into
      # DATABASE_URL by the Dockerfile's CMD, since the RDS-managed
      # password's plaintext never passes through Terraform to be
      # assembled into one connection string here.
      secrets = [
        { name = "DB_PASSWORD", valueFrom = "${var.rds_master_user_secret_arn}:password::" },
        { name = "ANTHROPIC_API_KEY", valueFrom = "${var.llm_api_key_secret_arn}:anthropic_api_key::" },
        { name = "OPENAI_API_KEY", valueFrom = "${var.llm_api_key_secret_arn}:openai_api_key::" },
        { name = "API_KEY", valueFrom = var.app_api_key_secret_arn },
      ]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.app.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "ecs"
        }
      }
    }
  ])

  tags = {
    Project = var.project_name
  }
}

resource "aws_lb" "main" {
  name               = "${var.project_name}-alb"
  internal           = false
  load_balancer_type = "application"
  security_groups    = [var.alb_security_group_id]
  subnets            = var.public_subnet_ids

  tags = {
    Project = var.project_name
  }
}

resource "aws_lb_target_group" "app" {
  name        = "${var.project_name}-tg"
  port        = var.app_port
  protocol    = "HTTP"
  vpc_id      = var.vpc_id
  target_type = "ip" # required for awsvpc-networked Fargate tasks

  health_check {
    path                = "/"
    matcher             = "200"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }

  tags = {
    Project = var.project_name
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.main.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }
}

resource "aws_ecs_service" "app" {
  name            = "${var.project_name}-service"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.app.arn
  desired_count   = var.desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = var.public_subnet_ids
    security_groups  = [var.ecs_task_security_group_id]
    assign_public_ip = true # no NAT -- the task needs a public IP to reach the LLM APIs/ECR
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.app.arn
    container_name   = "app"
    container_port   = var.app_port
  }

  # The listener must exist before ECS tries to register targets against it.
  depends_on = [aws_lb_listener.http]

  tags = {
    Project = var.project_name
  }
}
