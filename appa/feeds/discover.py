"""Find and verify company job boards, and keep them in appa/feeds/seeds/boards.csv.

Run it as `python -m appa.feeds.discover` (see `--help`). It gathers candidate boards from:

- a local SQLite file's `boards` table (columns ats, slug, company only, opened read-only);
- the boards already in the seed file;
- links in public GitHub new-grad lists (every link is run through each adapter's `board_of`);
- YC companies that are hiring (the yc-oss dataset), probed on Ashby, then Greenhouse, then Lever, by
  slug guesses from the company's website and name;
- a short hand-made list of large employers on Workday and other enterprise ATSs.

Each candidate gets one light check against the ATS's public API ("does this board list any jobs?").
Only boards that list at least one job are written. Boards on sources whose `public_use` is
`forbidden` are not probed at all (for example SmartRecruiters, whose API robots.txt disallows crawlers).

Politeness lives in one place, the `Polite` transport that every request goes through: at most one
request per second per host, a hard cap on the total number of requests, and a host that answers 429
is never asked again in that run.
"""

from __future__ import annotations

import argparse
import csv
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx

from appa.feeds import FeedOptions, board_of, boards_registry
from appa.sources import http
from appa.sources.http import get_json, get_text, post_json
from appa.sources.resolve import slug_candidates

log = logging.getLogger(__name__)

SEEDS = Path(__file__).parent / "seeds" / "boards.csv"
YC_HIRING = "https://yc-oss.github.io/api/companies/hiring.json"

# Public files that list many postings with their employer links. Only links are read from them.
LIST_FILES = (
    "https://raw.githubusercontent.com/SimplifyJobs/New-Grad-Positions/dev/.github/scripts/listings.json",
    "https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json",
    "https://raw.githubusercontent.com/ApplyGuy/2027-New-Grad-Jobs/main/data/new-grad-jobs.json",
    "https://raw.githubusercontent.com/coconight01/2027-North-America-New-Grad-Jobs/main/data/jobs.json",
    "https://raw.githubusercontent.com/speedyapply/2027-SWE-College-Jobs/main/NEW_GRAD_USA.md",
    "https://raw.githubusercontent.com/speedyapply/2027-AI-College-Jobs/main/NEW_GRAD_USA.md",
    "https://raw.githubusercontent.com/harrycodingnow/new-grad-2027-tracker/main/data/active_jobs.json",
    "https://raw.githubusercontent.com/Tar-ive/ML_Newgrad_2027/main/data/listings.json",
    "https://raw.githubusercontent.com/quant-scraper/Quant-Internships-New-Grad-2027/main/README.md",
    "https://raw.githubusercontent.com/resumax/new-grad-tech-jobs/main/README.md",
    "https://raw.githubusercontent.com/dreamworkhq/New-Grad-Software-Engineer-Jobs/main/data/listings.json",
)

