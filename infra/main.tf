terraform {
  required_version = ">= 1.5"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

module "networking" {
  source = "./modules/networking"

  project_name         = var.project_name
  vpc_cidr             = var.vpc_cidr
  public_subnet_cidrs  = var.public_subnet_cidrs
  private_subnet_cidrs = var.private_subnet_cidrs
  availability_zones   = var.availability_zones
  app_port             = var.app_port
}

module "ecr" {
  source = "./modules/ecr"

  project_name = var.project_name
}

module "iam" {
  source = "./modules/iam"

  project_name       = var.project_name
  aws_region         = var.aws_region
  ecr_repository_arn = module.ecr.repository_arn
}

module "rds" {
  source = "./modules/rds"

  project_name       = var.project_name
  private_subnet_ids = module.networking.private_subnet_ids
  security_group_id  = module.networking.rds_security_group_id
}

module "secrets" {
  source = "./modules/secrets"

  project_name = var.project_name
}

module "ecs" {
  source = "./modules/ecs"

  project_name               = var.project_name
  aws_region                 = var.aws_region
  vpc_id                     = module.networking.vpc_id
  public_subnet_ids          = module.networking.public_subnet_ids
  alb_security_group_id      = module.networking.alb_security_group_id
  ecs_task_security_group_id = module.networking.ecs_task_security_group_id
  ecr_repository_url         = module.ecr.repository_url
  execution_role_arn         = module.iam.execution_role_arn
  task_role_arn              = module.iam.task_role_arn
  app_port                   = var.app_port
  llm_api_key_secret_arn     = module.secrets.llm_api_key_secret_arn
  app_api_key_secret_arn     = module.secrets.app_api_key_secret_arn
  rds_address                = module.rds.address
  rds_port                   = module.rds.port
  rds_db_name                = module.rds.db_name
  rds_master_username        = module.rds.master_username
  rds_master_user_secret_arn = module.rds.master_user_secret_arn
}
