-- What appa has learned about how much each site lets it ask (appa/poller/limits.py).
ALTER TABLE fetch_limits
  ADD COLUMN asked int NOT NULL DEFAULT 0,           -- requests in the hour that began at hour_from
  ADD COLUMN hour_from timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN most int NOT NULL DEFAULT 0,            -- the most it accepted in an hour
  ADD COLUMN allowance int CHECK (allowance > 0),    -- most requests in an hour; NULL: no limit is known
  ADD COLUMN refusals int NOT NULL DEFAULT 0,        -- refusals (429 or 403) without a good hour in between
  ADD COLUMN refused_until timestamptz;              -- when the pause after the last refusal ends