# Large employers outside tech, guessed by hand; a wrong guess costs one request and is dropped.
GUESSES = (
    ("workday", "comcast:wd5:Comcast_Careers", "Comcast"),
    ("workday", "elevancehealth:wd1:ANT", "Elevance Health"),
    ("workday", "novartis:wd3:Novartis_Careers", "Novartis"),
    ("workday", "gilead:wd1:gileadcareers", "Gilead Sciences"),
    ("workday", "modernatx:wd1:M_tx", "Moderna"),
    ("workday", "nasdaq:wd1:Global_External_Site", "Nasdaq"),
    ("workday", "fanniemae:wd1:FannieMaeCareers", "Fannie Mae"),
    ("workday", "dell:wd1:External", "Dell"),
    ("workday", "autodesk:wd1:Ext", "Autodesk"),
    ("workday", "crowdstrike:wd5:crowdstrikecareers", "CrowdStrike"),
    ("workday", "zillow:wd5:Zillow_Group_External", "Zillow"),
    ("workday", "cornell:wd1:CornellCareerPage", "Cornell University"),
    ("workday", "kaiserpermanente:wd5:External", "Kaiser Permanente"),
    ("workday", "providence:wd5:Providence", "Providence"),
    ("workday", "metlife:wd5:External", "MetLife"),
    ("workday", "synchronyfinancial:wd5:careers", "Synchrony"),
    ("workday", "generalmills:wd5:General_Mills_Careers", "General Mills"),
    ("workday", "kellanova:wd5:Kellanova_Careers", "Kellanova"),
    ("workday", "eaton:wd1:eaton_careers", "Eaton"),
    ("workday", "emerson:wd5:Emerson_Careers", "Emerson"),
    ("workday", "netapp:wd1:NetAppExternalSite", "NetApp"),
    ("workday", "mckesson:wd3:External_Careers", "McKesson"),
    ("workday", "aramark:wd1:AramarkCareers", "Aramark"),
    ("workday", "marathonpetroleum:wd1:MPCCareers", "Marathon Petroleum"),
    ("workday", "chevron:wd5:jobs", "Chevron"),
    ("workday", "hhmi:wd1:External", "Howard Hughes Medical Institute"),
    ("workday", "jhu:wd1:JHU_Jobs", "Johns Hopkins University"),
    ("workday", "yale:wd1:Yale", "Yale University"),
    ("workday", "bostonchildrens:wd1:Boston_Childrens", "Boston Children's Hospital"),
    ("workday", "sutterhealth:wd1:Sutter_Health_Careers", "Sutter Health"),
    ("workday", "osfhealthcare:wd5:OSF", "OSF HealthCare"),
    ("workday", "geisinger:wd5:GeisingerExternal", "Geisinger"),
    ("workday", "kpmg:wd1:KPMG_US_Careers", "KPMG"),
    ("workday", "deloitte:wd1:Deloitte_US", "Deloitte"),
    ("workday", "ey:wd3:EY_Careers", "EY"),
    ("workday", "sherwinwilliams:wd1:External", "Sherwin-Williams"),
    ("workday", "bjs:wd1:BJs_Careers", "BJ's Wholesale Club"),
    ("workday", "dollartree:wd5:dollartreeus", "Dollar Tree"),
    ("workday", "ulta:wd5:Ulta", "Ulta Beauty"),
    ("workday", "americanexpress:wd5:AmericanExpress", "American Express"),
)

# Workday site names that are internal, private or invite-only; never public boards.
PRIVATE_SITE = re.compile(
    r"internal|private|recall|employee|referral|conversion|confidential|sourced|sourcer|redeploy|targeted|"
    r"privileged|restricted|empl_ref|equest|handshake|only_",
    re.I,
)
# Board systems whose slugs compare without case.
CASELESS = {"workday", "ashby", "greenhouse", "lever", "lever_eu", "workable", "recruitee"}


@dataclass(frozen=True)
class Board:
    """One company board: the ATS adapter name, its slug and a readable company name."""

    ats: str
    slug: str
    company: str = ""

    @property
    def key(self) -> tuple[str, str]:
        """What makes two boards the same board (case is ignored where the ATS ignores it)."""
        return self.ats, self.slug.lower() if self.ats in CASELESS else self.slug


class Budget(httpx.TransportError):
    """Raised instead of making a request once the run's cap is used up, or the host said 429."""


def site_of(host: str) -> str:
    """The shared service behind a host, for pacing: 'wd5.myworkdayjobs.com' for every tenant on that Workday
    cluster, else the last two labels ('greenhouse.io' for boards-api.greenhouse.io)."""
    labels = host.lower().rstrip(".").split(".")
    return ".".join(labels[-3:] if host.endswith(".myworkdayjobs.com") else labels[-2:])


