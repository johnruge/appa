-- Jobs found on a board's first read take the board's own posted date as their drop time
-- (docs/board-spec.md, "Dropped, reposted and closed"). Jobs with no posted date stay undated.
UPDATE jobs SET dropped_at = posted_at WHERE dropped_at IS NULL AND posted_at IS NOT NULL;
