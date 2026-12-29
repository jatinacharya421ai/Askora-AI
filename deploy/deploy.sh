#!/usr/bin/env bash
# Build, migrate, then roll out private services first and the gateway last.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${PROJECT_ID:?}" "${REGION:?}" "${FIREBASE_PROJECT_ID:?}" "${VITE_FIREBASE_API_KEY:?}"
: "${VITE_FIREBASE_AUTH_DOMAIN:?}" "${VITE_FIREBASE_APP_ID:?}"
TAG="${TAG:-$(git rev-parse --short HEAD)}"
registry="${REGION}-docker.pkg.dev/${PROJECT_ID}/askora"

gcloud auth configure-docker "${REGION}-docker.pkg.dev" --quiet
docker build --platform linux/amd64 -t "$registry/platform:$TAG" platform_api
docker build --platform linux/amd64 -t "$registry/agent:$TAG" agent
docker build --platform linux/amd64 -t "$registry/gateway:$TAG" -f deploy/gateway.Dockerfile \
  --build-arg PLATFORM_IMAGE="$registry/platform:$TAG" \
  --build-arg VITE_FIREBASE_API_KEY --build-arg VITE_FIREBASE_AUTH_DOMAIN \
  --build-arg VITE_FIREBASE_PROJECT_ID="$FIREBASE_PROJECT_ID" --build-arg VITE_FIREBASE_APP_ID .
for image in platform agent gateway; do docker push "$registry/$image:$TAG"; done

run() { gcloud run "$@" --project "$PROJECT_ID" --region "$REGION" --quiet; }
run jobs update askora-migrate --image "$registry/platform:$TAG"
run jobs execute askora-migrate --wait
for service in auth chat billing; do
  run services update "askora-$service" --image "$registry/platform:$TAG"
done
run services update askora-agent --image "$registry/agent:$TAG"
run services update askora-gateway --image "$registry/gateway:$TAG"
echo "Released $TAG"
