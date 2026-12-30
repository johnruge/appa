# appa

A job board for new grads and entry-level people in the U.S. It reads company boards on Greenhouse,
Lever, Ashby, Workday, Oracle and 30 more ATSs, plus USAJobs and others, keeps the U.S. jobs someone
starting out can apply to, in every field, and shows what dropped today or in the last few days. A job
that is only mid-level or senior, or only in another country, is never saved. Rules read from the posting tag
every job:

- **Level:** new grad, entry, intern, unconfirmed (no level words at all), or mixed (an entry title that
  asks for 3+ years)
- **Years asked**, **visa sponsorship** (yes / no / not stated), **citizenship** and **clearance**
  (required / not mentioned), **workplace**, **place**, **pay**, **job type**, **field** (software,
  nursing, sales, finance...), **deadline**, **start date**, **start immediately**

No login to browse. Search forgives typos and short forms: "foward deployed enginer" and "FDE" both
find Forward Deployed Engineer. Every job links to the employer's own page. Tags come from written
rules, never from AI: a tag is set only when the posting says it plainly, and each comes with the
sentence it was read from.

**Résumé matching** puts the jobs that fit someone first. The file is read in their browser; its text,
without what looks like the name, contact details, schools and dates, is compared with every open job's
title and words, and by a small language model that runs on the same server (23 MB, one CPU core, no outside
API). The server doesn't store it. How it was chosen and tested: [docs/matching.md](docs/matching.md).

What each tag means, and how the parts fit: [docs/board-spec.md](docs/board-spec.md). Every source and
whether its jobs may be shown: [docs/JOB-SOURCES.md](docs/JOB-SOURCES.md).

```
job boards ──► poller ──► Postgres ◄── API ◄── Caddy ◄── people and agents
               reads, tags,           (reads only)  (the only public door)
               closes jobs
```

## Run it on this Mac

You need Python 3.11+, Node 20.18+ and Homebrew's `postgresql@17`.

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
scripts/dev-db.sh                 # a local Postgres on a unix socket only (no network port)
.venv/bin/appa migrate
.venv/bin/appa seed data/appa.sqlite   # boards to read (the sqlite file is optional)
.venv/bin/appa model              # the small model for résumé matching (without it, words alone are used)
CRAWLER_CONTACT=https://… .venv/bin/appa poll --once --limit 50
.venv/bin/appa serve              # the API on 127.0.0.1:8000
npm --prefix web ci && npm --prefix web run dev   # the page on 127.0.0.1:5173
```

`CRAWLER_CONTACT` goes in the poller's User-Agent so a site can reach whoever runs it: a project
contact page or address, never a personal email. A source's first read fills the board with what's
already open from the last 90 days (`POLL_MAX_AGE_DAYS`; a job whose posting gives an older date is never
saved); from then on, new jobs show up as "dropped".

To start the board afresh (sources are kept, each read again as if new): stop the poller, then
`.venv/bin/appa reset-jobs --yes`.

## Run it the way it will be deployed

```bash
deploy/setup.sh          # writes .env with random passwords (never commit it)
echo "CRAWLER_CONTACT=https://…" >> .env
docker compose up --build
```

Then open http://localhost:8080. Only Caddy has a port, and only on this computer. To put it on a public
server with HTTPS, backups and monitoring, follow [deploy/DEPLOY.md](deploy/DEPLOY.md). Postgres sits on a
network with no route in or out, and each program connects as its own limited role: `appa_poller`
writes jobs, `appa_web` reads them and never sees posting text.

## Work on it

```bash
.venv/bin/pytest          # offline: fake sources, a throwaway schema in the local test database
.venv/bin/ruff check appa tests && .venv/bin/ruff format --check appa tests
npm --prefix web run typecheck && npm --prefix web test
```

Tag accuracy is a test: `tests/tags/fixtures/labeled.jsonl` holds 540 postings labeled by hand, and
`.venv/bin/python tests/tags/tagscore.py test` prints precision and recall per tag.

| Path | What |
|---|---|
| `appa/feeds` | Every source (`lists/`, `boards/`), each with its `public_use`; `discover.py` finds more boards |
| `appa/tags` | The tag rules, and which jobs the board keeps (`scope.py`) |
| `appa/search` | Title search: aliases, typo correction, filters |
| `appa/match` | Résumé matching: words, the small model, and how they add up |
| `appa/poller` | Reading sources on their own clocks, politely; dropped, reposted and closed jobs |
| `appa/web` | The API and its door: public-route list, rate limits, error hiding |
| `appa/store`, `migrations` | Connections and tables |
| `web/` | The page (React, Vite) |
| `appa/sources` | Guarded HTTP (public hosts only), reading pages with hidden text removed |

## License

MIT. See [LICENSE](LICENSE). City names come from [GeoNames](https://www.geonames.org/) (CC BY 4.0); see
`scripts/build-cities.py`. The matching model is
[mdbr-leaf-ir](https://huggingface.co/MongoDB/mdbr-leaf-ir) by MongoDB (Apache 2.0), used unchanged.
