# The job board: what each part does and how they fit

This file is the shared contract: what each tag means, and the interfaces between the parts. If code and
this file disagree, fix one of them on purpose.

## Parts

| Package | Job | Talks to |
|---|---|---|
| `appa/feeds` | Every source: 30 lists, 36 board adapters. Each declares `public_use` | the internet, through `appa/sources/http.py` |
| `appa/tags` | `tag(Posting) -> Tags`: rules only, no model | nothing (pure functions) |
| `appa/search` | Reads a title query, builds the SQL for search and filters | Postgres, as the caller's connection |
| `appa/poller` | Reads every source on its own clock, saves jobs, closes missing ones | feeds, tags, search (word list), Postgres as `appa_poller` |
| `appa/web` | The public API (FastAPI), behind Caddy | search, Postgres as `appa_web` |
| `web/` | The page (React + TypeScript, Vite) | `/api/*` through Caddy only, relative URLs |
| `appa/store` | Connections and migrations | Postgres |

Postgres roles: `appa_owner` runs migrations; `appa_poller` writes jobs and can't see accounts;
`appa_web` reads jobs and never reads `job_text`. Local development uses `scripts/dev-db.sh`: a
Postgres on a unix socket only (no TCP), addresses in `data/dev.env`. Tests use the `pg` fixture in
`tests/conftest.py` (its own schema per test run).

## Which jobs the board keeps

Jobs in the U.S. (and its territories) that someone starting out can apply to, in every field. Any other job is
never saved, and a saved one that turns out not to fit is deleted. `appa/tags/scope.py` holds the rules and
`appa/poller/scoping.py` applies them.

- **Level**: a job stays if its `levels` hold `new_grad`, `entry`, `intern`, `mixed` or `unconfirmed`. One that is only
  `mid` or `senior` doesn't.
- **Country**: the strongest sign decides: the country the source's own field gives, then the location, the title, a
  "Location:" line in the text, what the text takes for granted (a 401(k), pay in pounds), and last where the
  employer's other jobs are. One place in the U.S. is enough. A job that only says "Remote" stays unless something says
  it is abroad. Any other job must show that it is in the U.S.
