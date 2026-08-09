output "app_api_key_secret_arn" {
  value = aws_secretsmanager_secret.app_api_key.arn
}

output "llm_api_key_secret_arn" {
  value = aws_secretsmanager_secret.llm_api_key.arn
}

output "llm_api_key_secret_name" {
  value = aws_secretsmanager_secret.llm_api_key.name
}
