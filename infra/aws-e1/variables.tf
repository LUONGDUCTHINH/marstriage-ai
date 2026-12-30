variable "aws_region" {
  type    = string
  default = "ap-southeast-2"
}

variable "expected_account_id" {
  type     = string
  nullable = false
  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_account_id))
    error_message = "Provide a 12-digit AWS account ID for the Sydney provider guard."
  }
}

variable "project_name" {
  type    = string
  default = "marstriage-ai"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "release" {
  type    = string
  default = "e1"
}
