resource "aws_db_subnet_group" "main" {
  name       = "${var.project_name}-db-subnet-group"
  subnet_ids = var.private_subnet_ids

  tags = {
    Project = var.project_name
  }
}

resource "aws_db_instance" "main" {
  identifier     = "${var.project_name}-db"
  engine         = "postgres"
  engine_version = var.engine_version
  instance_class = var.instance_class

  allocated_storage = var.allocated_storage
  storage_type      = "gp3"
  storage_encrypted = true

  db_name  = var.db_name
  username = var.master_username
  # AWS generates and owns the master password in Secrets Manager --
  # it never exists in a .tf file, a tfvars file, or Terraform state.
  manage_master_user_password = true

  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [var.security_group_id]

  multi_az            = false
  publicly_accessible = false

  backup_retention_period = var.backup_retention_period
  deletion_protection     = false
  # A final snapshot on destroy would silently survive `terraform destroy`
  # and keep billing -- skipped deliberately for a demo instance holding
  # only synthetic data, matching AWS_DEPLOY.md's "tear it down" guidance.
  skip_final_snapshot = true
  apply_immediately   = true

  tags = {
    Project = var.project_name
  }
}
