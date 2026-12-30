# Deploying appa on one server

Everything runs on one small Linux server with Docker: Caddy (the page and HTTPS), the API, the poller
and Postgres. Nobody logs in, so there is nothing else to run. Expect about an hour the first time.

```
internet ──► Caddy :80/:443 ──► API (python) ──► Postgres
                │ the page (built into Caddy's image)    ▲
                                                         │
job boards ◄── poller ───────────────────────────────────┘
```

Only Caddy has open ports. The API and Postgres sit on internal networks with no route to the internet;
the poller can reach out to job boards but nothing can reach it.

## 1. A server and a name

- **Server:** Ubuntu 24.04, 2 vCPU, 4 GB memory, 40 GB disk (2 GB works with the swap file below). Any
  provider: Hetzner, DigitalOcean, AWS Lightsail or EC2, Google Cloud, Azure.
- **Domain:** point an `A` record (and `AAAA` if the server has IPv6) at the server's address. Do this
  first: Caddy asks Let's Encrypt for a certificate when it starts, and that needs the name to resolve.

## 2. Prepare the server (once)

Log in over SSH with a key, not a password. That's root, or on most cloud images the image's own user
(`ubuntu` on AWS and Ubuntu images) followed by `sudo -i`. Then:

```sh
# a user to run things as, with your SSH key and a password for sudo (keep it in your password manager)
adduser --gecos "" appa
usermod -aG sudo appa
# your key, copied from the user you logged in as (cloud images put a "log in as ubuntu" stub in root's)
KEYS="$(getent passwd "${SUDO_USER:-root}" | cut -d: -f6)/.ssh/authorized_keys"
install -d -m 700 -o appa -g appa /home/appa/.ssh
install -m 600 -o appa -g appa "$KEYS" /home/appa/.ssh/authorized_keys

# only SSH, HTTP and HTTPS reach the server. Many providers also have their own firewall in front of the
# server (Lightsail: the instance's Networking tab; Oracle: the subnet's security list): open 22, 80 and
# 443 (TCP, and 443 UDP) there too.
ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw allow 443/udp && ufw --force enable

# security updates install themselves
apt-get update && apt-get install -y unattended-upgrades git openssl rclone && dpkg-reconfigure -f noninteractive unattended-upgrades

# 2 GB of swap, so a busy minute can't kill Postgres
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab

# Docker, from Docker's own packages, started at boot
curl -fsSL https://get.docker.com | sh
usermod -aG docker appa
systemctl enable --now docker
```

Then turn off root and password logins. Ubuntu reads `/etc/ssh/sshd_config.d/` first and keeps the first
value it finds (cloud images often ship a file there that turns passwords on), so the setting goes in a
file that sorts first:

```sh
printf 'PermitRootLogin no\nPasswordAuthentication no\n' > /etc/ssh/sshd_config.d/00-hardening.conf
systemctl restart ssh
sshd -T | grep -E '^(permitrootlogin|passwordauthentication) '   # both should say "no"
```

Before closing this session, check in a second terminal that `ssh appa@your-server` works and that
`sudo -v` accepts the password. Log in as `appa` from now on.

## 3. Get the code and settings

```sh
git clone https://github.com/johnruge/appa.git && cd appa
deploy/setup.sh            # writes .env with random database passwords (mode 600)
```

Add these to `.env`:

```sh
SITE_ADDRESS=jobs.example.com                 # your domain; Caddy gets its HTTPS certificate
COMPOSE_FILE=compose.yaml:compose.public.yaml # publish ports 80 and 443
CRAWLER_CONTACT=https://github.com/johnruge/appa  # how a job site reaches whoever runs this; never a personal email
```

**Keep a copy of `.env` somewhere safe** (a password manager). The database passwords are set when the
database is first created; a backup can't be restored without them.

## 4. Start it

```sh
docker compose up -d --build
docker compose ps -a       # caddy, web, poller, db running; migrate and seed "Exited (0)"
```

The first build takes a few minutes. On start, `migrate` builds the tables, `seed` adds about 1,000 job
boards and 30 list feeds, and the poller starts reading them: boards every 6 hours, lists every 2. The
first pass fills the board with jobs posted in the last 90 days; give it a few hours. Watch it with
`docker compose logs -f poller`, and open `https://your-domain/`.

## 4b. Cloudflare in front (recommended)

Cloudflare's free plan sits between visitors and the server: it hides the server's address, stops floods
before they reach it, and serves most of the page from its own cache. Do this once step 4 works over HTTPS.

1. **Put the domain's DNS on Cloudflare** (free plan). While setting up, the `A` record is **DNS only**
   (grey cloud), so Caddy can get its certificate directly.
2. **SSL/TLS → Overview:** set the mode to **Full (strict)**. **SSL/TLS → Edge Certificates:** leave
   **Always Use HTTPS** off. Caddy redirects to HTTPS itself, and renews its certificate over plain HTTP
   through Cloudflare.
