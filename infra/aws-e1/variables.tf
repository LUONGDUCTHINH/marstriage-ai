variable "aws_region" {
  type    = string
  default = "ap-southeast-2"
}

variable "expected_account_id" {
  type = string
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
