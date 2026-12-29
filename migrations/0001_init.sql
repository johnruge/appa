-- The job board's tables. Run by appa_owner (never a superuser). Two app roles use them:
--   appa_poller  reads sources, writes jobs and everything about them; no access to accounts
--   appa_web     reads jobs; reads and writes accounts and what people track
-- The extensions below are "trusted", so the owner can create them without superuser.

CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS fuzzystrmatch;

-- Titles are stemmed without a stopword list: "Engineer I" must keep its "I".
CREATE TEXT SEARCH DICTIONARY english_nostop (TEMPLATE = snowball, Language = english);
CREATE TEXT SEARCH CONFIGURATION title_cfg (COPY = simple);
ALTER TEXT SEARCH CONFIGURATION title_cfg
  ALTER MAPPING FOR asciiword, word, numword, asciihword, hword_asciipart, hword_part, hword_numpart
  WITH unaccent, english_nostop;

-- One row per place we read: a company's board on an ATS, or a list source.
CREATE TABLE sources (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  kind          text NOT NULL CHECK (kind IN ('board', 'list')),
  name          text NOT NULL,            -- the ATS ("greenhouse") or the list ("usajobs")
  slug          text NOT NULL DEFAULT '', -- the company's board on that ATS; '' for lists
  company       text NOT NULL DEFAULT '',
  -- May its jobs be shown? Only 'allowed' and 'attribution' are. Unknown sources are never shown.
  public_use    text NOT NULL DEFAULT 'forbidden'
                CHECK (public_use IN ('allowed', 'attribution', 'discovery_only', 'forbidden')),
  -- A board read returns every open job, so a job missing from it has closed. Lists don't.
  complete      boolean NOT NULL,
  enabled       boolean NOT NULL DEFAULT true,
  poll_every    interval NOT NULL DEFAULT '6 hours',
  next_poll_at  timestamptz NOT NULL DEFAULT now(),
  backfilled    boolean NOT NULL DEFAULT false, -- its first good read is done; later jobs are "new"
  last_ok_at    timestamptz,
  last_count    int,
  low_reads     int NOT NULL DEFAULT 0,          -- reads in a row with far fewer jobs than last_count
  failures      int NOT NULL DEFAULT 0,
  last_error    text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (kind, name, slug)
);
CREATE INDEX sources_due ON sources (next_poll_at) WHERE enabled;

-- One row per read of a source, for metrics and debugging. Error class only, never response bodies.
CREATE TABLE poll_runs (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  source_id    bigint NOT NULL REFERENCES sources ON DELETE CASCADE,
  started_at   timestamptz NOT NULL,
  finished_at  timestamptz,
  ok           boolean,
  seen         int, new int, closed int,
  error        text
);
CREATE INDEX poll_runs_recent ON poll_runs (started_at DESC);
CREATE INDEX poll_runs_source ON poll_runs (source_id, started_at DESC);

