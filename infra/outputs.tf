output "service_url" {
  value = google_cloud_run_v2_service.app.uri
}

output "workload_identity_provider" {
  value = google_iam_workload_identity_pool_provider.github.name
}

output "deployer_service_account" {
  value = google_service_account.deployer.email
}

output "image_repository" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.app.repository_id}/app"
}

# bootstrap.sh keeps this version when it removes older Gemini key versions: deleting it would
# make the next apply add it again as the latest version.
output "gemini_placeholder_version" {
  value = google_secret_manager_secret_version.placeholder.version
}
