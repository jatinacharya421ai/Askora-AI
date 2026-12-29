output "site_url" { value = local.url.gateway }
output "deployer" { value = google_service_account.deployer.email }
output "workload_identity_provider" { value = google_iam_workload_identity_pool_provider.github.name }
