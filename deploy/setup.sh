#!/bin/sh
# Writes .env with random passwords (once). Readable only by you. Never commit it.
set -eu
cd "$(dirname "$0")/.."
if [ -e .env ] && grep -q '^WEB_DB_PASSWORD=.' .env; then
  echo ".env already has passwords; leaving it alone"
  exit 0
fi
umask 077
# If this stops half way, don't leave passwords in a file git doesn't ignore.
trap 'rm -f .env.new' EXIT
# Each password is made first, so a failure stops here instead of writing an empty one.
pw() {
  v=$(openssl rand -hex 32) || v=""
  [ "${#v}" -eq 64 ] || { echo "couldn't make a random password (is openssl installed?)" >&2; exit 1; }
  printf '%s' "$v"
}
postgres_pw=$(pw)
owner_pw=$(pw)
poller_pw=$(pw)
web_pw=$(pw)
{
  if [ -e .env ]; then cat .env; fi
  echo "POSTGRES_PASSWORD=$postgres_pw"
  echo "OWNER_DB_PASSWORD=$owner_pw"
  echo "POLLER_DB_PASSWORD=$poller_pw"
  echo "WEB_DB_PASSWORD=$web_pw"
} > .env.new
mv .env.new .env
grep -q '^CRAWLER_CONTACT=.' .env || echo "now set CRAWLER_CONTACT in .env (see .env.example)"
echo "wrote passwords to .env"
