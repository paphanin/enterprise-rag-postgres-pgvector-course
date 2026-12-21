BEGIN;
SET LOCAL lock_timeout = '10s';
SET LOCAL statement_timeout = '60s';
SET LOCAL search_path = public, pg_catalog;
SELECT pg_advisory_xact_lock(6386207);
SELECT to_regclass('public.documents') IS NULL AS empty_db \gset
\if :empty_db
  \ir init/001_extensions.sql
  \ir init/002_schema.sql
  \ir init/003_security.sql
  \ir init/004_indexes.sql
\endif

CREATE TABLE IF NOT EXISTS course_migrations (
  version integer PRIMARY KEY,
  digest text NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT now()
);
SELECT NOT EXISTS (SELECT FROM course_migrations WHERE version = 5) AS needs_stores \gset
\if :needs_stores
  \ir migrations/005_stores.sql
  INSERT INTO course_migrations(version, digest) VALUES (5, :'migration_sha');
\endif
SELECT set_config('app.expected_migration', :'migration_sha', true);
DO $$
BEGIN
  IF (SELECT max(version) FROM course_migrations) IS DISTINCT FROM 5
      OR (SELECT digest FROM course_migrations WHERE version = 5)
         IS DISTINCT FROM current_setting('app.expected_migration') THEN
    RAISE EXCEPTION 'Unexpected schema version or migration checksum. Check the release before continuing.';
  END IF;
END $$;

-- Reinstall grants after pg_restore --no-acl, and permit password rotation.
-- Never take over pre-existing, unrelated PostgreSQL roles.
DO $$
DECLARE
  name text;
BEGIN
  FOREACH name IN ARRAY ARRAY['rag_search', 'rag_ingest'] LOOP
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = name) THEN
      EXECUTE format('CREATE ROLE %I', name);
      EXECUTE format('COMMENT ON ROLE %I IS %L', name, 'rag-course-v1');
    ELSIF EXISTS (
      SELECT FROM pg_roles r
      WHERE r.rolname = name AND (
        shobj_description(r.oid, 'pg_authid') IS DISTINCT FROM 'rag-course-v1'
        OR r.rolsuper OR r.rolbypassrls
        OR EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid)
        OR EXISTS (SELECT FROM pg_namespace WHERE nspowner = r.oid)
        OR EXISTS (SELECT FROM pg_class WHERE relowner = r.oid)
        OR EXISTS (SELECT FROM pg_database WHERE datdba = r.oid)
      )
    ) THEN
      RAISE EXCEPTION 'Unsafe role collision: %', name;
    END IF;
    EXECUTE format('ALTER ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE '
                   'NOINHERIT NOREPLICATION NOBYPASSRLS', name);
  END LOOP;
END $$;
SET LOCAL password_encryption = 'scram-sha-256';
\password rag_search
\password rag_ingest
REVOKE CREATE ON SCHEMA public FROM PUBLIC, rag_search, rag_ingest;
GRANT USAGE ON SCHEMA public TO rag_search, rag_ingest;
REVOKE ALL ON documents, chunks, chunks_e5_v1, embedding_indexes, course_migrations
  FROM PUBLIC, rag_search, rag_ingest;
GRANT SELECT ON documents, chunks, chunks_e5_v1, embedding_indexes, course_migrations
  TO rag_search, rag_ingest;
GRANT INSERT ON documents, chunks, chunks_e5_v1 TO rag_ingest;
GRANT UPDATE (status, updated_at) ON documents TO rag_ingest;

DO $$
BEGIN
  IF (SELECT count(*) FROM pg_class
      WHERE oid IN ('documents'::regclass, 'chunks'::regclass, 'chunks_e5_v1'::regclass)
        AND relrowsecurity AND relforcerowsecurity) <> 3 THEN
    RAISE EXCEPTION 'Tenant protection missing';
  END IF;
  IF (SELECT count(*) FROM embedding_indexes e
      JOIN pg_attribute a ON a.attrelid = e.store::regclass
        AND a.attname = 'embedding' AND a.atttypid = 'vector'::regtype
        AND a.atttypmod = e.dimensions
      WHERE (e.store, e.dimensions) IN (('chunks',3), ('chunks_e5_v1',384))) <> 2 THEN
    RAISE EXCEPTION 'Index manifests and embedding column types must agree';
  END IF;
END $$;
COMMIT;
