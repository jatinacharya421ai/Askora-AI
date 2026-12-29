#!/bin/sh
# Runs once, when the database volume is created. Each service gets its own login;
# migration 0005 then lets it use only its own schema.
set -eu
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -v auth="$AUTH_DB_PASSWORD" -v chat="$CHAT_DB_PASSWORD" -v billing="$BILLING_DB_PASSWORD" <<'SQL'
CREATE ROLE askora_auth LOGIN PASSWORD :'auth';
CREATE ROLE askora_chat LOGIN PASSWORD :'chat';
CREATE ROLE askora_billing LOGIN PASSWORD :'billing';
SQL
