-- How many times in a row a host answered with a browser check ("enable JavaScript") instead of what was asked.
-- Each one makes the host's pause longer (appa/poller/limits.py); a good answer sets it back to 0.
ALTER TABLE fetch_limits ADD COLUMN challenges int NOT NULL DEFAULT 0;
