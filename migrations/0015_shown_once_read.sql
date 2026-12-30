-- A job is shown only once appa has read its own text and knows its country. Until now it was shown as soon as it was
-- found, and while country_check was 'ask'. Now 'ask' and 'hold' both mean hidden until the job's page answers.

-- Is being unread all that keeps the job hidden? The poller sets it (appa/poller/save.py), and its describe queue takes
-- these jobs first.
ALTER TABLE jobs ADD COLUMN waiting boolean NOT NULL DEFAULT false;

-- For a job on 'hold' this is a guess, put right by the next read of its board. Each job gets a new round of tries:
-- appa had stopped asking for the text of some, which until now left them shown.
UPDATE jobs SET public = false, waiting = true, describe_tries = 0
  WHERE closed_at IS NULL AND (public OR country_check = 'hold') AND (NOT has_text OR country_check <> 'ok');

DROP INDEX jobs_describe;
CREATE INDEX jobs_describe ON jobs (waiting DESC, first_seen_at DESC)
  WHERE (NOT has_text OR country_check <> 'ok') AND closed_at IS NULL;
