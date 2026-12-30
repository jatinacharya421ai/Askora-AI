#!/usr/bin/env bash
# One-time cloud preparation: the Terraform state bucket, the image registry and secret
# values. Reads secrets from the environment and never prints them.
set -euo pipefail
: "${PROJECT_ID:?}" "${REGION:?}"

gcloud services enable --project "$PROJECT_ID" \
  run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com \
  cloudscheduler.googleapis.com iam.googleapis.com iamcredentials.googleapis.com \
  cloudresourcemanager.googleapis.com sts.googleapis.com

state="gs://${PROJECT_ID}-tfstate"
if ! gcloud storage buckets describe "$state" >/dev/null 2>&1; then
  gcloud storage buckets create "$state" --project "$PROJECT_ID" --location "$REGION" \
    --uniform-bucket-level-access --public-access-prevention
  gcloud storage buckets update "$state" --versioning
fi

if ! gcloud artifacts repositories describe askora --project "$PROJECT_ID" --location "$REGION" >/dev/null 2>&1; then
  gcloud artifacts repositories create askora --project "$PROJECT_ID" --location "$REGION" \
    --repository-format docker
fi

# Terraform reads these by name. Run again after changing a value.
for name in INTERNAL_TOKEN MIGRATION_DATABASE_URL AUTH_DATABASE_URL CHAT_DATABASE_URL BILLING_DATABASE_URL \
  AGENT_DATABASE_URL REDIS_URL GOOGLE_API_KEY GROQ_API_KEY TAVILY_API_KEY RAZORPAY_KEY_SECRET RAZORPAY_WEBHOOK_SECRET; do
  value="${!name:-}"
  [ -n "$value" ] || { echo "skipped $name (not set)"; continue; }
  id="askora-$(echo "$name" | tr 'A-Z_' 'a-z-')"
  gcloud secrets describe "$id" --project "$PROJECT_ID" >/dev/null 2>&1 ||
    gcloud secrets create "$id" --project "$PROJECT_ID" --replication-policy automatic
  current="$(gcloud secrets versions access latest --secret "$id" --project "$PROJECT_ID" 2>/dev/null || true)"
  if [ "$current" = "$value" ]; then
    echo "unchanged $id"
  else
    printf '%s' "$value" | gcloud secrets versions add "$id" --project "$PROJECT_ID" --data-file=- >/dev/null
    echo "updated $id"
  fi
done
