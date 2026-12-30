# A single optional input keeps the E1.21 baseline intact. This module never
# grants invocation, dispatch or changes either reserved concurrency limit.
variable "cloud_candidate" {
  description = "Reviewed Sydney E1 inputs only. Keep null until infrastructure review."
  type = object({
    pool_id             = string
    client_id           = string
    subnet              = string
    security_group      = string
    rc8_manifest_digest = string
  })
  default = null
}

variable "gateway_phase" {
  description = "Gateway only. Lambda and the Observer stay locked in every phase."
  type        = string
  nullable    = false
  default     = "hold"
  validation {
    condition     = var.gateway_phase == "hold" || (contains(["staged", "open"], var.gateway_phase) && var.single_job_hold != null && var.cloud_candidate != null)
    error_message = "Gateway staging requires the existing single-job HOLD inputs."
  }
}

module "integration" {
  gateway_phase = var.gateway_phase
  source        = "./integration"

  integration = var.cloud_candidate == null ? null : {
    account_id          = var.expected_account_id
    pool_id             = var.cloud_candidate.pool_id
    client_id           = var.cloud_candidate.client_id
    subnet              = var.cloud_candidate.subnet
    security_group      = var.cloud_candidate.security_group
    rc8_manifest_digest = var.cloud_candidate.rc8_manifest_digest
  }

  depends_on = [aws_s3_bucket.artifacts, aws_iam_role.worker_task]
}
