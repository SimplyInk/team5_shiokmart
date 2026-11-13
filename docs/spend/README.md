# Spend records

One JSON Lines file per team member (`<name>.jsonl`), one line per paid API run. Each member writes only their own file, so git merges cleanly (see `scripts/spend_log.py`). Spend records are kept in git so the team total can be regenerated (`scripts/spend_log.py`).
