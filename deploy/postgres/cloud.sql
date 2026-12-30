-- One-time setup of a hosted PostgreSQL database, before the first migration.
-- Run with psql as the database owner, with the four passwords in the environment.
-- Each service gets its own login; migration 0005 limits three of them to their own schema.
\set ON_ERROR_STOP on
\getenv auth AUTH_DB_PASSWORD
\getenv chat CHAT_DB_PASSWORD
\getenv billing BILLING_DB_PASSWORD
\getenv agent AGENT_DB_PASSWORD
BEGIN;
CREATE ROLE askora_auth LOGIN PASSWORD :'auth';
CREATE ROLE askora_chat LOGIN PASSWORD :'chat';
CREATE ROLE askora_billing LOGIN PASSWORD :'billing';
CREATE ROLE askora_agent LOGIN PASSWORD :'agent';
-- PDF search: the agent owns this schema and creates its table on first use.
CREATE EXTENSION IF NOT EXISTS vector;
GRANT askora_agent TO CURRENT_USER;
CREATE SCHEMA documents AUTHORIZATION askora_agent;
COMMIT;
