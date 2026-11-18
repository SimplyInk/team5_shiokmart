"""Export the chatbot's LLM spend to docs/spend/<member>.chat.jsonl.

Reads the llm_calls table in outputs/traces.sqlite (or TRACE_DB from .env), read-only, and
writes one row per call in the same format as the other spend files that
scripts/spend_log.py reads:

  ts             null: llm_calls has no timestamp (see the note in report()).
  member         same rule as spend_log.py (SPEND_MEMBER in .env, else git user.name).
  script         "shiokmart/intent.py", the code that makes the call.
  labels         0: the chatbot does not label photos.
  input_tokens   from the call's usage.
  output_tokens  from the call's usage.
  est_cost_usd   the cost_usd stored with the call, kept at full precision.
  estimated      true while a call is only reserved (not completed).
  note           the call id and its status.

The file is rewritten from the whole table on every run, so running it twice gives the same
result and nothing is added twice.

The request table (requests) is not exported: it has no cost of its own, and the LLM cost is
in llm_calls.

Usage (from the repository root):
    python scripts/export_chat_spend.py
"""

from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO))  # shiokmart package (loads .env)
sys.path.insert(0, str(HERE))  # spend_log.py

from shiokmart.config import settings  # noqa: E402
import spend_log  # noqa: E402

OUT_DIR = REPO / "docs" / "spend"
SCRIPT = "shiokmart/intent.py"


def read_llm_calls(connection: sqlite3.Connection, member: str) -> list[dict]:
    has_table = connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='llm_calls'"
    ).fetchone()
    if not has_table:
        return []
    rows = connection.execute(
        "SELECT id, status, input_tokens, output_tokens, cost_usd FROM llm_calls ORDER BY id"
    ).fetchall()
    return [
        {
            "ts": None,
            "member": member,
            "script": SCRIPT,
            "labels": 0,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "est_cost_usd": str(cost_usd),
            "estimated": status != "completed",
            "note": f"chatbot call {call_id}, status {status}",
        }
        for call_id, status, input_tokens, output_tokens, cost_usd in rows
    ]


def main() -> int:
    db_path = settings.trace_file
    if not db_path.exists():
        print(f"No chatbot spend database at {db_path}. Nothing written.", file=sys.stderr)
        return 1

    member = spend_log.member_name()
    out_path = OUT_DIR / f"{member}.chat.jsonl"

    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as connection:
        rows = read_llm_calls(connection, member)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    out_path.write_text(text, encoding="utf-8")

    print(f"Wrote {len(rows)} rows to {out_path.relative_to(REPO)} (member: {member}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
