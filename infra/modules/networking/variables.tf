variable "project_name" {
  type = string
}

variable "vpc_cidr" {
  type = string
}

variable "public_subnet_cidrs" {
  type = list(string)
}

variable "private_subnet_cidrs" {
  description = "For RDS only -- no NAT/IGW route, fully isolated except for intra-VPC traffic"
  type        = list(string)
}

variable "availability_zones" {
  type = list(string)
}

variable "app_port" {
  description = "Port the backend container listens on"
  type        = number
  default     = 8000
}