class Polite(httpx.BaseTransport):
    """An httpx transport that paces each site, caps total requests and stops asking a site after a 429.

    A "site" is what site_of() says: Workday tenants on one cluster, or every subdomain of one ATS vendor,
    share one pace, because they share the servers (and the rate limits)."""

    def __init__(
        self,
        inner: httpx.BaseTransport,
        cap: int = 5000,
        pace: float = 1.0,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], float] | None = None,
    ):
        """Wrap `inner`; `pace` seconds between requests to one host, at most `cap` requests in all."""
        self.inner, self.cap, self.pace = inner, cap, pace
        self.sleep, self.clock = sleep or time.sleep, clock or time.monotonic
        self.count = 0
        self.stopped: set[str] = set()
        self.by_host: dict[str, int] = {}
        self._lock = threading.Lock()
        self._host_locks: dict[str, threading.Lock] = {}
        self._last: dict[str, float] = {}

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Send one request, waiting for the site's turn; Budget if over the cap or the site is stopped."""
        host = site_of(request.url.host)
        with self._lock:
            if host in self.stopped:
                raise Budget(f"{host} answered 429 earlier; not asking again")
            if self.count >= self.cap:
                raise Budget("request cap reached")
            self.count += 1
            self.by_host[host] = self.by_host.get(host, 0) + 1
            host_lock = self._host_locks.setdefault(host, threading.Lock())
        with host_lock:
            wait = self._last.get(host, -1e9) + self.pace - self.clock()
            if wait > 0:
                self.sleep(wait)
            try:
                response = self.inner.handle_request(request)
            finally:
                self._last[host] = self.clock()
        if response.status_code == 429:
            with self._lock:
                self.stopped.add(host)
            log.warning("%s answered 429: no more requests to it this run", host)
        return response

    def close(self) -> None:
        """Kept open on purpose: appa's HTTP module closes its transport after every request."""


# ---- reading candidates ---------------------------------------------------------------------------


def clean(boards: Iterable[Board]) -> list[Board]:
    """Boards with known adapters, private Workday sites dropped and duplicates (incl. case) merged."""
    known = boards_registry()
    out: dict[tuple[str, str], Board] = {}
    for b in boards:
        ats, slug = b.ats.strip(), b.slug.strip()
        if ats not in known or not slug or len(slug) > 300:
            continue
        if ats == "workday" and PRIVATE_SITE.search(slug.rsplit(":", 1)[-1]):
            continue
        b = Board(ats, slug, " ".join(b.company.split())[:200])
        old = out.get(b.key)
        if old is None or (not old.company and b.company):
            out[b.key] = b
    return sorted(out.values(), key=lambda x: (x.ats, x.slug.lower()))


def read_seeds(path: Path = SEEDS) -> list[Board]:
    """The boards in a seed CSV (header ats,slug,company); [] if the file doesn't exist."""
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return [Board(r["ats"], r["slug"], r.get("company") or "") for r in csv.DictReader(f)]


def write_seeds(boards: Iterable[Board], path: Path = SEEDS) -> int:
    """Write boards to a seed CSV, sorted; returns how many."""
    rows = clean(boards)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["ats", "slug", "company"])
        w.writerows([b.ats, b.slug, b.company] for b in rows)
    return len(rows)


def from_sqlite(path: Path) -> list[Board]:
    """Boards from a local appa SQLite file's boards table (only ats, slug, company; read-only)."""
    conn = sqlite3.connect(f"file:{quote(str(path.resolve()))}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT ats, slug, company FROM boards").fetchall()  # fixed query, no input
    finally:
        conn.close()
    return [Board(str(a), str(s), str(c or "")) for a, s, c in rows]


_LINK = re.compile(r"https?://[^\s\"'<>()\[\]|\\`]+")


def boards_in(text: str) -> list[Board]:
    """Every company board that a link in this text points at."""
    out = []
    for url in set(_LINK.findall(text)):
        got = board_of(url.rstrip(".,;"))
        if got:
            out.append(Board(got[0], got[1]))
    return out


def _read_list(url: str, tries: int = 2) -> str | None:
    """A list file's text, trying twice (big files time out now and then); None if it can't be read."""
    for attempt in range(tries):
        try:
            return get_text(url)[0] if url.endswith(".md") else http.get_bytes(url).decode("utf-8", "replace")
        except Budget:
            return None
        except Exception as e:  # one dead list must not stop the rest
            log.warning("list %s unreadable (try %d): %s", url, attempt + 1, type(e).__name__)
    return None


