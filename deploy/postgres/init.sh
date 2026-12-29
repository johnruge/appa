#!/bin/sh
# Runs once, when the database volume is first created. Creates ordinary (non-superuser) roles:
#   appa_owner   owns the tables and runs migrations
#   appa_poller  the poller: writes jobs, can't see accounts
#   appa_web     the site: reads jobs, keeps accounts
set -eu
psql -v ON_ERROR_STOP=1 -v owner_pw="$OWNER_DB_PASSWORD" -v poller_pw="$POLLER_DB_PASSWORD" \
     -v web_pw="$WEB_DB_PASSWORD" --username "$POSTGRES_USER" --dbname postgres <<'SQL'
CREATE ROLE appa_owner LOGIN PASSWORD :'owner_pw' CONNECTION LIMIT 5;
CREATE ROLE appa_poller LOGIN PASSWORD :'poller_pw' CONNECTION LIMIT 20;
CREATE ROLE appa_web LOGIN PASSWORD :'web_pw' CONNECTION LIMIT 30;
ALTER ROLE appa_web SET statement_timeout = '3s';
ALTER ROLE appa_poller SET statement_timeout = '60s';
ALTER ROLE appa_owner SET statement_timeout = '10min';
CREATE DATABASE appa OWNER appa_owner;
REVOKE ALL ON DATABASE appa FROM PUBLIC;
GRANT CONNECT ON DATABASE appa TO appa_poller, appa_web;
-- The app roles may connect to appa only, not to the built-in databases.
REVOKE ALL ON DATABASE postgres FROM PUBLIC;
REVOKE ALL ON DATABASE template1 FROM PUBLIC;
\c appa
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO appa_poller, appa_web;
SQL

# A connection left idle inside a transaction holds locks; end it.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<'SQL'
ALTER ROLE appa_web SET idle_in_transaction_session_timeout = '10s';
ALTER ROLE appa_poller SET idle_in_transaction_session_timeout = '5min';
SQL
