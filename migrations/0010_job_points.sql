-- The main points of each posting, in its own words (appa/tags/points.py): short quotes, picked by the poller.
-- The website reads these and still can't read job_text.
CREATE TABLE job_points (
  job_id   bigint PRIMARY KEY REFERENCES jobs ON DELETE CASCADE,
  duties   text[] NOT NULL,
  asks     text[] NOT NULL,
  hash     text NOT NULL,     -- job_text.hash of the text they came from
  version  int NOT NULL       -- points.VERSION of the rules that picked them
);
GRANT SELECT, INSERT, UPDATE ON job_points TO appa_poller;
GRANT SELECT ON job_points TO appa_web;