def from_lists(urls: Iterable[str] = LIST_FILES) -> list[Board]:
    """Boards linked from public posting lists (one request per file; a failed file is skipped)."""
    out: list[Board] = []
    for url in urls:
        text = _read_list(url)
        if text is None:
            continue
        found = boards_in(text)
        log.info("%s: %d board links", url, len(found))
        out += found
    return out


@dataclass(frozen=True)
class Company:
    """A company to look for, with slug guesses in the order to try them."""

    name: str
    slugs: tuple[str, ...]


def _domain_label(website: str) -> str:
    """'acme' from 'https://www.acme.com/about', or ''."""
    host = (urlparse(website or "").hostname or "").lower()
    parts = [p for p in host.split(".") if p not in ("www", "")]
    return parts[0] if len(parts) >= 2 else ""


def yc_companies(url: str = YC_HIRING) -> list[Company]:
    """Hiring YC companies from the yc-oss dataset, each with up to three slug guesses."""
    data = get_json(url)
    out = []
    for c in data if isinstance(data, list) else []:
        if not isinstance(c, dict) or not c.get("name"):
            continue
        name = str(c["name"])
        guesses = [_domain_label(str(c.get("website") or "")), str(c.get("slug") or "").replace("-", "")]
        guesses += slug_candidates(name)[:1]
        slugs = tuple(dict.fromkeys(g for g in guesses if re.fullmatch(r"[a-z0-9][a-z0-9-]{2,60}", g or "")))
        if slugs:
            out.append(Company(name, slugs))
    return out


# ---- light checks ---------------------------------------------------------------------------------


def _norm(s: str) -> str:
    """Lower-case letters and digits only, for comparing company names."""
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _greenhouse(slug: str) -> tuple[int, str]:
    """(jobs listed, company name) of a Greenhouse board, from the light listing without content."""
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{quote(slug, safe='')}/jobs")
    jobs = (data.get("jobs") or []) if isinstance(data, dict) else []
    return len(jobs), str((jobs[0] or {}).get("company_name") or "") if jobs else ""


def _ashby(slug: str) -> tuple[int, str]:
    """(listed jobs, '') of an Ashby board."""
    data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{quote(slug, safe='')}")
    jobs = (data.get("jobs") or []) if isinstance(data, dict) else []
    return sum(1 for j in jobs if isinstance(j, dict) and j.get("isListed", True)), ""


def _lever(slug: str, host: str = "api.lever.co") -> tuple[int, str]:
    """(1 if the Lever board lists a job else 0, '') from a one-row page."""
    rows = get_json(f"https://{host}/v0/postings/{quote(slug, safe='')}", {"mode": "json", "limit": "1"})
    return (1 if isinstance(rows, list) and rows else 0), ""


def _workday(slug: str) -> tuple[int, str]:
    """(jobs on the board, readable tenant name) from a one-row Workday search."""
    from appa.feeds.boards import workday

    tenant, wd, site = workday.parse_slug(slug)
    body = {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""}
    data = post_json(f"{workday._api(tenant, wd, site)}/jobs", body, headers=workday.HEADERS)
    rows = (data.get("jobPostings") or []) if isinstance(data, dict) else []
    total = data.get("total") if isinstance(data, dict) else 0
    return (total if isinstance(total, int) and total > 0 else len(rows)), workday._company(tenant)


def _any(ats: str, slug: str) -> tuple[int, str]:
    """(jobs, company) from the ATS adapter's own fetch, asked for one row."""
    rows = boards_registry()[ats].fetch(slug, FeedOptions(queries=("",), max_results=1, us_only=False))
    return len(rows), rows[0].company if rows else ""


CHECKS: dict[str, Callable[[str], tuple[int, str]]] = {
    "greenhouse": _greenhouse,
    "ashby": _ashby,
    "lever": _lever,
    "lever_eu": lambda s: _lever(s, "api.eu.lever.co"),
    "workday": _workday,
}


