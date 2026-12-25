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
    "cloudbilling.googleapis.com",
    "pubsub.googleapis.com",
    "eventarc.googleapis.com",
    "eventarcpublishing.googleapis.com",
    "workflows.googleapis.com",
    "workflowexecutions.googleapis.com",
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

# Artifact Registry stores 0.5 GB a month for free, about one image of the demo. The deploy
# workflow deletes older images once a new one serves; these policies catch what it leaves,
# such as an image pushed by a deploy that failed later. A serving revision keeps its own copy.
resource "google_artifact_registry_repository" "app" {
  repository_id          = "triage-copilot"
  location               = var.region
  format                 = "DOCKER"
  cleanup_policy_dry_run = false

  cleanup_policies {
    id     = "delete-all"
    action = "DELETE"
    condition {
      tag_state = "ANY"
    }
  }
  # A keep policy wins over a delete policy.
  cleanup_policies {
    id     = "keep-newest"
    action = "KEEP"
    most_recent_versions {
      keep_count = 1
    }
  }

  # Scanning is billed per image whenever the Container Scanning API gets enabled.
  vulnerability_scanning_config {
    enablement_config = "DISABLED"
  }

  depends_on = [google_project_service.api]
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
# Each day's rows, which hold salted hashes of visitor addresses, are deleted 35 days later. The
# deploy step sets the same value (USAGE_PARTITION_DAYS in src/triage_copilot/demo/bigquery.py),
# so it reaches the live project without a bootstrap run and an apply keeps it.
resource "google_bigquery_table" "live_usage" {
  dataset_id          = google_bigquery_dataset.triage.dataset_id
  table_id            = "live_usage"
  deletion_protection = false
  time_partitioning {
    type          = "DAY"
    field         = "day"
    expiration_ms = 3024000000 # 35 days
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

# The deployer pushes an image, rolls out a revision, deletes the older images, reloads the cases
# table and sets live_usage's partition expiry (dataEditor on the dataset covers both); it cannot
# change other infrastructure, which only bootstrap.sh applies.
resource "google_project_iam_member" "deployer" {
  for_each = toset(["roles/run.developer", "roles/bigquery.jobUser"])
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.deployer.email}"
}

resource "google_artifact_registry_repository_iam_member" "deployer" {
  repository = google_artifact_registry_repository.app.name
  location   = var.region
  role       = "roles/artifactregistry.repoAdmin"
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

    # One instance, idle at zero, billed only while it handles requests: the always-free tier
    # covers 50 hours a month of this instance size, and the Cloud Run spend cap that
    # bootstrap.sh sets pauses the service before its list cost passes the free tier's value.
    scaling {
      min_instance_count = 0
      max_instance_count = 1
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
        cpu_idle          = true
        startup_cpu_boost = false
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
  display_name = "Triage Copilot billing stop"
  type         = "email"
  labels = {
    email_address = var.alert_email
  }
  depends_on = [google_project_service.api]
}

# The billing stop: a budget on this project's cost after free-tier credits publishes its state
# to Pub/Sub every 20 to 25 minutes, and a workflow unlinks the project from its billing account
# once that cost reaches the budget. Nothing can charge the project after that, and Google may
# delete some of its resources; bootstrap.sh and a deploy rebuild them.

resource "google_pubsub_topic" "billing" {
  name       = "billing-stop"
  depends_on = [google_project_service.api]
}

resource "google_billing_budget" "stop" {
  billing_account = var.billing_account_id
  display_name    = "Triage Copilot billing stop"

  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
    # Free-tier usage arrives as cost plus an equal credit, and Cloud Run describes its free
    # tier as a spending-based discount. Promotional credits such as a free trial's are left
    # out: they pay for usage, so the stop acts on usage that a trial would otherwise hide.
    credit_types_treatment = "INCLUDE_SPECIFIED_CREDITS"
    credit_types           = ["FREE_TIER", "DISCOUNT"]
  }

  # In the billing account's currency, which a budget may not override.
  amount {
    specified_amount {
      units = tostring(floor(var.billing_stop_amount))
      nanos = floor((var.billing_stop_amount - floor(var.billing_stop_amount)) * 1e9 + 0.5)
    }
  }

  threshold_rules {
    threshold_percent = 1.0
  }

  all_updates_rule {
    pubsub_topic                     = google_pubsub_topic.billing.id
    schema_version                   = "1.0"
    monitoring_notification_channels = [google_monitoring_notification_channel.email.id]
    disable_default_iam_recipients   = false
  }

  depends_on = [google_project_service.api]
}

resource "google_service_account" "billing_stop" {
  account_id   = "triage-billing-stop"
  display_name = "Triage Copilot billing stop (unlinks billing)"
}

# Project Billing Manager may unlink this project from its billing account and nothing else.
resource "google_project_iam_member" "billing_stop" {
  project = var.project_id
  role    = "roles/billing.projectManager"
  member  = "serviceAccount:${google_service_account.billing_stop.email}"
}

resource "google_workflows_workflow" "billing_stop" {
  name                = "billing-stop"
  region              = var.region
  description         = "Unlinks billing from the project once the billing stop budget is reached."
  service_account     = google_service_account.billing_stop.id
  source_contents     = file("${path.module}/billing_stop.yaml")
  deletion_protection = false
  depends_on          = [google_project_service.api]
}

resource "google_service_account" "billing_trigger" {
  account_id   = "triage-billing-trigger"
  display_name = "Triage Copilot billing stop (starts the workflow)"
}

resource "google_project_iam_member" "billing_trigger" {
  project = var.project_id
  role    = "roles/workflows.invoker"
  member  = "serviceAccount:${google_service_account.billing_trigger.email}"
}

resource "google_eventarc_trigger" "billing_stop" {
  name            = "billing-stop"
  location        = var.region
  service_account = google_service_account.billing_trigger.email

  matching_criteria {
    attribute = "type"
    value     = "google.cloud.pubsub.topic.v1.messagePublished"
  }

  transport {
    pubsub {
      topic = google_pubsub_topic.billing.id
    }
  }

  destination {
    workflow = google_workflows_workflow.billing_stop.id
  }

  depends_on = [google_project_iam_member.billing_trigger]
}
