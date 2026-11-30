variable "aws_profile" {
  description = "Local AWS profile that supplies temporary credentials."
  type        = string
  default     = "marstriage-terraform"
}

variable "expected_account_id" {
  description = "AWS account ID of My First Project; supplied outside Git."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_account_id))
    error_message = "expected_account_id must contain exactly 12 digits."
  }
}