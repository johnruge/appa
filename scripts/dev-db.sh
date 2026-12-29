#!/usr/bin/env bash
# A local Postgres for development and tests, on this Mac only: it listens on a unix socket in
# data/pgsock and never on a network port. Creates the same roles as deploy/postgres/init.sh, two
# databases (appa for running, appa_test for tests), and writes their addresses to data/dev.env.
#
#   scripts/dev-db.sh          start it (creating it the first time)
#   scripts/dev-db.sh stop
set -euo pipefail
export LC_ALL="${LC_ALL:-en_US.UTF-8}"
cd "$(dirname "$0")/.."
PG_BIN="${PG_BIN:-$(brew --prefix postgresql@17 2>/dev/null)/bin}"
DATA="$PWD/data/pg-board"
SOCK="$PWD/data/pgsock"
ENV_FILE="$PWD/data/dev.env"

if [[ "${1:-}" == "stop" ]]; then
  "$PG_BIN/pg_ctl" -D "$DATA" stop -m fast
  exit 0
fi

umask 077
mkdir -p "$SOCK"
if [[ ! -d "$DATA" ]]; then
  pw() { openssl rand -hex 24; }
  SUPER_PW=$(pw); OWNER_PW=$(pw); POLLER_PW=$(pw); WEB_PW=$(pw)
  "$PG_BIN/initdb" -D "$DATA" -U postgres --auth=scram-sha-256 --pwfile=<(echo "$SUPER_PW") >/dev/null
  cat >>"$DATA/postgresql.conf" <<CONF
listen_addresses = ''
unix_socket_directories = '$SOCK'
CONF
  "$PG_BIN/pg_ctl" -D "$DATA" -l "$DATA/server.log" start >/dev/null
  export PGPASSWORD="$SUPER_PW"
  for db in appa appa_test; do
    "$PG_BIN/psql" -q -v ON_ERROR_STOP=1 -h "$SOCK" -U postgres -d postgres \
      -v owner_pw="$OWNER_PW" -v poller_pw="$POLLER_PW" -v web_pw="$WEB_PW" -v db="$db" <<'SQL'
SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'appa_owner') AS fresh \gset
\if :fresh
CREATE ROLE appa_owner LOGIN PASSWORD :'owner_pw' CONNECTION LIMIT 5;
CREATE ROLE appa_poller LOGIN PASSWORD :'poller_pw' CONNECTION LIMIT 20;
CREATE ROLE appa_web LOGIN PASSWORD :'web_pw' CONNECTION LIMIT 30;
ALTER ROLE appa_web SET statement_timeout = '3s';
ALTER ROLE appa_poller SET statement_timeout = '60s';
ALTER ROLE appa_owner SET statement_timeout = '10min';
ALTER ROLE appa_web SET idle_in_transaction_session_timeout = '10s';
ALTER ROLE appa_poller SET idle_in_transaction_session_timeout = '5min';
\endif
CREATE DATABASE :"db" OWNER appa_owner;
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO appa_poller, appa_web;
\c :"db"
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO appa_poller, appa_web;
SQL
  done
  unset PGPASSWORD
  enc() { python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1],safe=""))' "$1"; }
  S=$(enc "$SOCK")
  cat >"$ENV_FILE" <<ENV
# Local development databases (scripts/dev-db.sh). Gitignored, never commit.
DATABASE_URL=postgresql://appa_web:$WEB_PW@/appa?host=$S
POLLER_DATABASE_URL=postgresql://appa_poller:$POLLER_PW@/appa?host=$S
MIGRATE_DATABASE_URL=postgresql://appa_owner:$OWNER_PW@/appa?host=$S
TEST_WEB_DATABASE_URL=postgresql://appa_web:$WEB_PW@/appa_test?host=$S
TEST_POLLER_DATABASE_URL=postgresql://appa_poller:$POLLER_PW@/appa_test?host=$S
TEST_MIGRATE_DATABASE_URL=postgresql://appa_owner:$OWNER_PW@/appa_test?host=$S
ENV
  echo "created the local databases; addresses are in data/dev.env"
else
  "$PG_BIN/pg_ctl" -D "$DATA" status >/dev/null 2>&1 || "$PG_BIN/pg_ctl" -D "$DATA" -l "$DATA/server.log" start >/dev/null
  echo "local Postgres is running (socket only, data/pgsock)"
fi
