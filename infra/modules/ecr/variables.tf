variable "project_name" {
  type = string
}

variable "untagged_image_expiry_days" {
  description = "Untagged images (failed/superseded pushes) older than this are expired -- keeps storage cost from creeping up"
  type        = number
  default     = 7
}
