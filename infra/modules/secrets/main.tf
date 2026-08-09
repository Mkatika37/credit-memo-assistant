terraform {
  required_providers {
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

# The app's own bearer token for X-API-Key auth (Phase 14 Part 3) -- an
# internally-generated value, not a vendor credential, so Terraform can
# safely mint it. random_password (not random_id) because its `result`
# attribute is marked sensitive by the provider, keeping it out of plan
# output and logs.
resource "random_password" "app_api_key" {
  length  = 64
  special = false
}

resource "aws_secretsmanager_secret" "app_api_key" {
  name = "${var.project_name}/api-key"

  tags = {
    Project = var.project_name
  }
}

resource "aws_secretsmanager_secret_version" "app_api_key" {
  secret_id     = aws_secretsmanager_secret.app_api_key.id
  secret_string = random_password.app_api_key.result
}

# LLM vendor API key(s) (Anthropic and/or OpenAI). Container only --
# deliberately NO aws_secretsmanager_secret_version here. A real vendor
# credential shouldn't pass through a chat conversation or live in
# Terraform state; populate the value yourself afterward with:
#   aws secretsmanager put-secret-value \
#     --secret-id <name> \
#     --secret-string '{"anthropic_api_key":"...","openai_api_key":"..."}'
# The ECS task definition (built later) reads specific JSON keys out of
# this one secret via the "secret-arn:json-key::" reference syntax, so
# only the key matching LLM_PROVIDER needs a real value.
resource "aws_secretsmanager_secret" "llm_api_key" {
  name = "${var.project_name}/llm-api-key"

  tags = {
    Project = var.project_name
  }
}
