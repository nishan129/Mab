"""Exercise pg_dump/pg_restore on localhost sat_test into a new disposable database."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import uuid

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url


def local_source(raw: str):
    url = make_url(raw)
    if (url.get_backend_name() != "postgresql" or url.host not in {"localhost", "127.0.0.1", "::1"}
            or url.database != "sat_test" or url.query or not url.username):
        raise ValueError("TEST_DATABASE_URL must identify localhost sat_test without URL options")
    return url


def connection_args(url, database: str) -> dict:
    return dict(host=url.host, port=url.port or 5432, user=url.username,
                password=url.password, dbname=database, connect_timeout=5)


def fingerprint(conn) -> dict:
    """Order-independent full table checksums for a small disposable test database."""
    tables = conn.execute("""
        SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname = 'public'
        ORDER BY tablename
    """).fetchall()
    manifest = {}
    for (name,) in tables:
        count, digest = conn.execute(sql.SQL("""
            SELECT count(*), md5(coalesce(string_agg(digest, '' ORDER BY digest), ''))
            FROM (SELECT md5(to_jsonb(t)::text) AS digest FROM public.{} AS t) rows
        """).format(sql.Identifier(name))).fetchone()
        manifest[name] = {"rows": count, "checksum": digest}
    return manifest


def migration_revision(conn):
    exists = conn.execute("SELECT to_regclass('public.alembic_version')").fetchone()[0]
    if exists:
        return [row[0] for row in conn.execute("SELECT version_num FROM public.alembic_version ORDER BY version_num")]
    return []


def sequence_states(conn) -> dict:
    sequences = conn.execute("""
        SELECT sequencename FROM pg_catalog.pg_sequences WHERE schemaname = 'public'
        ORDER BY sequencename
    """).fetchall()
    return {
        name: list(conn.execute(sql.SQL("SELECT last_value, is_called FROM public.{}").format(
            sql.Identifier(name))).fetchone())
        for (name,) in sequences
    }


def command(executable: Path, url, database: str, *arguments: str) -> None:
    env = os.environ.copy()
    for key in ("PGSERVICE", "PGSERVICEFILE", "PGOPTIONS"):
        env.pop(key, None)
    env["PGPASSWORD"] = url.password or ""
    subprocess.run([str(executable), "--host", url.host, "--port", str(url.port or 5432),
                    "--username", url.username, "--dbname", database, "--no-password", *arguments],
                   env=env, check=True)


def run(url, pg_bin: Path | None, keep_restored: bool) -> dict:
    def executable(name):
        path = pg_bin / f"{name}.exe" if pg_bin else shutil.which(name)
        if not path or not Path(path).is_file():
            raise RuntimeError(f"{name} not found; provide --pg-bin")
        return Path(path)

    pg_dump = executable("pg_dump")
    pg_restore = executable("pg_restore")
    scratch = f"sat_restore_test_{uuid.uuid4().hex[:12]}"
    assert scratch != url.database and scratch.startswith("sat_restore_test_")
    backup_dir = Path(tempfile.mkdtemp(prefix="sat-backup-test-"))
    dump = backup_dir / "sat_test.dump"
    created = False
    try:
        start = time.perf_counter()
        with psycopg.connect(**connection_args(url, url.database)) as source:
            source.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            snapshot = source.execute("SELECT pg_export_snapshot()").fetchone()[0]
            source_manifest = fingerprint(source)
            source_revision = migration_revision(source)
            source_sequences = sequence_states(source)
            command(pg_dump, url, url.database, "--format=custom", "--no-owner",
                    "--no-privileges", f"--snapshot={snapshot}", f"--file={dump}")
        dump_seconds = time.perf_counter() - start
        restore_start = time.perf_counter()
        with psycopg.connect(**connection_args(url, url.database), autocommit=True) as admin:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(scratch)))
            created = True
        command(pg_restore, url, scratch, "--exit-on-error", "--no-owner", "--no-privileges", str(dump))
        restore_seconds = time.perf_counter() - restore_start
        with psycopg.connect(**connection_args(url, scratch)) as restored:
            restored.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            restored_manifest = fingerprint(restored)
            restored_revision = migration_revision(restored)
            restored_sequences = sequence_states(restored)
        differences = sorted(name for name in source_manifest.keys() | restored_manifest.keys()
                             if source_manifest.get(name) != restored_manifest.get(name))
        sequence_differences = sorted(name for name in source_sequences.keys() | restored_sequences.keys()
                                      if source_sequences.get(name) != restored_sequences.get(name))
        report = {
            "source": url.database, "restored_database": scratch,
            "backup_file": str(dump), "backup_bytes": dump.stat().st_size,
            "dump_seconds": round(dump_seconds, 3), "restore_seconds": round(restore_seconds, 3),
            "restore_and_verify_seconds": round(time.perf_counter() - restore_start, 3),
            "tables_checked": len(source_manifest), "rows_checked": sum(v["rows"] for v in source_manifest.values()),
            "sequences_checked": len(source_sequences), "sequence_differences": sequence_differences,
            "source_revision": source_revision, "restored_revision": restored_revision,
            "wallets": source_manifest.get("wallets"), "wallet_ledger": source_manifest.get("wallet_ledger"),
            "differences": differences, "restored_db_retained": keep_restored,
        }
        (backup_dir / "verification.json").write_text(json.dumps({
            **report, "source_manifest": source_manifest, "restored_manifest": restored_manifest,
            "source_sequences": source_sequences, "restored_sequences": restored_sequences,
        }, indent=2), encoding="utf-8")
        if differences or sequence_differences or source_revision != restored_revision:
            raise RuntimeError(f"Restore verification failed; inspect {backup_dir / 'verification.json'}")
        return report
    finally:
        if created and not keep_restored:
            with psycopg.connect(**connection_args(url, url.database), autocommit=True) as admin:
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(scratch)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, help="Directory containing pg_dump.exe and pg_restore.exe")
    parser.add_argument("--keep-restored-db", action="store_true")
    args = parser.parse_args()
    url = local_source(os.environ["TEST_DATABASE_URL"])
    print(json.dumps(run(url, args.pg_bin, args.keep_restored_db), indent=2))


if __name__ == "__main__":
    main()
