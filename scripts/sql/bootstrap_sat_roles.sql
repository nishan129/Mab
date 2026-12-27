-- Run once as the database owner with role creation rights, inside a dedicated SAT database.
-- Login credentials are provisioned separately through the database provider or psql \password.
BEGIN;

CREATE ROLE sat_migrator NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE sat_runtime NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

DO $$
BEGIN
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO sat_migrator, sat_runtime', current_database());
END
$$;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO sat_migrator;
GRANT USAGE ON SCHEMA public TO sat_runtime;

-- PostgreSQL otherwise gives PUBLIC execute access to new functions.
ALTER DEFAULT PRIVILEGES FOR ROLE sat_migrator REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

COMMIT;
