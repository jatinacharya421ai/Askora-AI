locals {
  # caller => services it may invoke
  calls = {
    gateway = ["auth", "chat", "billing", "agent"]
    agent   = ["auth", "chat"]
    billing = ["auth"]
    chat    = ["agent"]
  }
  invocations = merge([
    for caller, targets in local.calls : { for target in targets : "${caller}-${target}" => { caller = caller, target = target } }
  ]...)
}

resource "google_cloud_run_v2_service_iam_member" "internal" {
  for_each = local.invocations
  location = var.region
  name     = google_cloud_run_v2_service.service[each.value.target].name
  role     = "roles/run.invoker"
  member   = google_service_account.service[each.value.caller].member
}

resource "google_cloud_run_v2_service_iam_member" "public" {
  location = var.region
  name     = google_cloud_run_v2_service.service["gateway"].name
  role     = "roles/run.invoker"
  member   = "allUsers"
}
