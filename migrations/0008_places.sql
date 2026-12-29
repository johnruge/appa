-- Every place a job is in, for the location filter: countries ("US"), U.S. states ("US-NY") and cities
-- ("US-NY/New York", "GB/London"). A job listed in several cities is in each. Filled from country and
-- region now; tags version 7 re-reads every location and adds the cities.
ALTER TABLE jobs ADD COLUMN places text[] NOT NULL DEFAULT '{}';
UPDATE jobs SET places = array_remove(ARRAY[country, CASE WHEN region IS NOT NULL THEN country || '-' || region END], NULL)
  WHERE country IS NOT NULL;
CREATE INDEX jobs_places ON jobs USING gin (places) WHERE public AND closed_at IS NULL;
