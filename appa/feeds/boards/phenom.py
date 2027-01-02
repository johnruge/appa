"""Phenom People career sites (e.g. careers.mastercard.com, careers.adobe.com, jobs.cvshealth.com), through the
public JSON search the site's own search page calls: POST https://{domain}/widgets with ddoKey "refineSearch".
No login or key; robots.txt (Mastercard's, typical of Phenom) disallows only */apply, */jobcart, */chatbot and
tracking scripts.

A board slug is the career domain, plus its locale path when it has one, joined with ":"
(careers.mastercard.com:us:en, jobs.thermofisher.com:global:en, or just careers.kohls.com). fetch reads the
site's search page once for its tenant code (refNum), locale and company name, then runs one search per
opts.queries (50 rows a page, from += 50 until totalHits), filtered to the United States with opts.us_only (under
every spelling in US_NAMES: HPE says "United States of America", BAE Systems "United States"; if none finds
anything, that query runs unfiltered). The filter matches every place a job is in: HPE's Westford and Bengaluru job
is returned for India too. Listing links are https://{domain}/{cc}/{lang}/job/{jobId}, with the locale path the
search page ends up at: Molson Coors sends every /global/en page to its /us/en home page, job links too. Many
Phenom sites front Workday: the row's applyUrl (without its /apply suffix) goes in hints["links"] so the Workday copy
of the posting can be matched and its board found.

A row's `country` is the first place's only. The other places are plain text that may name their country ("Atlanta,
Georgia, United States of America") or not ("Bengaluru, Karnātaka, 560048"), so each search also asks for the
site's own list of countries and looks for those names in the text. Search rows carry only an AI teaser, so
description is empty; detail() reads the posting page's embedded job record (phApp.ddo.jobDetail) for the full text
and for every place with its country.
"""

from __future__ import annotations

import html
import json
import re
import time
from datetime import date
from urllib.parse import quote, urlparse

from appa.feeds import BoardFeed, Detail, FeedOptions, Listing, register_board
from appa.sources.http import get_text, post_json
from appa.sources.text import html_to_text, mark_hidden

PAGE = 50  # rows per search request
MAX_PAGES = 50  # per query
PAUSE = 1.0  # seconds between requests
MAX_DESC = 100_000
MAX_LOCATION = 500  # what a Listing's location holds
HEADERS = {"Content-Type": "application/json", "Accept": "application/json"}
US_NAMES = ("United States of America", "United States", "USA", "US")  # how sites spell it in the country filter

