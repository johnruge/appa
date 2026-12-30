-- How many other points a posting's sections have, so a job's page can say that the posting goes on.
-- Filled as points version 2 picks every posting's points again.
ALTER TABLE job_points ADD COLUMN more int NOT NULL DEFAULT 0;
