"""The seeded board for the API tests: inserted as appa_poller, served as appa_web."""

from datetime import UTC, datetime, timedelta

from psycopg import sql

from appa.core.normalize import company as norm_company
from appa.core.normalize import search_text

NOW = datetime.now(UTC)
MARKER = "PRIVATE-POSTING-TEXT-7f3a"  # in every job_text row; must never reach a response
SIGHTING_URL = "https://aggregator.example/should-not-show"

# name: (title, fields). Defaults: public, live, dropped minutes ago.
JOBS = {
    "swe": ("Software Engineer I", {"level": "entry", "sponsorship": "yes", "workplace": "remote", "country": "US",
            "places": ["US"]}),
    "ng": ("New Grad Data Analyst", {"level": "new_grad", "family": "data_ml", "country": "US", "region": "NY",
           "places": ["US", "US-NY", "US-NY/New York"]}),
    "senior": ("Senior Software Engineer", {"level": "senior", "posted_at": NOW - timedelta(hours=30)}),
    "closed": ("Backend Engineer", {"level": "entry", "closed_at": NOW - timedelta(hours=1)}),
    "private": ("Secret Software Engineer", {"level": "entry", "public": False}),
    "old": ("Software Engineer", {"level": "entry", "dropped_at": None}),
    **{f"fill{i}": ("Software Engineer", {"level": "entry", "family": "software"}) for i in range(12)},
}

# Stands in for the migration this role needs to name a job's sources (see the builder's report).
SIGHTINGS_GRANT = "GRANT SELECT (job_id, source_id, first_seen_at, last_seen_at) ON job_sightings TO appa_web"


def _insert(c, table: str, row: dict) -> dict:
    """Insert one row with bound values; returns it with its id."""
    cols = list(row)
    q = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *").format(
        sql.Identifier(table),
        sql.SQL(", ").join(sql.Identifier(k) for k in cols),
        sql.SQL(", ").join(sql.Placeholder() * len(cols)),
    )
    return c.execute(q, [row[k] for k in cols]).fetchone()


def seed(pg) -> dict[str, int]:
    """Insert the board as appa_poller; returns name -> job id (plus the two source ids)."""
    ids: dict[str, int] = {}
    with pg.connect("poller") as c:
        board = _insert(c, "sources", {"kind": "board", "name": "greenhouse", "slug": "acme", "company": "Acme",
                                       "public_use": "allowed", "complete": True})  # fmt: skip
        listing = _insert(c, "sources", {"kind": "list", "name": "aggregator", "public_use": "forbidden",
                                         "complete": False})  # fmt: skip
        ids["source_board"], ids["source_list"] = board["id"], listing["id"]
        for i, (name, (title, f)) in enumerate(JOBS.items()):
            row = {
                "key": f"t:{name}",
                "company": "Acme",
                "company_norm": norm_company("Acme"),
                "title": title,
                "title_norm": search_text(title),
                "url": f"https://boards.greenhouse.io/acme/jobs/{1000 + i}",
                "ats": "greenhouse",
                "public": True,
                "dropped_at": NOW - timedelta(minutes=1 + i),
                "has_text": True,
                **f,
            }
            row["levels"] = [row.get("level", "unconfirmed")]
            job_id = _insert(c, "jobs", row)["id"]
            ids[name] = job_id
            _insert(c, "job_text", {"job_id": job_id, "text": f"{MARKER} {title} full description", "hash": "h"})
            _insert(c, "job_sightings", {"job_id": job_id, "source_id": board["id"], "url": row["url"]})
        _insert(c, "job_sightings", {"job_id": ids["swe"], "source_id": listing["id"], "url": SIGHTING_URL})
        for tag, value, rule, snippet in (
            ("level", "entry", "title_level_1", "Software Engineer I"),
            ("sponsorship", "yes", "sponsors_visa", "We sponsor H-1B visas for this role."),
        ):
            _insert(c, "job_evidence", {"job_id": ids["swe"], "tag": tag, "value": value, "rule": rule,
                                        "snippet": snippet})  # fmt: skip
        hour = timedelta(hours=1)
        _insert(c, "poll_runs", {"source_id": board["id"], "started_at": NOW - 2 * hour,
                                 "finished_at": NOW - hour, "ok": True, "seen": 17})  # fmt: skip
        _insert(c, "poll_runs", {"source_id": listing["id"], "started_at": NOW - hour,
                                 "finished_at": NOW - hour / 2, "ok": False, "error": "timeout"})  # fmt: skip
        c.commit()
    with pg.connect("owner") as c:
        c.execute(SIGHTINGS_GRANT)
        c.commit()
    return ids
