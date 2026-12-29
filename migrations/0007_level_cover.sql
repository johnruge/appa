-- Every level a job is open to. Most jobs have one; a years range covers each band it spans
-- ("2-4 years" is entry and mid), and one from entry to senior ("0-10 years") has level 'any'.
ALTER TABLE jobs DROP CONSTRAINT IF EXISTS jobs_level_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_level_check
  CHECK (level IN ('new_grad', 'entry', 'intern', 'mid', 'senior', 'unconfirmed', 'mixed', 'any'));
ALTER TABLE jobs ADD COLUMN levels text[] NOT NULL DEFAULT '{}';
UPDATE jobs SET levels = ARRAY[level];
CREATE INDEX jobs_levels ON jobs USING gin (levels) WHERE public AND closed_at IS NULL;
