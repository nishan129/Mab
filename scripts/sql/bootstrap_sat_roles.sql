-- Idempotent role and schema bootstrap for a dedicated SAT database.
-- Run as the database owner/operator. Set passwords out of band in the provider.
BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sat_migrator') THEN
        CREATE ROLE sat_migrator LOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sat_runtime') THEN
        CREATE ROLE sat_runtime LOGIN;
    END IF;
END
$$;

-- Reassert least-privilege attributes on every run, including for pre-existing roles.
ALTER ROLE sat_migrator LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
ALTER ROLE sat_runtime LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

DO $$
BEGIN
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO sat_migrator, sat_runtime', current_database());

    IF has_database_privilege('sat_runtime', current_database(), 'CREATE') THEN
        RAISE EXCEPTION 'sat_runtime must not have database CREATE';
    END IF;
    IF (SELECT datdba = 'sat_runtime'::regrole FROM pg_database WHERE datname = current_database()) THEN
        RAISE EXCEPTION 'sat_runtime must not own the SAT database';
    END IF;
END
$$;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO sat_migrator;
GRANT USAGE ON SCHEMA public TO sat_runtime;
REVOKE CREATE ON SCHEMA public FROM sat_runtime;

COMMIT;
