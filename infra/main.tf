data "google_project" "this" {}

locals {
  apis = [
    "run.googleapis.com",
    "artifactregistry.googleapis.com",
    "bigquery.googleapis.com",
    "secretmanager.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "sts.googleapis.com",
    "cloudtrace.googleapis.com",
    "monitoring.googleapis.com",
    "billingbudgets.googleapis.com",
  ]
  # What the secret holds until the owner stores the real key; the app treats it as no key.
  unset_key = "unset"
}

# Salts the hash of a visitor's address; it must survive restarts and be shared by instances.
resource "random_id" "visitor_salt" {
  byte_length = 16
}

resource "google_project_service" "api" {
  for_each           = toset(local.apis)
  service            = each.value
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "app" {
  repository_id = "triage-copilot"
  location      = var.region
  format        = "DOCKER"
  depends_on    = [google_project_service.api]
}

resource "google_bigquery_dataset" "triage" {
  dataset_id = var.dataset_id
  location   = "US"
  depends_on = [google_project_service.api]
}

# Loaded by the deploy workflow: the sampled training complaints, their outcome and embeddings.
resource "google_bigquery_table" "cases" {
  dataset_id          = google_bigquery_dataset.triage.dataset_id
  table_id            = "cases"
  deletion_protection = false
  schema = jsonencode([
    { name = "id", type = "STRING", mode = "REQUIRED" },
    { name = "company_response", type = "STRING", mode = "REQUIRED" },
    { name = "label", type = "STRING", mode = "REQUIRED" },
    { name = "company", type = "STRING", mode = "NULLABLE" },
    { name = "date_received", type = "STRING", mode = "NULLABLE" },
    { name = "text", type = "STRING", mode = "REQUIRED" },
    { name = "embedding", type = "FLOAT64", mode = "REPEATED" },
  ])
}

# One row per allowed live request; the app counts these rows for its daily limits.
resource "google_bigquery_table" "live_usage" {
  dataset_id          = google_bigquery_dataset.triage.dataset_id
  table_id            = "live_usage"
  deletion_protection = false
  time_partitioning {
    type  = "DAY"
    field = "day"
  }
  schema = jsonencode([
    { name = "day", type = "DATE", mode = "REQUIRED" },
    { name = "visitor", type = "STRING", mode = "REQUIRED" },
    { name = "requested_at", type = "TIMESTAMP", mode = "REQUIRED" },
  ])
}

resource "google_secret_manager_secret" "gemini" {
  secret_id = "gemini-api-key"
  replication {
    auto {}
  }
  depends_on = [google_project_service.api]
}

resource "google_secret_manager_secret_version" "placeholder" {
  secret      = google_secret_manager_secret.gemini.id
  secret_data = local.unset_key
  lifecycle {
    ignore_changes = [secret_data]
  }
}

resource "google_service_account" "runtime" {
  account_id   = "triage-runtime"
  display_name = "Triage Copilot demo (Cloud Run)"
}

resource "google_service_account" "deployer" {
  account_id   = "triage-deployer"
  display_name = "Triage Copilot deploys from GitHub Actions"
}

resource "google_project_iam_member" "runtime" {
  for_each = toset(["roles/bigquery.jobUser", "roles/cloudtrace.agent"])
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.runtime.email}"
}

resource "google_bigquery_dataset_iam_member" "runtime" {
  dataset_id = google_bigquery_dataset.triage.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.runtime.email}"
}

resource "google_secret_manager_secret_iam_member" "runtime" {
  secret_id = google_secret_manager_secret.gemini.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.runtime.email}"
}

# The deployer pushes an image, rolls out a revision and reloads the cases table; it cannot
# change infrastructure, which only bootstrap.sh applies.
resource "google_project_iam_member" "deployer" {
  for_each = toset(["roles/run.developer", "roles/bigquery.jobUser"])
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.deployer.email}"
}

resource "google_artifact_registry_repository_iam_member" "deployer" {
  repository = google_artifact_registry_repository.app.name
  location   = var.region
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${google_service_account.deployer.email}"
}

resource "google_bigquery_dataset_iam_member" "deployer" {
  dataset_id = google_bigquery_dataset.triage.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.deployer.email}"
}

resource "google_service_account_iam_member" "deployer_acts_as_runtime" {
  service_account_id = google_service_account.runtime.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.deployer.email}"
}

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github"
  depends_on                = [google_project_service.api]
}

# Only workflows of this repository running on main can sign in as the deployer.
resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-actions"
  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
  }
  attribute_condition = "assertion.repository == \"${var.github_repo}\" && assertion.ref == \"refs/heads/main\""
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "github_deploys" {
  service_account_id = google_service_account.deployer.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repo}"
}

resource "google_cloud_run_v2_service" "app" {
  name                = "triage-copilot"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false

  template {
    service_account                  = google_service_account.runtime.email
    max_instance_request_concurrency = 20
    timeout                          = "120s"

    scaling {
      min_instance_count = 0
      max_instance_count = 2
    }

    containers {
      image = var.image
      ports {
        container_port = 8080
      }
      resources {
        limits = {
          cpu    = "1"
          memory = "2Gi"
        }
      }
      env {
        name  = "TRIAGE_BQ_PROJECT"
        value = var.project_id
      }
      env {
        name  = "TRIAGE_BQ_DATASET"
        value = google_bigquery_dataset.triage.dataset_id
      }
      env {
        name  = "VISITOR_SALT"
        value = random_id.visitor_salt.hex
      }
      env {
        name  = "TRIAGE_TRACE"
        value = "gcp"
      }
      env {
        name = "GEMINI_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.gemini.secret_id
            version = "latest"
          }
        }
      }
    }
  }

  # GitHub Actions rolls out new images; a later apply must not put the old one back.
  lifecycle {
    ignore_changes = [
      template[0].containers[0].image,
      client,
      client_version,
    ]
  }

  depends_on = [
    google_project_service.api,
    google_secret_manager_secret_version.placeholder,
    google_secret_manager_secret_iam_member.runtime,
  ]
}

resource "google_cloud_run_v2_service_iam_member" "public" {
  name     = google_cloud_run_v2_service.app.name
  location = google_cloud_run_v2_service.app.location
  role     = "roles/run.invoker"
  member   = "allUsers"
}

resource "google_monitoring_notification_channel" "email" {
  display_name = "Triage Copilot budget"
  type         = "email"
  labels = {
    email_address = var.alert_email
  }
  depends_on = [google_project_service.api]
}

# A budget only notifies: it does not stop spending. The instance cap and the free Gemini key
# are what bound the cost.
resource "google_billing_budget" "demo" {
  billing_account = var.billing_account_id
  display_name    = "Triage Copilot demo"

  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
  }

  amount {
    specified_amount {
      currency_code = "USD"
      units         = tostring(var.budget_usd)
    }
  }

  threshold_rules {
    threshold_percent = 0.5
  }
  threshold_rules {
    threshold_percent = 0.9
  }
  threshold_rules {
    threshold_percent = 1.0
  }

  all_updates_rule {
    monitoring_notification_channels = [google_monitoring_notification_channel.email.id]
    disable_default_iam_recipients   = false
  }

  depends_on = [google_project_service.api]
}