3. **Tell Caddy Cloudflare's addresses**, so it believes Cloudflare's `CF-Connecting-IP` header (the
   visitor's real address, which the rate limits count by) from Cloudflare and from no one else:

   ```sh
   { curl -fsS https://www.cloudflare.com/ips-v4; echo; curl -fsS https://www.cloudflare.com/ips-v6; echo; } \
     | tr -s '\n' ' ' | sed 's/ $//; s/^/CDN_RANGES="/; s/$/"/' >> .env
   tail -1 .env               # CDN_RANGES="173.245.48.0/20 ... 2c0f:f248::/32"
   docker compose up -d
   ```

   Without this line, every visitor looks like Cloudflare and they all share one rate limit.
4. **Turn the proxy on** (orange cloud) for the `A` record. `https://your-domain/health` should still say
   `{"status":"ok"}`.
5. **Let only Cloudflare reach ports 80 and 443.** In your provider's firewall (not ufw: Docker's published
   ports go around ufw), allow TCP 80 and 443 from Cloudflare's addresses only (the same list), and
   SSH from anywhere or from your own address. Now nobody can skip Cloudflare by finding the server.

Cloudflare's list changes rarely; check https://www.cloudflare.com/ips/ a couple of times a year and update
both `.env` and the firewall. Under a flood, **Security → Settings → Under Attack mode** makes every
visitor pass a quick browser check first.

## 5. Backups (do this the same day)

`deploy/backup.sh` writes a compressed dump to `backups/` and keeps 14 days. Make the first one by hand
(it creates `backups/`, and shows the setup works), then run it nightly:

```sh
deploy/backup.sh
crontab -e
# add this line:
15 3 * * * cd /home/appa/appa && deploy/backup.sh >> backups/backup.log 2>&1
```

Copies on the same server don't survive losing the server. For an off-site copy, set up an rclone remote
(`rclone config`; Cloudflare R2 and Backblaze B2 have free tiers, S3 works too), check it with
`BACKUP_REMOTE=r2:appa-backups deploy/backup.sh`, then use this cron line instead:

```sh
15 3 * * * cd /home/appa/appa && BACKUP_REMOTE=r2:appa-backups deploy/backup.sh >> backups/backup.log 2>&1
```

Many providers also sell whole-server snapshots for about 20% of the server's price.

To put a dump back: `deploy/restore.sh backups/appa-....dump`. The site and poller are off for the minute or two it takes, and come back even if it fails.

## 6. Know when it breaks

A free uptime checker (UptimeRobot, Better Stack, Healthchecks.io) is enough:

- `https://your-domain/health` should answer `{"status":"ok"}` (the page, the API and the database).
- `https://your-domain/api/stats` should show `sources_read_last_day` above 0. If it drops to 0, the
  poller has stopped reading: look at `docker compose logs --tail 100 poller`.

## Everyday commands

| What | Command |
|---|---|
| Deploy a new version | `git pull && docker compose up -d --build` (migrations run by themselves) |
| See what's running | `docker compose ps` |
| Logs | `docker compose logs -f poller` (or `web`, `caddy`, `db`) |
| Restart one part | `docker compose restart poller` |
| Start the board afresh | `docker compose stop poller && docker compose run --rm --no-deps migrate appa reset-jobs --yes && docker compose start poller` |
| A database shell | `docker compose exec db psql -U postgres -d appa` |
| Free disk from old images | `docker image prune -f` |

## Settings you may want

All go in `.env`, then `docker compose up -d`:

| Setting | Default | What |
|---|---|---|
| `POLL_MAX_AGE_DAYS` | 90 | Jobs posted longer ago are never saved |
| `POLL_WORKERS` | 8 | Parallel reads; 4 is gentler on a 2 GB server |
| `PG_SHARED_BUFFERS` | 256MB | Postgres memory; about a quarter of the server's |
| `PG_EFFECTIVE_CACHE_SIZE` | 1GB | About half to three quarters of the server's memory |
| `CDN_RANGES` | none | Cloudflare's addresses, when the site is behind Cloudflare (step 4b) |
| API keys (`ADZUNA_APP_ID`, ...) | empty | Optional extra sources; see `.env.example` |

## If something goes wrong

- **No HTTPS certificate:** the domain doesn't point at the server yet, or ports 80/443 are closed. Check
  `docker compose logs caddy`. Don't delete the `caddy-data` volume: it holds the certificate, and asking
  for new ones over and over runs into Let's Encrypt's limits. Behind Cloudflare, also check that
  **Always Use HTTPS** is off and the firewall lets Cloudflare's addresses reach port 80.
- **Cloudflare shows error 526:** Caddy has no certificate yet. Set the record to DNS only until
  `https://your-domain/` works, then turn the proxy back on.
- **Every `docker compose` command fails with "set CRAWLER_CONTACT":** add it to `.env`.
- **The board stays empty:** `docker compose logs seed` should say how many boards were added, and
  `docker compose logs poller` shows each read. Reads fail with `no_address` when the server can't reach the
  internet (one board alone: its host name no longer exists).
- **Reads fail with `challenge` or `paused`:** the site shows a browser check, or asked for fewer requests. The
  poller leaves it alone for a while and tries again by itself (docs/JOB-SOURCES.md).
- **"password authentication failed" after re-running setup.sh:** the passwords in `.env` no longer
  match the database. Put back your saved `.env`.
