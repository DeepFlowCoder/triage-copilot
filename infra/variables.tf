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
  description = "Billing account of the project, for the US$10 budget alert."
  type        = string
}

variable "alert_email" {
  description = "Where the budget alert is sent."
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

variable "budget_usd" {
  type    = number
  default = 10
}
