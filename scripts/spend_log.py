"""Team API spend log: one JSONL file per member, and a generated summary table.

Each member appends only to their own file, docs/spend/<member>.jsonl, so git merges
never conflict. Totals are computed here, never typed by hand.

Records  docs/spend/<member>.jsonl  (one JSON object per run, cost as a string)
Writes   docs/spend_log.md          (generated summary; do not edit by hand)

Usage (from the repository root):
    python scripts/spend_log.py            # regenerate docs/spend_log.md and print totals

Member name: the SPEND_MEMBER variable in .env if set, otherwise git's user.name.

Budget: the limits live in budget.yaml at the repo root (team cap, demo reserve, team pool,
per-member maximum = team pool / members). check_budget() refuses a paid call that would pass
the member's share (API_BUDGET_USD in .env) or the team pool. The demo reserve is never used for build work.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SPEND_DIR = REPO / "docs" / "spend"
SUMMARY = REPO / "docs" / "spend_log.md"
BUDGET_FILE = REPO / "budget.yaml"

# gpt-4o-mini list price, US$ per 1M tokens (check current OpenAI pricing)
INPUT_PER_M = Decimal("0.15")
OUTPUT_PER_M = Decimal("0.60")


class BudgetError(RuntimeError):
    """Raised before a paid call when it would pass a member's cap or the team pool."""


def load_budget(path: Path = BUDGET_FILE) -> dict[str, Decimal | int]:
    """Read budget.yaml. Missing or invalid values stop the run; they are never guessed."""
    import yaml  # PyYAML: installed in the shiokmart environment

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    keys = ["team_cap_usd", "demo_reserve_usd", "team_pool_usd", "warn_fraction", "members"]
    missing = [k for k in keys if k not in raw]
    if missing:
        raise BudgetError(f"budget.yaml is missing: {missing}")
    budget: dict[str, Decimal | int] = {k: Decimal(str(raw[k])) for k in keys if k != "members"}
    budget["members"] = int(raw["members"])
    if budget["members"] < 1:
        raise BudgetError("budget.yaml: members must be at least 1")
    if budget["team_pool_usd"] + budget["demo_reserve_usd"] > budget["team_cap_usd"]:
        raise BudgetError("budget.yaml: team pool + demo reserve is more than the team cap")
    return budget


def per_member_max(budget: dict) -> Decimal:
    """Most one person may spend: the team pool shared equally between members."""
    return budget["team_pool_usd"] / budget["members"]


def member_share(member_env: str | None = None) -> Decimal:
    """This member's share, from API_BUDGET_USD in .env. No default: a missing share stops the run."""
    raw = os.getenv("API_BUDGET_USD", "") if member_env is None else member_env
    if not raw:
        raise BudgetError("API_BUDGET_USD is not set in .env (default is 4.00).")
    try:
        return Decimal(raw)
    except Exception as exc:  # noqa: BLE001 - any bad value is refused
        raise BudgetError(f"API_BUDGET_USD is not a number: {raw!r}") from exc


def team_limit(budget: dict) -> Decimal:
    """Most the build work may spend in total: the team pool."""
    return budget["team_pool_usd"]


def cost_usd(input_tokens: int, output_tokens: int) -> Decimal:
    return (Decimal(input_tokens) * INPUT_PER_M + Decimal(output_tokens) * OUTPUT_PER_M) / Decimal(1_000_000)


def member_name() -> str:
    name = os.getenv("SPEND_MEMBER", "")
    if not name:
        try:
            name = subprocess.run(
                ["git", "config", "user.name"], cwd=REPO, capture_output=True, text=True, check=False
            ).stdout.strip()
        except OSError:
            name = ""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "unknown"


