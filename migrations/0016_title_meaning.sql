-- The language model's 256 numbers for a job's title alone, beside the ones for its posting (vec). They say what kind of
-- job it is, where the posting's also hold the industry, the tools and the benefits. NULL until the poller has read it.
ALTER TABLE job_match ADD COLUMN title_vec bytea CHECK (octet_length(title_vec) = 256);
ALTER TABLE job_match ALTER COLUMN title_vec SET STORAGE EXTERNAL;
CREATE INDEX job_match_title_unread ON job_match (job_id DESC) WHERE title_vec IS NULL;
