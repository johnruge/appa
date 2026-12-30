-- appa keeps jobs in the U.S. for people starting out (appa/tags/scope.py). Run by appa_owner.

-- Postings a read found and left out: too senior, or not in the U.S. The next read of their board skips them
-- without saving, tagging or opening them again, unless the listing changes or the rules do.
CREATE TABLE passed_over (
  key            text PRIMARY KEY,        -- the same key the job would have in jobs
  source_id      bigint NOT NULL REFERENCES sources ON DELETE CASCADE,  -- whose listing was judged
  digest         text NOT NULL DEFAULT '', -- of that listing; '' until the next read fills it in
  rules          int NOT NULL,            -- appa.tags.scope.VERSION when it was judged
  why            text NOT NULL CHECK (why IN ('level', 'abroad', 'unknown')),
  first_seen_at  timestamptz NOT NULL,
  seen_at        timestamptz NOT NULL     -- a read listed it (moved forward about weekly)
);
CREATE INDEX passed_over_seen ON passed_over (seen_at);
CREATE INDEX passed_over_source ON passed_over (source_id);
GRANT SELECT, INSERT, UPDATE, DELETE ON passed_over TO appa_poller;
GRANT DELETE ON jobs TO appa_poller;
-- Deleting a job clears repost_of on its reposts: without this index each delete reads the whole table.
CREATE INDEX jobs_repost_of ON jobs (repost_of) WHERE repost_of IS NOT NULL;

-- What a job's own page says beside the text (its country, all its places): many boards leave these out of the
-- list. Private, like job_text.
CREATE TABLE job_pages (
  job_id    bigint PRIMARY KEY REFERENCES jobs ON DELETE CASCADE,
  hints     jsonb NOT NULL DEFAULT '{}',
  location  text NOT NULL DEFAULT '',
  read_at   timestamptz NOT NULL
);
GRANT SELECT, INSERT, UPDATE ON job_pages TO appa_poller;

-- Is the job's country settled? 'ask': it looks like the U.S. and is shown, but its page will be asked.
-- 'hold': it isn't clear, so it stays hidden until its page answers.
ALTER TABLE jobs ADD COLUMN country_check text NOT NULL DEFAULT 'ok' CHECK (country_check IN ('ok', 'ask', 'hold'));
DROP INDEX jobs_describe;
CREATE INDEX jobs_describe ON jobs (public DESC, first_seen_at DESC)
  WHERE (NOT has_text OR country_check <> 'ok') AND closed_at IS NULL;

ALTER TABLE job_sightings ADD COLUMN digest text NOT NULL DEFAULT '';  -- of the listing, as in passed_over
-- How many of the board's jobs are in the U.S. and abroad, at its last read.
ALTER TABLE sources ADD COLUMN us_jobs int NOT NULL DEFAULT 0, ADD COLUMN abroad_jobs int NOT NULL DEFAULT 0;
