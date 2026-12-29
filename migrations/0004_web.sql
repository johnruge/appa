-- The site names where a job was seen. Not the sighting's url or hints, which may be a list's.
GRANT SELECT (job_id, source_id, first_seen_at, last_seen_at) ON job_sightings TO appa_web;