class Progress:
    """A CSV of every check already made (ats,slug,jobs,company), so a stopped run can resume without
    asking again. Rows are appended and flushed as checks finish."""

    def __init__(self, path: Path):
        """Load earlier results from `path` (if it exists) and open it for appending."""
        self.done: dict[tuple[str, str], tuple[int, str] | None] = {}
        if path.exists():
            with path.open(newline="", encoding="utf-8") as f:
                for row in csv.reader(f):
                    if len(row) == 4 and row[2].lstrip("-").isdigit():
                        n = int(row[2])
                        self.done[(row[0], row[1])] = (n, row[3]) if n >= 0 else None
        self._f = path.open("a", newline="", encoding="utf-8")
        self._w = csv.writer(self._f, lineterminator="\n")
        self._lock = threading.Lock()

    def record(self, board: Board, got: tuple[int, str] | None) -> None:
        """Save one check's result (None, a failed read, is saved as -1)."""
        with self._lock:
            self.done[(board.ats, board.slug)] = got
            self._w.writerow([board.ats, board.slug, got[0] if got else -1, got[1] if got else ""])
            self._f.flush()


PROGRESS: Progress | None = None  # set by main() when --progress is given


def measure(board: Board) -> tuple[int, str] | None:
    """(jobs listed, company name the ATS gives) for a board, or None if it can't be read. With a progress
    file, a board checked in an earlier run is answered from it."""
    if PROGRESS is not None and (board.ats, board.slug) in PROGRESS.done:
        return PROGRESS.done[(board.ats, board.slug)]
    try:
        fn = CHECKS.get(board.ats)
        got = fn(board.slug) if fn else _any(board.ats, board.slug)
    except Budget:
        raise
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 429:  # not an answer about the board: don't remember it
            return None
        got = None
    except Exception as e:  # a dead or odd board is just not verified
        log.debug("%s %s: %s", board.ats, board.slug, type(e).__name__)
        got = None
    if PROGRESS is not None:
        PROGRESS.record(board, got)
    return got


def check(board: Board) -> Board | None:
    """The board (with the best company name) if its API lists at least one job; None otherwise."""
    got = measure(board)
    if not got or got[0] < 1:
        return None
    return Board(board.ats, board.slug, board.company or got[1] or board.slug)


def _host(board: Board) -> str:
    """The site a board's check talks to, so checks to one site run one after another."""
    if board.ats == "workday":
        return board.slug.split(":")[1] if board.slug.count(":") == 2 else board.slug
    return board.ats


def probable(ats: str) -> bool:
    """True if a board system may be probed: it is registered and its public_use isn't 'forbidden'."""
    b = boards_registry().get(ats)
    return b is not None and b.public_use != "forbidden"


def verify(boards: Iterable[Board], workers: int = 24) -> list[Board]:
    """The boards that list jobs, checked in parallel across hosts and one at a time per host."""
    groups: dict[str, list[Board]] = {}
    for b in clean(boards):
        if probable(b.ats):
            groups.setdefault(_host(b), []).append(b)
    found: list[Board] = []
    done = [0]
    lock = threading.Lock()

    def run(group: list[Board]) -> None:
        """Check one host's boards in order; stop the group when the budget is gone."""
        for b in group:
            try:
                ok = check(b)
            except Budget:  # out of requests: later boards may still be answered from the progress file
                continue
            with lock:
                done[0] += 1
                if ok:
                    found.append(ok)
                if done[0] % 250 == 0:
                    log.info("checked %d boards, %d list jobs", done[0], len(found))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(run, sorted(groups.values(), key=len, reverse=True)))
    return found


def _same_company(a: str, b: str) -> bool:
    """True if two company names plausibly name the same company."""
    x, y = _norm(a), _norm(b)
    return bool(x and y) and (x == y or x.startswith(y) or y.startswith(x))


