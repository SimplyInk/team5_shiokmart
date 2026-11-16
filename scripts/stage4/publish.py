"""Publish the stage 4 facts to MySQL, in their own database (docs/data/etl/stage4-spec.md, publish step).

Reads db/stage4_build.db (built by distil.py) and loads it into the MySQL database `verified_facts`, using the
writer user in .env (FACTS_MYSQL_WRITER_USER, FACTS_MYSQL_WRITER_PASSWORD, FACTS_MYSQL_DATABASE). The `shiokmart` database is
the source and is never written: the publish refuses it by name.

The tables are loaded under temporary names and swapped in with one RENAME TABLE, so readers never see a
half-loaded set. Run from the repository root:  python scripts/stage4/publish.py [--sqlite db/stage4_build.db]
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
REPO = HERE.parent.parent
SOURCE_DB = "shiokmart"  # the commerce source: read-only, never a publish target
TABLES = ("fact", "gap", "build_log")


def _env(name: str, default: str = "") -> str:
    try:
        from dotenv import load_dotenv
        load_dotenv(REPO / ".env")
    except ImportError:
        pass
    return os.getenv(name, default)


def connect_settings() -> dict:
    db = _env("FACTS_MYSQL_DATABASE", "verified_facts")
    if db == SOURCE_DB:
        raise SystemExit(f"refusing to publish into {SOURCE_DB!r}: that is the source database")
    return {
        "host": _env("MYSQL_HOST", "127.0.0.1"),
        "port": int(_env("MYSQL_PORT", "3307")),
        "user": _env("FACTS_MYSQL_WRITER_USER"),
        "password": _env("FACTS_MYSQL_WRITER_PASSWORD"),
        "database": db,
    }


def publish(sqlite_path: Path, settings: dict) -> dict[str, int]:
    import pymysql
    if not settings["user"] or not settings["password"]:
        raise SystemExit("FACTS_MYSQL_WRITER_USER and FACTS_MYSQL_WRITER_PASSWORD must be set in .env")
    src = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
    rows = {t: src.execute(f"SELECT * FROM {t}").fetchall() for t in TABLES}
    cols = {t: [c[1] for c in src.execute(f"PRAGMA table_info({t})")] for t in TABLES}
    src.close()

    ddl = {
        "fact": """(sku VARCHAR(64) NOT NULL, batch VARCHAR(64) NOT NULL, category VARCHAR(64) NOT NULL,
            value_norm TEXT NOT NULL, value_raw TEXT, source_kind VARCHAR(32) NOT NULL, decision_id INT NULL,
            photo_file VARCHAR(255) NOT NULL, photo_hash VARCHAR(64) NOT NULL, rule_version VARCHAR(32),
            reviewer VARCHAR(64), decided_at VARCHAR(40), citation TEXT NOT NULL,
            built_at VARCHAR(40) NOT NULL, PRIMARY KEY (sku, batch, category))""",
        "gap": """(sku VARCHAR(64) NOT NULL, batch VARCHAR(64) NOT NULL, category VARCHAR(64) NOT NULL,
            reason VARCHAR(64) NOT NULL, photo_file VARCHAR(255), value_seen TEXT, built_at VARCHAR(40) NOT NULL)""",
        "build_log": """(built_at VARCHAR(40) NOT NULL, rule_version VARCHAR(32) NOT NULL,
            counts_json TEXT NOT NULL)""",
    }
    conn = pymysql.connect(host=settings["host"], port=settings["port"], user=settings["user"],
                           password=settings["password"], database=settings["database"],
                           charset="utf8mb4", autocommit=False)
    try:
        with conn.cursor() as cur:
            for t in TABLES:
                cur.execute(f"DROP TABLE IF EXISTS `{t}__new`")
                cur.execute(f"CREATE TABLE `{t}__new` {ddl[t]}")
                if rows[t]:
                    marks = ", ".join(["%s"] * len(cols[t]))
                    names = ", ".join(f"`{c}`" for c in cols[t])
                    cur.executemany(f"INSERT INTO `{t}__new` ({names}) VALUES ({marks})", rows[t])
            for t in TABLES:  # first publish: the names must exist for the rename below
                cur.execute(f"CREATE TABLE IF NOT EXISTS `{t}` {ddl[t]}")
            # Swap in: old tables move aside and the new ones take their names, in one statement.
            swap = ", ".join(f"`{t}` TO `{t}__old`, `{t}__new` TO `{t}`" for t in TABLES)
            cur.execute(f"RENAME TABLE {swap}")
            for t in TABLES:
                cur.execute(f"DROP TABLE IF EXISTS `{t}__old`")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {t: len(rows[t]) for t in TABLES}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sqlite", type=Path, default=REPO / "db" / "stage4_build.db")
    a = ap.parse_args(argv)
    counts = publish(a.sqlite, connect_settings())
    print(f"published to MySQL database {connect_settings()['database']}: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
