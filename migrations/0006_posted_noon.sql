-- Boards give a posted day, not a time. Those days were stored at midnight UTC, which is the evening
-- before in New York, so "jobs that dropped on Dec 26" missed them. They now sit at noon UTC.
UPDATE jobs SET dropped_at = dropped_at + interval '12 hours'
 WHERE dropped_at IS NOT NULL AND dropped_at = posted_at
   AND (posted_at AT TIME ZONE 'UTC')::time = '00:00' AND posted_at + interval '12 hours' <= first_seen_at;
UPDATE jobs SET posted_at = posted_at + interval '12 hours'
 WHERE posted_at IS NOT NULL AND (posted_at AT TIME ZONE 'UTC')::time = '00:00'
   AND posted_at + interval '12 hours' <= first_seen_at;
