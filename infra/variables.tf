variable "project_id" {
  description = "The existing Google Cloud project that has billing enabled."
  type        = string
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "github_repo" {
  description = "owner/name of the repository whose main branch may deploy."
  type        = string
}

variable "billing_account_id" {
  description = "Billing account of the project, for the billing stop budget."
  type        = string
}

variable "alert_email" {
  description = "Where the billing stop's email is sent when it acts."
  type        = string
}

variable "image" {
  description = "Container image of the service. Deploys from GitHub Actions replace it; Terraform ignores later changes."
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
}

variable "dataset_id" {
  type    = string
  default = "triage"
}

variable "billing_stop_amount" {
  description = "Net cost this month, in the billing account's own currency, at which billing is unlinked from the project. About one US cent: bootstrap.sh sets 0.01 for a US dollar account and requires BILLING_STOP_AMOUNT for any other currency, so no default hides a currency mismatch."
  type        = number
  validation {
    condition     = var.billing_stop_amount > 0
    error_message = "The billing stop needs an amount above zero."
  }
}
