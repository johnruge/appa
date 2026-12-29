"""A quick search benchmark (not a test): 200k synthetic jobs in a throwaway schema of the local test
database, then p50/p95 latency of find() and facets() as appa_web. The schema is dropped at the end.

    .venv/bin/python tests/search/bench.py [rows] [runs]
"""

from __future__ import annotations

import os
import secrets
import statistics
import sys
import time
from urllib.parse import quote

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from appa.env import load_dev
from appa.search import Query, facets, find, refresh_words
from appa.store import migrate

QUERIES = [
    {},
    {"levels": "entry,new_grad"},
    {"q": "software engineer"},
    {"q": "software engineer", "levels": "entry", "workplace": "remote", "window": "3d"},
    {"q": "fde"},
    {"q": "foward deployed enginer"},
    {"q": "new grad data analyst", "sponsorship": "yes"},
    {"q": "registered nurse", "region": "NY"},
    {"q": "acct", "window": "7d"},
    {"q": "machine learning", "salary_min": 120000},
    {"window": "1d", "family": "software"},
    {"q": "zzqx blorf"},
]

# Titles are made of these pieces; title_norm is just lower(title) because they are already clean.
LEADS = ["", "", "", "Senior ", "Junior ", "Staff ", "Associate ", "Lead ", "Principal "]
ROLES = [
    "Software Engineer", "Software Development Engineer", "Forward Deployed Engineer", "Data Analyst",
    "Data Scientist", "Machine Learning Engineer", "Registered Nurse", "Staff Accountant", "Product Manager",
    "Project Manager", "Solutions Engineer", "Sales Development Representative", "Mechanical Engineer",
    "Operations Associate", "Financial Analyst", "Barista", "Math Teacher", "Site Reliability Engineer",
    "Full Stack Developer", "Customer Success Manager", "Electrical Engineer", "HR Coordinator",
]  # fmt: skip
TAILS = ["", "", " I", " II", " New Grad", " Intern", " Backend", " Platform", " ICU", " Payments"]


def _url(env: str, schema: str) -> str:
    """A connection string pointed at the bench schema."""
    return f"{os.environ[env]}&options={quote(f'-csearch_path={schema},public', safe='')}"


def main(rows: int = 200_000, runs: int = 30) -> None:
    """Build the data, time each query, print p50/p95, drop the schema."""
    load_dev()
    schema = f"bench_{secrets.token_hex(4)}"
    ident = sql.Identifier(schema)
    with psycopg.connect(os.environ["TEST_MIGRATE_DATABASE_URL"], autocommit=True) as c:
        c.execute(sql.SQL("CREATE SCHEMA {}").format(ident))
        c.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO appa_poller, appa_web").format(ident))
    try:
        os.environ["_APPA_BENCH_OWNER"] = _url("TEST_MIGRATE_DATABASE_URL", schema)
        migrate.run("_APPA_BENCH_OWNER")
        t = time.perf_counter()
        with psycopg.connect(_url("TEST_POLLER_DATABASE_URL", schema), row_factory=dict_row) as c:
            c.execute("SET statement_timeout = 0")
            c.execute(
                """
                INSERT INTO jobs (key, company, company_norm, title, title_norm, url, public, dropped_at, closed_at,
                  level, sponsorship, workplace, job_type, family, region, salary_min, salary_max)
                SELECT 'b:' || g, 'Co ' || (g %% 5000), 'co' || (g %% 5000), t, lower(t), 'https://x.example/' || g,
                  g %% 10 <> 0,
                  CASE WHEN g %% 20 = 0 THEN NULL ELSE now() - (random() * interval '60 days') END,
                  CASE WHEN g %% 7 = 0 THEN now() - (random() * interval '5 days') END,
                  (ARRAY['new_grad','entry','intern','mid','senior','unconfirmed','mixed'])[1 + g %% 7],
                  (ARRAY['yes','no','unknown','unknown'])[1 + g %% 4],
                  (ARRAY['remote','hybrid','onsite','unknown'])[1 + g %% 4],
                  (ARRAY['full_time','part_time','contract','internship','unknown'])[1 + g %% 5],
                  (ARRAY['software','data_ml','healthcare','finance_accounting','sales','other'])[1 + g %% 6],
                  (ARRAY['NY','CA','TX','WA'])[1 + g %% 4],
                  CASE WHEN g %% 3 = 0 THEN 60000 + (g %% 100) * 1500 END,
                  CASE WHEN g %% 3 = 0 THEN 90000 + (g %% 100) * 1500 END
                FROM (
                  SELECT g, trim((%s::text[])[1 + (g * 7) %% %s] || (%s::text[])[1 + (g * 13) %% %s]
                                 || (%s::text[])[1 + (g * 3) %% %s]) AS t
                  FROM generate_series(1, %s) g
                ) x
                """,
                (LEADS, len(LEADS), ROLES, len(ROLES), TAILS, len(TAILS), rows),
            )
            words = refresh_words(c)
            c.commit()
        with psycopg.connect(os.environ["_APPA_BENCH_OWNER"], autocommit=True) as c:
            c.execute("ANALYZE jobs; ANALYZE title_words")
        print(f"{rows} rows, {words} title words, loaded in {time.perf_counter() - t:.1f}s")

        with psycopg.connect(_url("TEST_WEB_DATABASE_URL", schema), row_factory=dict_row) as c:
            print(f"{'query':70} {'find p50':>9} {'p95':>7} {'facets p50':>11} {'p95':>7}  hits")
            for kw in QUERIES:
                f_times, c_times = [], []
                for _ in range(runs):
                    s = time.perf_counter()
                    page = find(c, Query(**kw))
                    f_times.append((time.perf_counter() - s) * 1000)
                    s = time.perf_counter()
                    facets(c, Query(**kw))
                    c_times.append((time.perf_counter() - s) * 1000)
                c.rollback()
                label = ", ".join(f"{k}={v}" for k, v in kw.items()) or "(browse)"
                note = " fuzzy" if page.reading.fuzzy else ""
                print(
                    f"{label[:70]:70} {_p(f_times, 50):8.1f}ms {_p(f_times, 95):6.1f}ms"
                    f" {_p(c_times, 50):10.1f}ms {_p(c_times, 95):6.1f}ms  {page.total_estimate}{note}"
                )
    finally:
        with psycopg.connect(os.environ["TEST_MIGRATE_DATABASE_URL"], autocommit=True) as c:
            c.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(ident))


def _p(values: list[float], pct: int) -> float:
    """The pct-th percentile of values."""
    return statistics.quantiles(values, n=100, method="inclusive")[pct - 1]


if __name__ == "__main__":
    main(*(int(a) for a in sys.argv[1:3]))
