"""Provision roles and schema using the short-lived setup container only."""

import os
from pathlib import Path

import psycopg
from psycopg import sql


def main():
    with psycopg.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(827322)")
        for role, key in [
            ("quill_api", "API_DB_KEY"),
            ("quill_ingest", "WORKER_DB_KEY"),
        ]:
            password = os.environ[key]
            if len(password) < 32:
                raise RuntimeError("Generate strong database secrets first")
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone()
            action = sql.SQL("ALTER" if exists else "CREATE")
            conn.execute(
                sql.SQL(
                    "{} ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEROLE NOCREATEDB PASSWORD {}"
                ).format(action, sql.Identifier(role), sql.Literal(password))
            )
        conn.execute(Path(__file__).with_name("schema.sql").read_text())


if __name__ == "__main__":
    main()