-- One row per job. Its identity is the job ID in its link (appa/core/jobid.py); two different job IDs
-- never merge, because hiding a real job is worse than showing a duplicate.
CREATE TABLE jobs (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  key            text NOT NULL UNIQUE,
  company        text NOT NULL,
  company_norm   text NOT NULL,
  title          text NOT NULL,
  title_norm     text NOT NULL,
  title_tsv      tsvector GENERATED ALWAYS AS (to_tsvector('title_cfg', title_norm)) STORED,
  location       text NOT NULL DEFAULT '',
  url            text NOT NULL,              -- the employer's own posting or application page
  ats            text NOT NULL DEFAULT 'unknown',
  posted_at      timestamptz,                -- what the ATS says, never after first_seen_at
  first_seen_at  timestamptz NOT NULL DEFAULT now(),
  -- When it "dropped": set once. NULL for jobs found by a source's first read (old, not new).
  dropped_at     timestamptz,
  last_seen_at   timestamptz NOT NULL DEFAULT now(),
  missing_since  timestamptz,                -- a complete read didn't have it
  missing_reads  int NOT NULL DEFAULT 0,
  closed_at      timestamptz,                -- kept as a record, never deleted
  last_checked_at timestamptz,               -- a direct check of the job's own link
  repost_of      bigint REFERENCES jobs ON DELETE SET NULL,
  public         boolean NOT NULL DEFAULT false, -- seen by a source we may show, with an employer link

  -- Tags (appa/tags). Each comes with evidence in job_evidence. 'unknown' means nothing explicit was found.
  level          text NOT NULL DEFAULT 'unconfirmed'
                 CHECK (level IN ('new_grad', 'entry', 'intern', 'mid', 'senior', 'unconfirmed', 'mixed')),
  years_min      smallint,
  years_max      smallint,
  sponsorship    text NOT NULL DEFAULT 'unknown' CHECK (sponsorship IN ('yes', 'no', 'unknown')),
  citizenship    text NOT NULL DEFAULT 'not_mentioned'
                 CHECK (citizenship IN ('required', 'not_mentioned')),
  clearance      text NOT NULL DEFAULT 'not_mentioned'
                 CHECK (clearance IN ('required', 'preferred', 'not_mentioned')),
  workplace      text NOT NULL DEFAULT 'unknown' CHECK (workplace IN ('remote', 'hybrid', 'onsite', 'unknown')),
  country        text,                       -- ISO 3166 alpha-2 when clear
  region         text,                       -- US state code when clear
  job_type       text NOT NULL DEFAULT 'unknown'
                 CHECK (job_type IN ('full_time', 'part_time', 'contract', 'internship', 'temporary', 'unknown')),
  family         text NOT NULL DEFAULT 'other',
  salary_min     int,                        -- yearly, in salary_currency
  salary_max     int,
  salary_currency text,
  deadline       date,
  start_date     text,                       -- as written: "June 2027", "Summer 2027"
  start_immediately boolean NOT NULL DEFAULT false,
  tags_version   int NOT NULL DEFAULT 0,     -- which rules produced the tags; re-run when they change
  has_text       boolean NOT NULL DEFAULT false,
  updated_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX jobs_feed       ON jobs (dropped_at DESC, id DESC) WHERE public AND closed_at IS NULL;
CREATE INDEX jobs_day        ON jobs (dropped_at, id) WHERE public;
CREATE INDEX jobs_level      ON jobs (level, dropped_at DESC) WHERE public AND closed_at IS NULL;
CREATE INDEX jobs_family     ON jobs (family, dropped_at DESC) WHERE public AND closed_at IS NULL;
CREATE INDEX jobs_title_tsv  ON jobs USING gin (title_tsv) WHERE public;
CREATE INDEX jobs_title_trgm ON jobs USING gin (title_norm gin_trgm_ops) WHERE public;
CREATE INDEX jobs_repost     ON jobs (company_norm, title_norm, closed_at) WHERE closed_at IS NOT NULL;
CREATE INDEX jobs_missing    ON jobs (missing_since) WHERE missing_since IS NOT NULL AND closed_at IS NULL;
CREATE INDEX jobs_retag      ON jobs (tags_version);

-- Where each job was seen. A job closes only when every complete source stops listing it.
CREATE TABLE job_sightings (
  job_id         bigint NOT NULL REFERENCES jobs ON DELETE CASCADE,
  source_id      bigint NOT NULL REFERENCES sources ON DELETE CASCADE,
  url            text NOT NULL,
  hints          jsonb NOT NULL DEFAULT '{}',  -- the source's own labels (feeds.HINT_KEYS)
  first_seen_at  timestamptz NOT NULL DEFAULT now(),
  last_seen_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (job_id, source_id)
);
CREATE INDEX sightings_source ON job_sightings (source_id, last_seen_at);

-- The posting's text, kept apart so the jobs table stays small. Private: never served whole.
CREATE TABLE job_text (
  job_id      bigint PRIMARY KEY REFERENCES jobs ON DELETE CASCADE,
  text        text NOT NULL,
  hash        text NOT NULL,
  fetched_at  timestamptz NOT NULL DEFAULT now()
);

-- Why each tag has its value: the rule and a short quote (at most ~25 words) from the posting.
CREATE TABLE job_evidence (
  job_id   bigint NOT NULL REFERENCES jobs ON DELETE CASCADE,
  tag      text NOT NULL,
  value    text NOT NULL,
  rule     text NOT NULL,
  snippet  text NOT NULL DEFAULT '',
  PRIMARY KEY (job_id, tag, rule)
);

-- Every word in live titles and how many titles have it: the dictionary typo correction searches.
CREATE TABLE title_words (word text PRIMARY KEY, ndoc int NOT NULL);
CREATE INDEX title_words_trgm ON title_words USING gin (word gin_trgm_ops);

-- One shared politeness limit per host, for every poller process.
CREATE TABLE fetch_limits (
  host          text PRIMARY KEY,
  next_at       timestamptz NOT NULL DEFAULT now(),
  paused_until  timestamptz NOT NULL DEFAULT '-infinity'
);

GRANT SELECT, INSERT, UPDATE ON sources, poll_runs, jobs, job_sightings, job_text, job_evidence,
  title_words, fetch_limits TO appa_poller;
GRANT DELETE ON job_evidence, title_words TO appa_poller;
GRANT SELECT ON jobs, job_evidence, title_words, sources TO appa_web;
GRANT SELECT ON poll_runs TO appa_web;
