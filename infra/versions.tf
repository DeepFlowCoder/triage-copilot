terraform {
  required_version = ">= 1.9"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # The bucket and prefix come from `terraform init -backend-config`, set by bootstrap.sh.
  backend "gcs" {}
}

provider "google" {
  project = var.project_id
  region  = var.region

  # The Billing Budgets API bills the call to a project, which user credentials must name.
  user_project_override = true
  billing_project       = var.project_id
}
