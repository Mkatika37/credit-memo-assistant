variable "project_name" {
  type = string
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "security_group_id" {
  type = string
}

variable "instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "allocated_storage" {
  description = "GB, gp3"
  type        = number
  default     = 20
}

variable "engine_version" {
  type    = string
  default = "17.10"
}

variable "db_name" {
  type    = string
  default = "creditmemo"
}

variable "master_username" {
  type    = string
  default = "creditmemo_admin"
}

variable "backup_retention_period" {
  description = "Days. Kept short -- this is a demo instance meant to be torn down between uses, not a durability guarantee"
  type        = number
  default     = 1
}
