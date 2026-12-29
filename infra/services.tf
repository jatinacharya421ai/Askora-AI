locals {
  # Cloud Run's stable URL form, known before the services exist, avoids a dependency cycle.
  url = { for name in ["gateway", "auth", "chat", "billing", "agent"] :
    name => "https://askora-${name}-${var.project_number}.${var.region}.run.app"
  }

  services = {
    gateway = {
      memory = "512Mi"
      min    = 0
      env = {
        AUTH_SERVICE_URL    = local.url.auth
        CHAT_SERVICE_URL    = local.url.chat
        BILLING_SERVICE_URL = local.url.billing
        AGENT_SERVICE_URL   = local.url.agent
        COOKIE_SECURE       = "true"
        TRUST_PROXY         = "true"
      }
      secrets = { INTERNAL_TOKEN = "INTERNAL_TOKEN", REDIS_URL = "REDIS_URL" }
    }
    auth = {
      memory  = "512Mi"
      min     = 0
      env     = { FIREBASE_PROJECT_ID = var.firebase_project_id, STARTING_CREDITS = tostring(var.starting_credits) }
      secrets = { INTERNAL_TOKEN = "INTERNAL_TOKEN", DATABASE_URL = "AUTH_DATABASE_URL" }
    }
    chat = {
      memory  = "512Mi"
      min     = 0
      env     = { AGENT_SERVICE_URL = local.url.agent }
      secrets = { INTERNAL_TOKEN = "INTERNAL_TOKEN", DATABASE_URL = "CHAT_DATABASE_URL" }
    }
    billing = {
      memory = "512Mi"
      min    = 0
      env    = { AUTH_SERVICE_URL = local.url.auth, RAZORPAY_KEY_ID = var.razorpay_key_id }
      secrets = merge(
        { INTERNAL_TOKEN = "INTERNAL_TOKEN", DATABASE_URL = "BILLING_DATABASE_URL" },
        { for name in setintersection(var.optional_secrets, ["RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"]) : name => name },
      )
    }
    agent = {
      memory = "1Gi"
      min    = var.agent_min_instances
      env = merge(var.models, {
        AUTH_SERVICE_URL  = local.url.auth
        CHAT_SERVICE_URL  = local.url.chat
        QDRANT_URL        = var.qdrant_url
        DAILY_REQUEST_CAP = tostring(var.daily_request_cap)
        STORAGE_BACKEND   = "gcs"
        GCS_BUCKET        = var.gcs_bucket
      })
      secrets = merge(
        { for name in ["INTERNAL_TOKEN", "REDIS_URL", "QDRANT_API_KEY", "GOOGLE_API_KEY"] : name => name },
        { for name in setintersection(var.optional_secrets, ["GROQ_API_KEY", "TAVILY_API_KEY"]) : name => name },
      )
    }
  }

  # One access grant per service and secret.
  secret_access = merge(
    { for pair in flatten([
      for service, config in local.services : [
        for secret in values(config.secrets) : { service = service, secret = secret }
      ]
    ]) : "${pair.service}/${pair.secret}" => pair },
    { "migrate/MIGRATION_DATABASE_URL" = { service = "migrate", secret = "MIGRATION_DATABASE_URL" } },
  )
}

resource "google_service_account" "service" {
  for_each   = toset(concat(keys(local.services), ["migrate"]))
  account_id = "askora-${each.key}"
}

resource "google_secret_manager_secret_iam_member" "service" {
  for_each  = local.secret_access
  secret_id = "askora-${lower(replace(each.value.secret, "_", "-"))}"
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.service[each.value.service].member
}

resource "google_cloud_run_v2_service" "service" {
  for_each   = local.services
  name       = "askora-${each.key}"
  location   = var.region
  ingress    = "INGRESS_TRAFFIC_ALL"
  depends_on = [google_secret_manager_secret_iam_member.service]

  template {
    service_account                  = google_service_account.service[each.key].email
    timeout                          = "300s"
    max_instance_request_concurrency = 80
    scaling {
      min_instance_count = each.value.min
      max_instance_count = var.max_instances
    }
    containers {
      # deploy.sh owns the image after the first apply.
      image = "us-docker.pkg.dev/cloudrun/container/hello"
      args  = each.key == "agent" ? null : [each.key]
      resources {
        limits = { cpu = "1", memory = each.value.memory }
      }
      dynamic "env" {
        for_each = merge(each.value.env, { SERVICE_AUTH = "google" })
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = each.value.secrets
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = "askora-${lower(replace(env.value, "_", "-"))}"
              version = "latest"
            }
          }
        }
      }
    }
  }
  lifecycle {
    ignore_changes = [template[0].containers[0].image, client, client_version]
  }
}

resource "google_cloud_run_v2_job" "migrate" {
  name       = "askora-migrate"
  location   = var.region
  depends_on = [google_secret_manager_secret_iam_member.service]

  template {
    template {
      service_account = google_service_account.service["migrate"].email
      max_retries     = 0
      containers {
        image   = "us-docker.pkg.dev/cloudrun/container/job"
        command = ["alembic"]
        args    = ["upgrade", "head"]
        env {
          name = "MIGRATION_DATABASE_URL"
          value_source {
            secret_key_ref {
              secret  = "askora-migration-database-url"
              version = "latest"
            }
          }
        }
      }
    }
  }
  lifecycle {
    ignore_changes = [template[0].template[0].containers[0].image, client, client_version]
  }
}
