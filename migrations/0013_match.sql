-- What a résumé is compared with (appa/match): one small row per public job, written by the poller. The website reads
-- these and still can't read job_text: neither the hashed words nor the language model's 256 numbers hold the text.
CREATE TABLE job_match (
  job_id      bigint PRIMARY KEY REFERENCES jobs ON DELETE CASCADE,
  kin         bigint NOT NULL,                 -- a company's postings with the same title share it
  terms       bytea NOT NULL,                  -- each word's hash, 4 bytes
  counts      bytea NOT NULL,                  -- how much each word counts, 1 byte (128 added when the title has it)
  vec         bytea CHECK (octet_length(vec) = 256),  -- the model's numbers; NULL until it has read the job
  reads       text NOT NULL,                   -- md5 of what the model reads, so that copies of a posting are read once
  source      text NOT NULL,                   -- md5 of the title, company, text and points it was made from
  version     int NOT NULL,                    -- appa.match.words.VERSION
  changed_at  timestamptz NOT NULL,            -- the website asks for what changed since it last looked
  CHECK (octet_length(terms) = 4 * octet_length(counts))
);
-- Hashes don't compress.
ALTER TABLE job_match ALTER COLUMN terms SET STORAGE EXTERNAL, ALTER COLUMN counts SET STORAGE EXTERNAL,
  ALTER COLUMN vec SET STORAGE EXTERNAL;
CREATE INDEX job_match_changed ON job_match (changed_at, job_id);
CREATE INDEX job_match_reads ON job_match (reads) WHERE vec IS NOT NULL;
CREATE INDEX job_match_unread ON job_match (job_id DESC) WHERE vec IS NULL;
GRANT SELECT, INSERT, UPDATE, DELETE ON job_match TO appa_poller;
GRANT SELECT ON job_match TO appa_web;
