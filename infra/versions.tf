terraform {
  required_version = ">= 1.9"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }

  # The bucket and prefix come from `terraform init -backend-config`, set by bootstrap.sh.
  backend "gcs" {}
}

provider "google" {
  project = var.project_id
  region  = var.region
}
