#!/usr/bin/env bash
# What a daily check needs to know, as plain text: containers, memory, disk, backups, errors, and how the reading of job
# boards goes. Only looks; changes nothing. Run on the server, in the folder with compose.yaml. Prints no secret.
set -uo pipefail
cd "$(dirname "$0")/.."

echo "== version and containers"
git log -1 --format='%h %cI %s'
docker compose ps -a --format '{{.Name}} | {{.Status}}'
for c in web poller caddy db; do
  id=$(docker compose ps -q "$c") && docker inspect "$id" \
    --format "$c restarts={{.RestartCount}} out_of_memory={{.State.OOMKilled}} started={{.State.StartedAt}}"
done

echo "== memory and disk"
docker stats --no-stream --format '{{.Name}} cpu={{.CPUPerc}} memory={{.MemUsage}}'
for c in web poller db; do
  echo "$c moved to disk: $(docker compose exec -T "$c" cat /sys/fs/cgroup/memory.swap.current < /dev/null | awk '{print int($1/1048576)}') MB"
done
free -m | sed -n 1,3p
df -h / | tail -1

echo "== backups (newest three)"
ls -lt backups/*.dump 2>/dev/null | head -3 | awk '{print $5, $6, $7, $8, $9}'

echo "== errors in the logs, last 24 hours"
docker compose logs --since 24h --no-log-prefix web poller caddy 2>&1 | grep -E '^Traceback| ERROR |"status":5[0-9][0-9]|HTTP/1\.1" 5[0-9][0-9]' \
  | sed -E 's/^[0-9-]+ [0-9:,]+ //; s/[0-9]{3,}/N/g' | cut -c1-160 | sort | uniq -c | sort -rn | head -15
echo "servers paused, last 24 hours:"
docker compose logs --since 24h --no-log-prefix poller 2>&1 | grep -E 'pausing' | sed -E 's/^.*limits: //; s/ \([^)]*\)//; s/ for [0-9]+ s$//; s/: pausing it.*//' \
  | sort | uniq -c | sort -rn | head -15

docker compose exec -T db psql -U postgres -d appa -X -q -P pager=off -P footer=off <<'SQL'
SET default_transaction_read_only = on;
SET statement_timeout = '30s';
\echo == jobs on the board
SELECT count(*) FILTER (WHERE public AND closed_at IS NULL) AS shown,
       count(*) FILTER (WHERE waiting AND closed_at IS NULL) AS waiting_to_be_read,
       count(*) FILTER (WHERE waiting AND closed_at IS NULL AND first_seen_at < now() - interval '2 days') AS waiting_2_days,
       count(*) FILTER (WHERE public AND closed_at IS NULL AND company = 'Company not named') AS without_a_company_name,
       count(*) FILTER (WHERE closed_at > now() - interval '1 day') AS closed_last_day FROM jobs;
SELECT count(*) FILTER (WHERE vec IS NULL) AS not_ready_for_matching FROM job_match;
\echo == new jobs by system: the last day, and the average of the six days before
SELECT ats, count(*) FILTER (WHERE first_seen_at > now() - interval '1 day') AS last_day,
       round(count(*) FILTER (WHERE first_seen_at <= now() - interval '1 day') / 6.0) AS usual
FROM jobs WHERE first_seen_at > now() - interval '7 days' GROUP BY ats ORDER BY 2 DESC, 3 DESC LIMIT 25;
\echo == sites that refused us in the last week: how often in a row, what we allow ourselves an hour, and when we ask again
SELECT host, refusals AS in_a_row, coalesce(allowance::text, 'no limit') AS allowance, asked AS asked_this_hour,
       CASE WHEN paused_until > now() THEN to_char(paused_until - now(), 'HH24:MI') ELSE 'now' END AS asks_again_in,
       to_char(refused_until, 'MM-DD HH24:MI') AS last_pause_ended
FROM fetch_limits WHERE refused_until > now() - interval '7 days' ORDER BY refusals DESC, paused_until DESC LIMIT 20;
\echo == sites that show a browser check: how often in a row, and when we ask again
SELECT host, challenges AS in_a_row,
       CASE WHEN paused_until > now() THEN to_char(paused_until - now(), 'HH24:MI') ELSE 'now' END AS asks_again_in
FROM fetch_limits WHERE challenges > 0 ORDER BY challenges DESC, host LIMIT 20;
\echo == boards that were not read well in the last day, by reason
SELECT name AS system, coalesce(last_error, 'none') AS reason, count(*) AS boards, max(failures) AS failures_in_a_row
FROM sources WHERE kind = 'board' AND coalesce(last_ok_at, '-infinity') < now() - interval '1 day' GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 25;
SELECT kind, count(*) AS total, count(*) FILTER (WHERE last_ok_at > now() - interval '1 day') AS read_last_day,
       count(*) FILTER (WHERE NOT enabled) AS set_aside FROM sources GROUP BY kind;
\echo == boards that stopped working in the last week (they were read well before)
SELECT name AS system, slug, company, last_error, last_ok_at::date AS last_good FROM sources
WHERE kind = 'board' AND failures > 0 AND last_ok_at BETWEEN now() - interval '7 days' AND now() - interval '1 day'
ORDER BY last_count DESC NULLS LAST LIMIT 15;
\echo == database size
SELECT pg_size_pretty(pg_database_size('appa')) AS size;
SQL
