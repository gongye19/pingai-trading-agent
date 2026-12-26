import os
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]


def url():
    return os.getenv("DATABASE_URL") or dotenv_values(
        ROOT / ".local/postgres.env", interpolate=False
    ).get("DATABASE_URL")


def connect():
    dsn = url()
    if not dsn:
        raise RuntimeError("Database not configured")
    return psycopg.connect(dsn, row_factory=dict_row, connect_timeout=4)


def migrate():
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(409152)")
        db.execute("CREATE TABLE IF NOT EXISTS schema_versions(name text PRIMARY KEY)")
        for path in sorted((ROOT / "migrations").glob("*.sql")):
            if db.execute(
                "INSERT INTO schema_versions VALUES (%s) ON CONFLICT DO NOTHING "
                "RETURNING name",
                (path.name,),
            ).fetchone():
                db.execute(path.read_text())
                print("Applied", path.name)


if __name__ == "__main__":
    migrate()