_DOMAIN = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_CC = re.compile(r"^(?:[a-z]{2}|global)$")
_LANG = re.compile(r"^[a-z]{2}$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_REF = re.compile(r"^[A-Z0-9]{2,30}$")
_LOCALE = re.compile(r"^[a-z]{2}_[a-z]{2,8}$")
_SITE_TYPE = re.compile(r"^[a-z]{1,20}$")
_META = re.compile(r"<meta\b[^>]*>", re.I)
_TYPES = {
    "full time": "full_time",
    "full-time": "full_time",
    "part time": "part_time",
    "part-time": "part_time",
    "intern": "internship",
    "internship": "internship",
    "contract": "contract",
    "contractor": "contract",
    "temporary": "temporary",
    "temp": "temporary",
    "seasonal": "temporary",
}
# "No" isn't reported: HPE says remote "No" on a hybrid job
_REMOTE = {"remote": "yes", "yes": "yes", "hybrid": "hybrid", "onsite": "no", "on-site": "no", "on site": "no"}
_REMOTE_WORD = re.compile(r"\b(?:remote|hybrid|virtual|home)\b", re.I)
_NOT_NAMES = {"www", "careers", "career", "jobs", "job", "apply", "join", "work", "talent", "recruiting"}


def parse_slug(slug: str) -> tuple[str, str]:
    """(domain, locale path like "/us/en" or "") from a "domain[:cc:lang]" slug; ValueError if malformed."""
    parts = (slug or "").split(":")
    domain = parts[0].lower()
    if not _DOMAIN.match(domain) or len(parts) not in (1, 3):
        raise ValueError(f"bad Phenom slug {slug!r}: expected domain or domain:cc:lang")
    if len(parts) == 1:
        return domain, ""
    cc, lang = parts[1].lower(), parts[2].lower()
    if not (_CC.match(cc) and _LANG.match(lang)):
        raise ValueError(f"bad Phenom slug {slug!r}")
    return domain, f"/{quote(cc, safe='')}/{quote(lang, safe='')}"


def _slug(domain: str, prefix: str) -> str:
    """The slug for a domain and locale path."""
    return ":".join([domain, *[p for p in prefix.split("/") if p]])


def _base(domain: str, prefix: str) -> str:
    """The site's origin plus locale path, built only from validated parts."""
    return f"https://{domain}{prefix}"


def _job_url(domain: str, prefix: str, job_id: str) -> str:
    """The human posting page for one job."""
    return f"{_base(domain, prefix)}/job/{quote(job_id, safe='')}"


def _parts(url: str) -> tuple[str, str, list[str]] | None:
    """(domain, locale path, remaining path segments) of a Phenom-style career link, or None."""
    try:
        p = urlparse((url or "").strip())
    except ValueError:
        return None
    if p.scheme not in ("http", "https"):
        return None
    host = (p.hostname or "").lower().rstrip(".")
    if not _DOMAIN.match(host):
        return None
    segs = [s for s in p.path.split("/") if s]
    if len(segs) >= 3 and _CC.match(segs[0].lower()) and _LANG.match(segs[1].lower()):
        return host, f"/{segs[0].lower()}/{segs[1].lower()}", segs[2:]
    return host, "", segs


def _is_job(rest: list[str]) -> bool:
    """True for a job/{id}[/{title}] path whose id looks like a requisition (has a digit)."""
    return len(rest) in (2, 3) and rest[0] == "job" and bool(_ID.match(rest[1])) and any(c.isdigit() for c in rest[1])


def board_of(url: str) -> str | None:
    """The slug of a Phenom career-site link (/{cc}/{lang}/search-results, /{cc}/{lang}/job/{id}/..., /search-results,
    or any job link on a phenompeople.com host), or None for any other link."""
    got = _parts(url)
    if not got:
        return None
    domain, prefix, rest = got
    phenom_host = domain == "phenompeople.com" or domain.endswith(".phenompeople.com")
    if rest == ["search-results"] or ((prefix or phenom_host) and _is_job(rest)):
        return _slug(domain, prefix)
    return None


def _object_after(page: str, marker: str) -> dict:
    """The JSON object a page's script assigns after `marker` (e.g. "phApp.ddo = "), or {}."""
    i = page.find(marker)
    if i < 0:
        return {}
    try:
        obj, _ = json.JSONDecoder().raw_decode(page, i + len(marker))
    except ValueError:
        return {}
    return obj if isinstance(obj, dict) else {}


def _meta(page: str, prop: str) -> str:
    """The content of a <meta property=prop> tag, unescaped, or ""."""
    for tag in _META.findall(page):
        if re.search(rf"""\bproperty\s*=\s*["']{re.escape(prop)}["']""", tag, re.I):
            m = re.search(r"""\bcontent\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag, re.I)
            if m:
                return " ".join(html.unescape(m.group(1) or m.group(2) or "").split())
    return ""


def _company_name(page: str, domain: str) -> str:
    """The company name from og:site_name, else "... at X" in og:title, else from the domain."""
    name = _meta(page, "og:site_name")
    if not name:
        m = re.search(r"\bat\s+(.+)$", _meta(page, "og:title"))
        name = m.group(1).strip() if m else ""
    if name:
        return name[:200]
    labels = [x for x in domain.split(".")[:-1] if x not in _NOT_NAMES]
    return (labels[-1] if labels else domain).replace("-", " ").title()


def _locale_path(url: str) -> str:
    """The locale path a page is under ("/us/en"), or "" when it has none."""
    segs = [s.lower() for s in urlparse(url).path.split("/") if s][:2]
    return f"/{segs[0]}/{segs[1]}" if len(segs) == 2 and _CC.match(segs[0]) and _LANG.match(segs[1]) else ""


def _site(domain: str, prefix: str) -> dict:
    """The tenant's search settings (refNum, locale, country, siteType, company) from its search page, and the locale
    path its pages are really under (`prefix`): a site without the one asked for redirects to another."""
    page, final = get_text(f"{_base(domain, prefix)}/search-results")
    if (urlparse(final).hostname or "").lower().rstrip(".") != domain:
        raise ValueError(f"{domain} redirected to another host; not a Phenom career site")
    cfg = _object_after(page, "phApp = phApp || ")
    ref = str(cfg.get("refNum") or "")
    if not _REF.match(ref):
        m = re.search(r'"refNum":"([A-Z0-9]{2,30})"', page)
        ref = m.group(1) if m else ""
    if not ref:
        raise ValueError(f"{domain} is not a Phenom career site (no refNum)")
    locale, country, site_type = (str(cfg.get(k) or "").lower() for k in ("locale", "country", "siteType"))
    return {
        "refNum": ref,
        "lang": locale if _LOCALE.match(locale) else "en_us",
        "country": country if _CC.match(country) else "us",
        "siteType": site_type if _SITE_TYPE.match(site_type) else "external",
        "company": _company_name(page, domain),
        "prefix": (prefix and _locale_path(final)) or prefix,
    }


def _day(value) -> date | None:
    """A date from Phenom's "2026-10-27T00:00:00.000+0000", or None."""
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _strs(value) -> list[str]:
    """Non-empty strings from a list field (anything else gives [])."""
    return [" ".join(str(x).split()) for x in value if x not in (None, "")] if isinstance(value, list) else []


def _apply_link(row: dict) -> str:
    """The underlying ATS posting link (applyUrl without /apply), when it is a clean https link off this site."""
    url = str(row.get("applyUrl") or "").strip()
    try:
        p = urlparse(url)
    except ValueError:
        return ""
    if p.scheme != "https" or not p.hostname or any(c.isspace() for c in url) or len(url) > 500:
        return ""
    return url[: -len("/apply")] if url.endswith("/apply") else url


def _country_name(name) -> str:
    """A country's name without commas ("Korea, Republic of" -> "Republic of Korea"): in a hint they separate
    countries."""
    first, _, rest = " ".join(str(name or "").split()).partition(",")
    return f"{rest.replace(',', '').strip()} {first.strip()}".strip()


def _country_in(place: str, names: list[str]) -> str:
    """The country a place's text names, out of the site's own country names, or "". The last one wins:
    "Atlanta, Georgia, United States of America" isn't in Georgia."""
    found = [(m.start(), n) for n in names for m in re.finditer(rf"(?:^|, ){re.escape(n)}(?=,|$)", place)]
    return max(found)[1] if found else ""


def _full_place(x: dict) -> str:
    """A place as "City, State, Country", or its shorter text when that says more ("Remote")."""
    short = " ".join(str(x.get("location") or "").split())
    full = ", ".join(b.strip() for b in str(x.get("cityStateCountry") or "").split(",") if b.strip())
    return short if not full or (_REMOTE_WORD.search(short) and not _REMOTE_WORD.search(full)) else full


def _join(places: list[str]) -> str:
    """The places, each once, "; " between them (cut after a whole place)."""
    out = ""
    for x in dict.fromkeys(p for p in places if p):
        joined = f"{out}; {x}" if out else x
        if len(joined) > MAX_LOCATION:
            break
        out = joined
    return out


def _remote(x: dict) -> str:
    """'yes', 'hybrid' or 'no' from the site's workplace field, when it has one."""
    return next((v for k in ("RemoteType", "remote") if (v := _REMOTE.get(str(x.get(k) or "").strip().lower()))), "")


def _type(x: dict) -> str:
    """'Full-Time' -> 'full_time'."""
    kind = str(x.get("type") or "").strip().lower()
    return _TYPES.get(kind, kind.replace(" ", "_"))


def _listing(row: dict, domain: str, prefix: str, company: str, names: list[str], us: str = "") -> Listing | None:
    """A Listing from one search row, or None if it's malformed. `names` are the countries the site lists; `us` is
    its name for the U.S. when the search proved that every row has a place there."""
    if not isinstance(row, dict):
        return None
    job_id, title = str(row.get("jobId") or "").strip(), str(row.get("title") or "")
    if not (_ID.match(job_id) and title.strip()):
        return None
    locs = _strs(row.get("multi_location"))
    countries = [str(row.get("country") or ""), *(_country_in(x, names) for x in locs)]
    if us and not set(countries) & set(US_NAMES):
        countries.append(us)
    countries.sort(key=lambda c: c not in US_NAMES)  # a Listing cuts a long hint, which must not lose the U.S.
    first = " ".join(str(row.get("location") or "").split())
    locs = [_full_place(row) if x == first else x for x in locs] or [_full_place(row)]
    cats = _strs(row.get("multi_category")) or _strs([row.get("category")])
    hints = {
        "category": ", ".join(dict.fromkeys(cats)),
        "country": ", ".join(dict.fromkeys(_country_name(c) for c in countries if c)),
        "remote": _remote(row),
        "employment_type": _type(row),
        "links": _apply_link(row),
    }
    try:
        return Listing(
            company=company,
            title=title,
            url=_job_url(domain, prefix, job_id),
            location=_join(locs),
            posted_at=_day(row.get("postedDate")) or _day(row.get("dateCreated")),
            ats="phenom",
            ats_job_id=job_id,
            source_ref=str(row.get("jobSeqNo") or row.get("reqId") or job_id)[:300],
            hints=hints,
        )
    except ValueError:
        return None


def _search(domain: str, site: dict, query: str, start: int, us: bool) -> dict:
    """One refineSearch page: {"totalHits", "data": {"jobs": [...]}}, or {} if the reply is malformed."""
    body = {
        "lang": site["lang"],
        "deviceType": "desktop",
        "country": site["country"],
        "pageName": "search-results",
        "ddoKey": "refineSearch",
        "sortBy": "Most recent",
        "from": start,
        "size": PAGE,
        "jobs": True,
        "counts": True,
        "keywords": query,
        "global": True,
        "all_fields": ["country"],
        "selected_fields": {"country": list(US_NAMES)} if us else {},
        "refNum": site["refNum"],
        "siteType": site["siteType"],
    }
    data = post_json(f"https://{domain}/widgets", body, headers=HEADERS)
    got = data.get("refineSearch") if isinstance(data, dict) else None
    return got if isinstance(got, dict) else {}


def _country_counts(data: dict) -> dict[str, int]:
    """{country as the site spells it: how many of the query's jobs are there}, from the reply's country filter."""
    aggs = data.get("aggregations")
    for a in aggs if isinstance(aggs, list) else []:
        if isinstance(a, dict) and a.get("field") == "country" and isinstance(a.get("value"), dict):
            return {str(k): v for k, v in a["value"].items() if k and isinstance(v, int) and v > 0}
    return {}


def fetch(slug: str, opts: FeedOptions | None = None) -> list[Listing]:
    """Open postings on one Phenom career site: one search per opts.queries, capped by opts.max_results."""
    opts = opts or FeedOptions()
    domain, prefix = parse_slug(slug)
    site = _site(domain, prefix)
    out: list[Listing] = []
    seen: set[str] = set()
    for query in opts.queries or ("",):
        start, us, last = 0, opts.us_only, None
        for _ in range(MAX_PAGES):
            if len(out) >= opts.max_results:
                return out[: opts.max_results]
            time.sleep(PAUSE)
            res = _search(domain, site, query, start, us)
            total = res.get("totalHits")
            if us and start == 0 and total == 0:  # this tenant spells the country another way
                us = False
                time.sleep(PAUSE)
                res = _search(domain, site, query, start, us)
                total = res.get("totalHits")
            data = res.get("data")
            rows = data.get("jobs") if isinstance(data, dict) else None
            if not rows or not isinstance(rows, list):
                break
            ids = [r.get("jobId") for r in rows if isinstance(r, dict)]
            if ids == last:  # the API repeated the previous page: this query is done
                break
            last = ids
            counts = _country_counts(data)
            # as many U.S. jobs as results: the site applied the filter, so each row has a place in the U.S.
            in_us = next((n for n in US_NAMES if us and counts.get(n) == total), "")
            for row in rows:
                x = _listing(row, domain, site["prefix"], site["company"], list(counts), in_us)
                if x is None or (opts.since and x.posted_at and x.posted_at < opts.since):
                    continue
                if x.ats_job_id not in seen:  # seen spans queries only to dedupe the output
                    seen.add(x.ats_job_id)
                    out.append(x)
            start += len(rows)
            if not isinstance(total, int) or start >= total:
                break
    return out[: opts.max_results]


def detail(listing: Listing) -> Detail:
    """The posting's text and every place with its country, from the job record embedded in its Phenom posting page
    (one request). When a place comes without its country and no other is in the U.S., no country is claimed: the
    page's word replaces the list's, whose filter may have found one there."""
    got = _parts(listing.url)
    if not got or not _is_job(got[2][:2]):
        raise ValueError("not a Phenom posting link")
    domain, prefix, rest = got
    page, _ = get_text(_job_url(domain, prefix, rest[1]))
    found = _object_after(page, "phApp.ddo = ").get("jobDetail")
    data = found.get("data") if isinstance(found, dict) else None
    job = data.get("job") if isinstance(data, dict) else None
    if not isinstance(job, dict):
        return Detail()
    raw = str(job.get("description") or "")
    more = job.get("multi_location")
    places = [{"location": x} if isinstance(x, str) else x for x in (more if isinstance(more, list) else [])]
    places = [x for x in places if isinstance(x, dict)]
    named = [_country_name(x.get("country")) for x in [*places, job]]
    sure = all(named) or len(places) < 2 or set(named) & set(US_NAMES)
    hints = {
        "country": ", ".join(dict.fromkeys(c for c in named if c)) if sure else "",
        "remote": _remote(job),
        "employment_type": _type(job),
    }
    place = _join([_full_place(x) for x in places or [job]])
    return Detail(
        text=mark_hidden(*html_to_text(raw))[:MAX_DESC] if raw else "",
        hints={k: v for k, v in hints.items() if v},
        location="" if place == listing.location else place,
    )


def describe(listing: Listing) -> str:
    """The posting's full text (see detail)."""
    return detail(listing).text


BOARD = register_board(
    BoardFeed(
        ats="phenom",
        fetch=fetch,
        board_of=board_of,
        describe=describe,
        detail=detail,
        example="careers.mastercard.com:us:en",
        public_use="allowed",
        terms="Public use: allowed, "
        "an employer's own board on its ATS: show facts and link to the employer's posting. "
        "Public career-site search (no login or key), the same POST /widgets call the site's search page makes; "
        "robots.txt disallows only */apply, */jobcart, */chatbot and tracking scripts. appa paces 1s per request "
        "and reads at most 50 pages of 50 per query.",
        hosts=(),
    )
)
