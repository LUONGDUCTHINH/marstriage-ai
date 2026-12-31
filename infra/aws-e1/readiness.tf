# No default activation. A demo window must match the pinned job and open gateway.
variable "demo_window_job" {
  type        = string
  default     = null
  description = "Separately authorized single job only. Null keeps the demo disabled."
  validation {
    condition = var.demo_window_job == null || try(
      var.gateway_phase == "open" && !var.review_hold_probe &&
      var.demo_window_job == var.single_job_hold.job &&
      can(regex("^[0-9a-f]{32}$", var.demo_window_job)), false
    )
    error_message = "The window requires the exact pinned job, open gateway and no simultaneous probe."
  }
}
locals {
  demo_window = var.demo_window_job != null
}

variable "single_job_hold" {
  type = object({
    job          = string
    owner_digest = string
  })
  default = null
  validation {
    condition     = var.single_job_hold == null || var.cloud_candidate != null
    error_message = "Single-job HOLD requires the pinned E1 infrastructure."
  }
}
locals {
  stage_hold  = var.single_job_hold != null
  hold_dir    = abspath("${path.module}/../../artifacts/${var.on_demand == "off" ? "e1_47" : "e1_73"}")
  hold_config = local.stage_hold ? module.activation.patch["one"] : null
}
module "activation" {
  source        = "./activation"
  demo_window   = local.demo_window
  on_demand     = var.on_demand
  deployment_id = module.integration.gateway_deployment_id
  preview       = var.single_job_hold
  wiring = local.stage_hold ? {
    account      = var.expected_account_id
    api          = module.integration.hold_api_id["e1"]
    handoff      = module.integration.handoff["e1"]
    observer_zip = "${local.hold_dir}/observer.zip"
  } : null
}

variable "on_demand" {
  type        = string
  nullable    = false
  default     = "off"
  description = "off preserves E1.72. staged installs E1.73 locked. enabled accepts jobs."
  validation {
    condition     = var.on_demand == "off" || (contains(["staged", "enabled"], var.on_demand) && var.single_job_hold != null && var.demo_window_job == null && !var.review_hold_probe && var.gateway_phase == "open")
    error_message = "On-demand requires the authenticated owner, open gateway and no legacy demo or probe."
  }
}
