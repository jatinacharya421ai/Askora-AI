# Cloud image: the gateway also serves the site. Build from the repository root after
# building platform_api, passing its tag as PLATFORM_IMAGE.
ARG PLATFORM_IMAGE
FROM node:24-alpine AS site
WORKDIR /srv/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
ARG VITE_FIREBASE_API_KEY VITE_FIREBASE_AUTH_DOMAIN VITE_FIREBASE_PROJECT_ID VITE_FIREBASE_APP_ID
RUN npm run build

FROM ${PLATFORM_IMAGE}
COPY --from=site /srv/frontend/dist /site
ENV STATIC_DIR=/site
CMD ["gateway"]
