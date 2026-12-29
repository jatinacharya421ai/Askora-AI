resource "google_service_account" "scheduler" {
  account_id = "askora-scheduler"
}

resource "google_cloud_run_v2_service_iam_member" "scheduler" {
  location = var.region
  name     = google_cloud_run_v2_service.service["agent"].name
  role     = "roles/run.invoker"
  member   = google_service_account.scheduler.member
}

resource "google_cloud_scheduler_job" "keepalive" {
  name             = "askora-keepalive"
  region           = var.region
  schedule         = "0 9 * * *"
  time_zone        = "Asia/Kolkata"
  attempt_deadline = "180s"

  retry_config {
    retry_count          = 3
    min_backoff_duration = "60s"
  }
  http_target {
    http_method = "POST"
    uri         = "${local.url.agent}/internal/keepalive"
    headers     = { "Content-Type" = "application/json" }
    body        = base64encode("{}")
    oidc_token {
      service_account_email = google_service_account.scheduler.email
      audience              = local.url.agent
    }
  }
}
