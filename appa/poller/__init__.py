"""The poller: reads every source on its own clock, saves jobs, tags them, and closes the ones that are gone.

    sources.py   the sources table: seeding, discovery, public_use from the feeds
    run.py       the loop: pick due sources, read them in parallel, retry, back off, record poll_runs
    limits.py    per-host politeness shared through fetch_limits (gaps, pauses after 429/403 and browser checks)
    save.py      one read -> jobs, sightings, dropped_at, reposts, closing
    tagging.py   visible posting text into job_text, appa.tags into the tag columns and job_evidence
    publish.py   which jobs may be shown (source terms + employer link, never aggregators)
    describe.py  the queue that fetches text for jobs whose source didn't include it
    checks.py    weekly direct checks of jobs no complete source vouches for
    cli.py       `appa seed` and `appa poll`

It connects as appa_poller (POLLER_DATABASE_URL, else DATABASE_URL) and never touches accounts.
"""
