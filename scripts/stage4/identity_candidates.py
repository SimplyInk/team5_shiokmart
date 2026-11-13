"""Capture SKU alias candidates and bundle codes as UNCONFIRMED identity candidates (verified_facts.identity_candidate).

Nothing here is a decision. A candidate is a suspicion from the source data, kept with its evidence until the
client or the team confirms it (stage4-spec §4 sku_alias, decision D4). The chatbot must not treat an unconfirmed
candidate as the same product, nor price it, nor answer for a bundle's contents.

Reads the shiokmart database with the READER account (MYSQL_USER in .env). Writes only verified_facts with the
WRITER account (FACTS_MYSQL_WRITER_USER). Run from the repository root:
    python scripts/stage4/identity_candidates.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
DDL = """
CREATE TABLE IF NOT EXISTS identity_candidate (
    candidate_id INT AUTO_INCREMENT PRIMARY KEY,
    kind VARCHAR(32) NOT NULL,            -- smx_sm_name_twin | bundle_code
    sku_a VARCHAR(64) NOT NULL,
    sku_b VARCHAR(64),
    status VARCHAR(32) NOT NULL,          -- unconfirmed | unmapped
    evidence TEXT NOT NULL,               -- JSON: the source rows that raised the candidate
    built_at VARCHAR(40) NOT NULL
)"""


def _env(name: str, default: str = "") -> str:
    from dotenv import load_dotenv
    load_dotenv(REPO / ".env")
    return os.getenv(name, default)


def find_candidates(read_conn) -> list[dict]:
    cur = read_conn.cursor()
    out = []
    # Prices are not read: the reader account has no SELECT on catalog.price (a deliberate column grant).
    cur.execute("SELECT sku, product_name, net_weight_g FROM catalog WHERE sku LIKE 'SMX-%' ORDER BY sku")
    for sku, name, weight in cur.fetchall():
        cur.execute("SELECT sku, product_name, net_weight_g FROM catalog WHERE product_name=%s "
                    "AND sku LIKE 'SM-%%'", (name,))
        twins = cur.fetchall()
        out.append({"kind": "smx_sm_name_twin", "sku_a": sku, "sku_b": ",".join(t[0] for t in twins) or None,
                    "status": "unconfirmed",
                    "evidence": {"smx": {"sku": sku, "name": name, "net_weight_g": weight},
                                 "sm_twins": [{"sku": t[0], "net_weight_g": t[2]} for t in twins]}})
    cur.execute("SELECT DISTINCT sku FROM order_items WHERE sku LIKE 'BND%' ORDER BY sku")
    bundles = [r[0] for r in cur.fetchall()]
    cur.execute("SELECT COUNT(*) FROM catalog WHERE sku LIKE 'BND%'")
    in_catalog = cur.fetchone()[0]
    for code in bundles:
        cur.execute("SELECT COUNT(*) FROM order_items WHERE sku=%s", (code,))
        lines = cur.fetchone()[0]
        out.append({"kind": "bundle_code", "sku_a": code, "sku_b": None, "status": "unmapped",
                    "evidence": {"order_lines": lines, "bundle_codes_in_catalog": in_catalog}})
    return out


def main() -> int:
    import pymysql
    from datetime import datetime, timezone
    read = pymysql.connect(host=_env("MYSQL_HOST", "127.0.0.1"), port=int(_env("MYSQL_PORT", "3307")),
                           user=_env("MYSQL_USER"), password=_env("MYSQL_PASSWORD"), database="shiokmart")
    try:
        rows = find_candidates(read)
    finally:
        read.close()
    built_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    write = pymysql.connect(host=_env("MYSQL_HOST", "127.0.0.1"), port=int(_env("MYSQL_PORT", "3307")),
                            user=_env("FACTS_MYSQL_WRITER_USER"), password=_env("FACTS_MYSQL_WRITER_PASSWORD"),
                            database=_env("FACTS_MYSQL_DATABASE", "verified_facts"), autocommit=False)
    try:
        with write.cursor() as cur:
            cur.execute(DDL)
            cur.execute("DELETE FROM identity_candidate")  # rebuilt each run, like the facts
            cur.executemany(
                "INSERT INTO identity_candidate (kind, sku_a, sku_b, status, evidence, built_at) VALUES (%s,%s,%s,%s,%s,%s)",
                [(r["kind"], r["sku_a"], r["sku_b"], r["status"], json.dumps(r["evidence"], ensure_ascii=False),
                  built_at) for r in rows])
        write.commit()
    finally:
        write.close()
    counts = {}
    for r in rows:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    print(f"identity candidates written to verified_facts: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