def probe(
    companies: Iterable[Company], order: tuple[str, ...] = ("ashby", "greenhouse"), guesses: int = 1
) -> list[Board]:
    """Look for each company's board on each ATS in `order`, stopping at the first hit.

    ATSs run in turn, so a company found on Ashby is not asked about on Greenhouse. Each ATS tries the first
    `guesses` slug guesses. A Greenhouse hit must carry the same company name (Greenhouse returns it)."""
    todo = list(companies)
    found: list[Board] = []
    for ats in order:
        left = []
        for c in todo:
            hit = None
            for slug in c.slugs[:guesses]:
                try:
                    got = measure(Board(ats, slug, c.name))
                except Budget:  # out of requests: answer what the progress file knows
                    continue
                if got and got[0] > 0 and (ats != "greenhouse" or _same_company(got[1], c.name)):
                    hit = Board(ats, slug, c.name)
                    break
            if hit:
                found.append(hit)
            else:
                left.append(c)
        todo = left
    return found


def _count(boards: Iterable[Board]) -> dict[str, int]:
    """How many boards per ATS."""
    out: dict[str, int] = {}
    for b in boards:
        out[b.ats] = out.get(b.ats, 0) + 1
    return out


def main(argv: list[str] | None = None, transport: httpx.BaseTransport | None = None) -> int:
    """Gather candidates, verify them politely and write the seed file; prints a count per ATS."""
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--sqlite", type=Path, help="an appa SQLite file to read boards from (read-only)")
    p.add_argument("--out", type=Path, default=SEEDS)
    p.add_argument("--max-requests", type=int, default=5000)
    p.add_argument("--no-yc", action="store_true", help="skip probing YC companies")
    p.add_argument("--no-lists", action="store_true", help="skip mining public posting lists")
    p.add_argument("--keep", action="store_true", help="keep existing seed rows even if they fail today")
    p.add_argument("--dry-run", action="store_true", help="count candidates per ATS; check nothing")
    p.add_argument("--progress", type=Path, help="a CSV of checks made so far; a stopped run resumes from it")
    p.add_argument("--only", help="comma-separated ATS names to check (others are kept from the seed file)")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.DEBUG if a.verbose else logging.WARNING)
    polite = Polite(transport or httpx.HTTPTransport(retries=1), cap=a.max_requests)
    http._transport = polite  # every request below goes through the pacing transport
    global PROGRESS
    PROGRESS = Progress(a.progress) if a.progress else None
    old = read_seeds(a.out)
    candidates = list(old) + (from_sqlite(a.sqlite) if a.sqlite else []) + [Board(*g) for g in GUESSES]
    if not a.no_lists:
        candidates += from_lists()
    if a.dry_run:
        for ats, k in sorted(_count(clean(candidates)).items(), key=lambda kv: -kv[1]):
            print(f"  {ats:24} {k}")
        return 0
    known = {slug for _, slug in (b.key for b in clean(candidates))}
    yc_found: list[Board] = []

    def yc() -> None:
        """Probe hiring YC companies whose slugs aren't known yet (runs beside the verification)."""
        try:
            yc_found.extend(probe([c for c in yc_companies() if not any(s in known for s in c.slugs)]))
        except Exception as e:  # the dataset may be down; verification still counts
            log.warning("YC probing stopped: %s", type(e).__name__)

    worker = threading.Thread(target=yc) if not (a.no_yc or a.only) else None
    if worker:
        worker.start()
    only = set(a.only.split(",")) if a.only else None
    verified = verify([b for b in candidates if only is None or b.ats in only])
    if only is not None:  # boards of other ATSs aren't re-checked: keep what the seed file has
        verified += [b for b in old if b.ats not in only]
    if worker:
        worker.join()
    verified += yc_found
    final = verified + (old if a.keep else [])
    n = write_seeds(final, a.out)
    counts = _count(clean(final))
    print(f"{n} boards written to {a.out} ({polite.count} requests; 429 from: {sorted(polite.stopped) or 'none'})")
    for ats, k in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {ats:24} {k}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
