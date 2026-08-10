terraform {
  # Values here must be literal -- backend blocks can't reference variables
  # at all (backend config is resolved before anything else in Terraform
  # loads). bucket/dynamodb_table are account-specific, so they're supplied
  # separately at `terraform init` time via -backend-config, not hardcoded
  # here -- see backend.hcl.example.
  backend "s3" {
    key     = "credit-memo-assistant/terraform.tfstate"
    region  = "us-east-1"
    encrypt = true
  }
}
