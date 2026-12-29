resource "google_storage_bucket" "files" {
  name                        = var.gcs_bucket
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  lifecycle {
    prevent_destroy = true
  }
}

resource "google_storage_bucket_iam_member" "agent" {
  bucket = google_storage_bucket.files.name
  role   = "roles/storage.objectUser"
  member = google_service_account.service["agent"].member
}
