-- One row per scheduled job: when it last ran, succeeded and failed, so a silent outage shows up
-- in Settings instead of going unnoticed for days.
CREATE TABLE job_run (
  job TEXT PRIMARY KEY,
  last_started_at TIMESTAMPTZ,
  last_success_at TIMESTAMPTZ,
  last_failure_at TIMESTAMPTZ,
  last_error TEXT CHECK (char_length(last_error) <= 500),
  last_duration_ms INTEGER
);

-- API only, like 012's system tables (guarded: plain Postgres has no anon / authenticated)
ALTER TABLE job_run ENABLE ROW LEVEL SECURITY;
DO $$ DECLARE r TEXT; BEGIN
  FOR r IN SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated') LOOP
    EXECUTE format('REVOKE ALL ON job_run FROM %I', r);
  END LOOP;
END $$;
