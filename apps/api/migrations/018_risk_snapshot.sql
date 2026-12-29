-- risk_snapshot: open findings per team and day, written by the daily OSV sync (001-017 are
--   immutable). A finding is a (service, package, vulnerability), as in the remediation plan, so the
--   teams of one user can be added up. Waivers and later deployments change what is open now but not
--   what was open then, so past days cannot be derived from the other tables. System table: RLS on,
--   no policy, no grant to authenticated.
CREATE TABLE risk_snapshot (
  team_id           BIGINT NOT NULL REFERENCES team(team_id) ON DELETE CASCADE,
  day               DATE   NOT NULL DEFAULT CURRENT_DATE,
  open_findings     INT    NOT NULL CHECK (open_findings >= 0),
  critical_findings INT    NOT NULL CHECK (critical_findings BETWEEN 0 AND open_findings),
  PRIMARY KEY (team_id, day)
);
ALTER TABLE risk_snapshot ENABLE ROW LEVEL SECURITY;
DO $$
DECLARE r text;
BEGIN
  FOR r IN SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated') LOOP
    EXECUTE format('REVOKE ALL ON risk_snapshot FROM %I', r);
  END LOOP;
END $$;