- **The posting's own page**: many boards list "2 Locations" or "Main Hospital" and give the country only on the
  posting's page. `BoardFeed.detail()` reads it. Until it answers, `jobs.country_check` is `ask` (looks like the
  U.S.) or `hold` (doesn't), and the job is hidden either way; then it is `ok`, or the job is deleted. A page that
  hasn't answered after 4 tries is left alone, and the other signs decide.
- **What was left out** is remembered in `passed_over` (its key, a fingerprint of the listing, why), so the next read
  doesn't tag it or open its page again. It is judged again when its listing or `scope.VERSION` changes, and
  forgotten once no read has listed it for 30 days.

A board's read still returns every open job it has (few boards can be asked for a level), so the poller sees the
others' titles; it doesn't save them or open their pages.

## Tags

A tag is set only when the posting says it explicitly. Otherwise it stays at its default (`unknown`,
`unconfirmed`, `not_mentioned`). **A wrong tag is worse than a missing one.** Every non-default
value records the rule and a short quote.

Trust order: the ATS's structured fields and the source's own labels -> the title -> labelled lines
in the description -> prose.

### Level (one per job)

| Value | When |
|---|---|
| `new_grad` | Aimed at people just out of school: "new grad", "recent graduate", "university/campus graduate", "class of 2026/2027", "graduating in", "early career(s)", "early professional", "fresh grad", "Graduate Software Engineer", "Graduate ... Trainee", "Trader Graduate", a graduate or early-career program for graduates. Or it explicitly asks for 0 years ("0 years", "0-1 years", "no experience required"). A wider range that starts at 0 ("0-2", "0-5 years") is `entry`; "up to N years" above 2 sets no minimum. |
| `entry` | Says "entry level" / "entry-level" / "junior" / "Jr", or the title is rung I/1 (e.g. "Engineer I", "Analyst 1", "Biller I", "Account Manager, Level 1"; not "Supervisor I", "Engineering Manager I" or "Superintendent I", who lead people or projects: the years asked decide), or the minimum required experience is 1 to 2 years. |
| `intern` | Intern, internship, co-op, working student, summer analyst/associate programs for students. |
| `mid` | Minimum required experience is 3 to 5 years, or the title says rung II/III ("Engineer III", "Assembler 2", "Expert III"), mid-level, or "intermediate". Roman rungs count after any word; digit rungs only after a role word or "Level". Not rungs: "Tier I/II", "Phase II", "Title I", "JTAC-I", "I&C", "Site 4", "2nd shift", "4 day week", "(2-4 YOE)". |
| `senior` | Minimum required experience is 6 or more years, or the title says senior, Sr, staff, principal, distinguished, director, VP, head of, chief, lead (as a role: "Partnerships Lead", "Tech Lead"), or level IV+. |
| `mixed` | The title says new grad / entry / junior but the posting requires 3+ years. Shown with both facts. |
| `unconfirmed` | No level words and no required years anywhere. |
| `any` | The years asked run from 0 to senior ("0-10 years"). |

Every job also has `levels`, each level it is open to, and the level filter matches on it: one level for
most jobs; a years range covers each band it spans ("2-4 years" is entry and mid; "0-10 years" is new
grad, entry, mid and senior). Bands: 0 years new grad, 1-2 entry, 3-5 mid, 6+ senior. A job whose levels are only
mid and senior isn't kept (see above), so the filter offers the other five.

- Years: the **minimum required** for the job's main experience requirement. "Preferred", "nice to
  have" and "bonus" years don't count. "3-5 years" -> min 3, max 5. "5+ years" -> min 5. A degree
  ladder ("Bachelor's + 3 years, or Master's + 1 year") uses the Bachelor's path and notes the rest.
  Years of one specific tool inside a broader requirement ("2+ years of Python") count only if it's
  the main experience requirement.
- Title words by family: "Lead Cashier", "Lead Teacher", "Shift Lead", "Staff Nurse", "Store Manager
  Trainee", "Associate" (alone) are not seniority. A lead in retail, teaching, trades, healthcare,
  admin or support, or a shift/crew/store lead, isn't a level. "Associate Director" is senior. "Senior" in "Senior Living" isn't a level.
- When title and years disagree: senior title wins over years; an entry title with 3+ years is `mixed`.

### The other tags

| Tag | Values | When |
|---|---|---|
| `sponsorship` | `yes` / `no` / `unknown` | `yes`: says it sponsors visas (H-1B, "visa sponsorship available"). `no`: says it won't ("unable to sponsor", "must be authorized to work without sponsorship now or in the future", "no visa sponsorship"). Citizenship-only jobs are `citizenship=required`, not `sponsorship=no`, unless sponsorship is also mentioned. |
| `citizenship` | `required` / `not_mentioned` | Must be a U.S. citizen (also "U.S. person" for export control, noted in evidence). Not set for a job located outside the US (a company's "for U.S. offices only" paragraph). |
| `clearance` | `required` / `preferred` / `not_mentioned` | A security clearance (Secret, TS/SCI, public trust, "ability to obtain" counts as required). |
| `workplace` | `remote` / `hybrid` / `onsite` / `unknown` | ATS field, location "Remote", or explicit wording. |
| `country`, `region` | ISO alpha-2, US state code | From the location when it names one country (and one state). |
| `places` | `US`, `US-NY`, `US-NY/New York`, `GB/London` | Every country, U.S. state and city the location lists, so a job in "San Francisco; New York" is in both. The filter offers U.S. states and cities. Places in a country the source's field, title or text contradicts are left out. |
| `job_type` | `full_time` / `part_time` / `contract` / `internship` / `temporary` / `unknown` | ATS field or explicit wording. |
| `family` | see below | The kind of work, from the title (description only to break ties: a plain "Engineering Manager" is software or engineering by what the posting talks about, and `other` until it is read). |
| `salary_min`, `salary_max`, `salary_currency` | yearly numbers | The posted range. Hourly x 2080, monthly x 12. |
| `deadline` | date | An explicit "apply by" / "applications close" date. |
| `start_date` | text as written | "June 2027", "Summer 2027". |
| `start_immediately` | bool | Explicit "start immediately", "immediate start", "ASAP". |

### Job families

`software`, `data_ml`, `it_security`, `hardware`, `engineering` (mechanical, civil, chemical...),
`product`, `design`, `science_research`, `sales`, `marketing`, `customer_support`, `operations`
(including supply chain and logistics), `finance_accounting`, `legal`, `people_hr`, `healthcare`,
`education`, `consulting`, `admin`, `trades_manufacturing`, `retail_hospitality`, `media_writing`,
`other`.

## "Dropped", reposted and closed

The board keeps what went up in the last 90 days (`POLL_MAX_AGE_DAYS`): a posting whose own date is older
is never saved, and a saved job that ages past it stops being counted as seen, so complete reads close it.
Postings with no date are kept.

- `dropped_at` is set once, when we first see a job: the ATS's own posted time if it's within 3 days
  before first seeing it, else first seen. A source's **first** read (or the first after more than
  24 h of failures) is a backfill: those jobs take the board's own posted time, so the board shows the
  last 3 months from its first day, or `dropped_at = NULL` when the board gives no date (browsable,
  outside every window).
  List sources' dates never count.
- Reposted: a new job with the same company, title and location as one closed in the last 30 days
  gets `repost_of`. "Hide reposts" hides those.
- Closed: a board read returns every open job. A job missing from 2 complete reads at least 24 h
  apart is closed (`closed_at`), never deleted. A read with under half the last count closes nothing
  (3 such reads in a row are accepted as the new normal). Jobs only seen on lists, or on sources that
  can't list everything, get a direct check of their own link weekly. A job comes back if seen again.

## Publishing

A job is public only if a source that saw it has `public_use` `allowed` or `attribution`, and its link
is the employer's own page (an ATS or career host, never an aggregator such as LinkedIn, Indeed,
Jobright, Simplify). The page shows facts, short quotes and the link. Descriptions stay private.

