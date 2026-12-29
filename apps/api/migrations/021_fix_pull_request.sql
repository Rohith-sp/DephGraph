-- fix_pull_request: the pull requests DephGraph opened (001-020 are immutable), so the plan can link to
-- them after a reload. One row per (service, package, version): a batch pull request covers several
-- packages with one branch, so the branch cannot be the key, and a newer pull request for the same
-- upgrade replaces the old row. state_at is GitHub's time of the last webhook applied (NULL: none yet).
-- Team data read only by the API: RLS on, no policy, no grant to the Supabase roles.
CREATE TABLE fix_pull_request (
  service_id BIGINT       NOT NULL REFERENCES service(service_id) ON DELETE CASCADE,
  package_id BIGINT       NOT NULL REFERENCES package(package_id) ON DELETE CASCADE,
  to_version VARCHAR(100) NOT NULL,
  branch     VARCHAR(255) NOT NULL,
  pr_number  INT          NOT NULL,
  url        TEXT         NOT NULL,
  state      VARCHAR(10)  NOT NULL DEFAULT 'OPEN' CHECK (state IN ('OPEN', 'MERGED', 'CLOSED')),
  created_at TIMESTAMPTZ  NOT NULL DEFAULT now(),
  closed_at  TIMESTAMPTZ,
  state_at   TIMESTAMPTZ,
  PRIMARY KEY (service_id, package_id, to_version)
);
ALTER TABLE fix_pull_request ENABLE ROW LEVEL SECURITY;
DO $$
DECLARE r text;
BEGIN
  FOR r IN SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated') LOOP
    EXECUTE format('REVOKE ALL ON fix_pull_request FROM %I', r);
  END LOOP;
END $$;
