-- What the poller needs beyond 0001:
--   ats_job_id      the posting's ID on its ATS when the link doesn't carry it. Some feeds' describe()
--                   (SmartRecruiters, others) need it to fetch the posting text later.
--   describe_tries  how many times fetching the posting text failed, so a broken page isn't retried forever
--   describe_after  when to try fetching the text again (backoff)
ALTER TABLE jobs
  ADD COLUMN ats_job_id     text,
  ADD COLUMN describe_tries int NOT NULL DEFAULT 0,
  ADD COLUMN describe_after timestamptz;

-- The describe queue: open jobs with no text yet, public ones and new ones first.
CREATE INDEX jobs_describe ON jobs (public DESC, first_seen_at DESC) WHERE NOT has_text AND closed_at IS NULL;
