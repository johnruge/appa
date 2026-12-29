-- The test database for CI, the same roles and rights as scripts/dev-db.sh and deploy/postgres/init.sh.
-- Run as the postgres superuser on a throwaway server: psql -v ON_ERROR_STOP=1 -f scripts/ci-db.sql
-- The passwords are for that throwaway server only.
CREATE ROLE appa_owner  LOGIN PASSWORD 'ci_owner'  CONNECTION LIMIT 5;
CREATE ROLE appa_poller LOGIN PASSWORD 'ci_poller' CONNECTION LIMIT 20;
CREATE ROLE appa_web    LOGIN PASSWORD 'ci_web'    CONNECTION LIMIT 30;
ALTER ROLE appa_web    SET statement_timeout = '3s';
ALTER ROLE appa_poller SET statement_timeout = '60s';
ALTER ROLE appa_owner  SET statement_timeout = '10min';
ALTER ROLE appa_web    SET idle_in_transaction_session_timeout = '10s';
ALTER ROLE appa_poller SET idle_in_transaction_session_timeout = '5min';
CREATE DATABASE appa_test OWNER appa_owner ENCODING 'UTF8' TEMPLATE template0;
REVOKE ALL ON DATABASE appa_test FROM PUBLIC;
GRANT CONNECT ON DATABASE appa_test TO appa_poller, appa_web;
\c appa_test
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO appa_poller, appa_web;
