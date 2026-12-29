-- 004 let every signed-up user read the whole catalogue with the anon key, and its rows name the
-- packages other teams use. The web app reads none of it through Supabase (it calls the API, which
-- connects as the table owner and bypasses RLS), so these tables become API-only, like 012 / 015.
-- semantic_cluster keywords, vulnerability titles and package_alias name packages too.
-- The security_invoker views over them stop working for `authenticated` as a result.
DO $$ DECLARE t TEXT; r TEXT; BEGIN
  FOR t IN SELECT unnest(ARRAY['package', 'package_version', 'affects', 'depends_on', 'maintained_by', 'maintainer', 'vulnerability', 'package_alias', 'semantic_cluster']) LOOP
    EXECUTE format('DROP POLICY IF EXISTS %I ON %I', t || '_select_authenticated', t);
  END LOOP;
  FOR r IN SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated') LOOP
    EXECUTE format('REVOKE ALL ON package, package_version, affects, depends_on, maintained_by, maintainer, vulnerability, package_alias, semantic_cluster FROM %I', r);
  END LOOP;
END $$;