And only once appa has read it: its own text is saved (`has_text`) and its country is settled (`country_check` is
`ok`). A job that lacks only this is `waiting`: hidden, first in the describe queue, and public in the same transaction
that settles both. If its text can't be fetched in 4 tries, it stays hidden, and is asked for again once a week or when a
read of its board brings the text.

The short quotes on a job's page are its main points: up to 10 duties and 10 requirements, each at most 60 words
and together at most a third of the posting. The page says how many others the posting has. `appa.tags.points` picks them by rule from the posting's own sections, the
poller saves them in `job_points`, and `appa_web` reads only those. A posting with no clear sections has none.

## Matching a résumé

`POST /api/match` puts the public jobs that fit someone first, under the board's filters. Why it works this way, and
how well: [matching.md](matching.md).

- The page reads the file in the browser, takes out what looks like the name, contact details, schools, places and dates,
  and sends the rest. The file itself is never sent. The server never writes the text to the database, a file or a log. For at most
  5 minutes it keeps, in memory and under a hash, what it worked out from it for the next page of the list: the separate
  words, the model's numbers and the job list.
- Each posting is read once, when its text arrives: its words are counted and the model turns it into 256 numbers, and
  its title into 256 more, all kept in `job_match`. A changed posting is read again, copies of a posting are read once, and the row goes when its job
  closes. Nothing is computed again because the board changed.
- `appa_web` holds the rows in memory and may read only them, not posting text.
- The model runs in the poller and the API on the server's own CPU. Without its files, matching goes by words alone.

## Interfaces

- `appa.core.normalize.search_text(s)`: the one normalizer for titles, at save and at query time.
- `appa.tags.tag(Posting) -> Tags`, `appa.tags.VERSION`.
- `appa.search.refresh_words(conn)`: rebuilds `title_words` (the poller calls it after reads).
- `appa.search.find(conn, Query) -> Page` and `appa.search.read(q: str) -> Reading` (how the
  query was understood).
- `appa.match.board.Board.match(asked, allowed)`: the order; `appa.match.wish`: how a wish is read; `appa.match.model`:
  the small language model.
- API (JSON, no login, rate-limited; GET except `/api/match` and `/mcp`):
  - `/api/jobs` with `q`, `level` (comma list), `window` (`1d`, `3d`, `7d`, `30d`, `90d`, `week`
    and `month` for this week (from Monday) or month so far, `all`, a month `2026-11`, a day
    `2026-12-27` or a range `2026-12-01..2026-12-27`; a past month, day or range includes jobs that
    closed since; the page defaults to `90d`), `sponsorship`, `citizenship`, `clearance`, `workplace`, `place` (comma list of
    U.S. states and cities from `places`: any of them), `region` (a U.S. state code),
    `job_type`, `family`, `salary_min`, `deadline_within` (days), `hide_reposts`, `limit`
    (at most 50), and `cursor` (the last page's `next_cursor`) or `page` (1 to 200, what the site's numbered pages use;
    new jobs shift them, so a program should follow the cursor). Returns `{jobs, next_cursor, reading, total_estimate}`.
  - `/api/jobs/{id}`: one job with its main points (`duties` and `asks`, both possibly empty, and `more_points`, how many others the posting has), its evidence, both dates, sources and when it was last checked, and
    `posting_read`: false for an older job that closed before appa read more than its title (the page then says "Not read
    yet", not "Not stated").
  - `POST /api/match` with `{resume, want}` (12,000 and 200 characters at most, either may be empty) and the same filters
    in the address: at most 300 jobs, best first. Each also has `copies` (the same posting in other places). Places,
    pay and workplace in `want` are passed over, as they have filters, and so is what it says no to ("no sales").
  - `/api/facets` with the same filters: counts per level, family, sponsorship, workplace, job type.
  - `/api/places`: every U.S. state and city with live jobs and its count, most first (reused for 5 minutes).
  - `/api/stats`: jobs live, new today, sources read in the last day, last read time.
  - `/health`.
- `POST /mcp`: three read-only tools for AI agents over the same code and limits. See `docs/mcp.md`.
