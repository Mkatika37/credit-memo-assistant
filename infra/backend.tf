terraform {
  # Values here must be literal -- backend blocks can't reference variables.
  # Created once by infra/bootstrap/ (see that module's outputs for the
  # exact names). If you re-run bootstrap with a different project_name or
  # account, update this block to match.
  backend "s3" {
    bucket         = "credit-memo-assistant-tfstate-322960458535"
    key            = "credit-memo-assistant/terraform.tfstate"
    region         = "us-east-1"
    dynamodb_table = "credit-memo-assistant-tfstate-lock"
    encrypt        = true
  }
}
