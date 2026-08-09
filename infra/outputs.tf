output "vpc_id" {
  value = module.networking.vpc_id
}

output "public_subnet_ids" {
  value = module.networking.public_subnet_ids
}

output "private_subnet_ids" {
  value = module.networking.private_subnet_ids
}

output "alb_security_group_id" {
  value = module.networking.alb_security_group_id
}

output "ecs_task_security_group_id" {
  value = module.networking.ecs_task_security_group_id
}

output "rds_security_group_id" {
  value = module.networking.rds_security_group_id
}

output "ecr_repository_url" {
  value = module.ecr.repository_url
}

output "ecs_execution_role_arn" {
  value = module.iam.execution_role_arn
}

output "ecs_task_role_arn" {
  value = module.iam.task_role_arn
}

output "rds_endpoint" {
  value = module.rds.endpoint
}

output "rds_master_user_secret_arn" {
  value = module.rds.master_user_secret_arn
}

output "app_api_key_secret_arn" {
  value = module.secrets.app_api_key_secret_arn
}

output "llm_api_key_secret_arn" {
  value = module.secrets.llm_api_key_secret_arn
}

output "alb_dns_name" {
  value = module.ecs.alb_dns_name
}

output "ecs_cluster_name" {
  value = module.ecs.cluster_name
}

output "ecs_service_name" {
  value = module.ecs.service_name
}