def load_rows() -> list[dict]:
    rows: list[dict] = []
    if not SPEND_DIR.exists():
        return rows
    for path in sorted(SPEND_DIR.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows


def total_usd(rows: list[dict] | None = None) -> Decimal:
    rows = load_rows() if rows is None else rows
    return sum((Decimal(r["est_cost_usd"]) for r in rows), Decimal(0))


def member_total_usd(member: str, rows: list[dict] | None = None) -> Decimal:
    rows = load_rows() if rows is None else rows
    return sum((Decimal(r["est_cost_usd"]) for r in rows if r["member"] == member), Decimal(0))


def check_budget(next_cost: Decimal, member: str | None = None) -> None:
    """Call before every paid request. Raises BudgetError instead of spending past a limit.

    Three limits apply:
      - the member's share (API_BUDGET_USD in .env), which must not exceed per_member_max;
      - the team pool (team_pool_usd).
    Warnings are printed as the pool or a share fills up.
    """
    budget = load_budget()
    member = member or member_name()
    share = member_share()
    max_each = per_member_max(budget)
    if share > max_each:
        raise BudgetError(
            f"API_BUDGET_USD={share} is above the team maximum of US${max_each} per person "
            "(budget.yaml). Change it only by team agreement."
        )
    rows = load_rows()
    mine = member_total_usd(member, rows) + next_cost
    team = total_usd(rows) + next_cost
    if mine > share:
        raise BudgetError(
            f"{member} would reach US${mine}, over their share of US${share}. "
            "Stop paid calls and check with the team."
        )
    if team > team_limit(budget):
        raise BudgetError(
            f"Team build spend would reach US${team}, over the pool of US${team_limit(budget)}. "
            "The demo reserve is not for build work. Stop and check with the team."
        )
    warn_at = budget["warn_fraction"]
    if team >= warn_at * team_limit(budget):
        print(f"WARNING: team build spend US${team} has passed {warn_at:.0%} of the pool.")
    if mine >= warn_at * share:
        print(f"WARNING: {member} has passed {warn_at:.0%} of their share (US${mine}).")


def record(script: str, labels: int, input_tokens: int | None, output_tokens: int | None,
           est_cost: Decimal, note: str = "", estimated: bool = False) -> dict:
    """Append one run to this member's file and return the row written."""
    row = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "member": member_name(),
        "script": script,
        "labels": labels,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "est_cost_usd": str(est_cost.quantize(Decimal("0.0001"))),
        "estimated": estimated,
        "note": note,
    }
    SPEND_DIR.mkdir(parents=True, exist_ok=True)
    with (SPEND_DIR / f"{row['member']}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def report() -> str:
    rows = load_rows()
    total = Decimal(0)
    lines = [
        "# API spend log",
        "",
        "Generated by `scripts/spend_log.py` from `docs/spend/*.jsonl`. Do not edit by hand.",
        "",
        "Team key: course endpoint, gpt-4o-mini and embeddings only. Limits are in `budget.yaml`.",
        "",
        "Costs use the list-price formula in `scripts/spend_log.py`. Rows marked *est.* were not "
        "saved from a terminal or the provider's bill. Reconcile against the billing dashboard at each checkpoint.",
        "",
        "| Date (UTC) | Member | Script | Labels | Input tokens | Output tokens | Est. cost (US$) | Running total (US$) | Note |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    # Rows with ts null (the chatbot's llm_calls has no timestamp) sort first and show "no date".
    for r in sorted(rows, key=lambda r: r["ts"] or ""):
        cost = Decimal(r["est_cost_usd"])
        total += cost
        cost_cell = f"{cost} (est.)" if r.get("estimated") else str(cost)
        lines.append(
            f"| {(r['ts'] or 'no date')[:10]} | {r['member']} | `{r['script']}` | {r['labels']} | "
            f"{'not saved' if r['input_tokens'] is None else r['input_tokens']} | "
            f"{'not saved' if r['output_tokens'] is None else r['output_tokens']} | "
            f"{cost_cell} | {total} | {r.get('note', '')} |"
        )
    budget = load_budget()
    limit = team_limit(budget)
    lines += [
        "",
        f"**Total so far: US${total}**. Team build pool US${limit} ({total / limit:.0%} used). "
        f"Demo reserve US${budget['demo_reserve_usd']} (not for build work). "
        f"Maximum per person US${per_member_max(budget)}.",
        "",
        "| Member | Spent (US$) | Cap (US$) |",
        "|---|---|---|",
    ]
    members = sorted({r["member"] for r in rows})
    for m in members:
        lines.append(f"| {m} | {member_total_usd(m, rows)} | {per_member_max(budget)} (max) |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    SUMMARY.write_text(report(), encoding="utf-8")
    print(f"Wrote {SUMMARY.relative_to(REPO)}. Total so far: US${total_usd()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
