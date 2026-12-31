-- What appa has learned about how much each site lets it ask (appa/poller/limits.py).
ALTER TABLE fetch_limits
  ADD COLUMN asked int NOT NULL DEFAULT 0,           -- requests in the hour that began at hour_from
  ADD COLUMN asked_before int NOT NULL DEFAULT 0,    -- requests in the hour before it
  ADD COLUMN hour_from timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN allowance int CHECK (allowance > 0),    -- most requests in an hour; NULL: the site never set a limit
  ADD COLUMN refusals int NOT NULL DEFAULT 0,        -- refusals (429 or 403) in a row
  ADD COLUMN refused_until timestamptz;              -- when the pause after the last refusal ends
