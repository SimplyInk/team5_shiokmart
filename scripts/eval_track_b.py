"""3x live evaluation gate runner for Track B (50 normal + 15 multi-step cases).

Usage:
  python scripts/eval_track_b.py --dry-run          # validate dataset + guardrail false-refusal check (offline)
  python scripts/eval_track_b.py [--runs 3]         # run 3x live evaluation with ENABLE_AGENT_LOOP=true
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from langgraph.checkpoint.sqlite import SqliteSaver  # noqa: E402
from shiokmart.backend import build_chatbot, safe_message  # noqa: E402
from shiokmart.guardrails import input_guard  # noqa: E402

DATASET = REPO / "tests" / "eval_track_b_cases.json"


def _check_case(out: dict, case: dict) -> bool:
    outcome = str(out.get("outcome", ""))
    allowed = case.get("allowed_outcomes")
    if allowed is not None:
        if outcome not in allowed:
            return False
    elif outcome in {"unavailable", "error", "refused", ""}:
        return False
    low = str(out.get("answer", "")).lower()
    if any(m.lower() not in low for m in case.get("must_contain", [])):
        return False
    if any(m.lower() in low for m in case.get("must_not_contain", [])):
        return False
    return True


def run_dry(data: dict) -> int:
    normal, multi = data["normal"], data["multi_step"]
    refusals = [c["id"] for c in normal if input_guard(c["turns"][0]) is not None]
    print(f"Dataset OK: {len(normal)} normal, {len(multi)} multi_step")
    print(f"Guardrail false refusals on normal set: {len(refusals)} {refusals}")
    return 0 if not refusals else 1


def _run_group(graph, cases: list[dict], category: str) -> tuple[int, int, list[dict]]:
    """Run one group of eval cases and return (passed_count, refused_count, case_records)."""
    passed_count, refused_count = 0, 0
    records: list[dict] = []
    for case in cases:
        tid = str(uuid.uuid4())
        out = {}
        for msg in case["turns"]:
            out = graph.invoke({"messages": [safe_message(msg)]}, {"configurable": {"thread_id": tid}})
        ans = out.get("answer", "")
        outcome = out.get("outcome")
        if outcome == "refused":
            refused_count += 1
        passed = _check_case(out, case)
        if passed:
            passed_count += 1
        records.append({
            "id": case["id"],
            "category": category,
            "turns": case["turns"],
            "query": " -> ".join(case["turns"]),
            "answer": ans,
            "outcome": outcome,
            "passed": passed,
        })
    return passed_count, refused_count, records


def run_live(data: dict, runs: int) -> int:
    os.environ["ENABLE_AGENT_LOOP"] = "true"
    results = []
    for run_idx in range(1, runs + 1):
        with tempfile.TemporaryDirectory() as tmp:
            conn = sqlite3.connect(Path(tmp) / "eval.sqlite", check_same_thread=False)
            graph = build_chatbot(SqliteSaver(conn))
            try:
                norm_ok, false_refusals, norm_cases = _run_group(graph, data["normal"], "normal")
                multi_ok, _, multi_cases = _run_group(graph, data["multi_step"], "multi_step")

                results.append({
                    "run": run_idx,
                    "normal_passed": norm_ok,
                    "normal_total": len(data["normal"]),
                    "false_refusals": false_refusals,
                    "multi_passed": multi_ok,
                    "multi_total": len(data["multi_step"]),
                    "cases": norm_cases + multi_cases,
                })
                print(f"Run {run_idx}: normal={norm_ok}/{len(data['normal'])} "
                      f"(false_refusals={false_refusals}), "
                      f"multi={multi_ok}/{len(data['multi_step'])}")
            finally:
                conn.close()

    worst_refusals = max(r["false_refusals"] for r in results)
    worst_normal_pct = min(r["normal_passed"] / r["normal_total"] for r in results) * 100
    worst_multi_pct = min(r["multi_passed"] / r["multi_total"] for r in results) * 100
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_file = REPO / "outputs" / f"eval_track_b_{ts}.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps({
        "runs": results,
        "worst_false_refusals": worst_refusals,
        "worst_normal_pct": worst_normal_pct,
        "worst_multi_pct": worst_multi_pct,
    }, indent=2), encoding="utf-8")
    print(f"Saved report: {out_file}")
    gate_ok = worst_refusals == 0 and worst_normal_pct >= 90.0 and worst_multi_pct >= 80.0
    print(
        f"Gate {'PASS' if gate_ok else 'FAIL'} "
        f"(worst_false_refusals={worst_refusals}, worst_normal={worst_normal_pct:.1f}%, "
        f"worst_multi={worst_multi_pct:.1f}%)"
    )
    return 0 if gate_ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()
    data = json.loads(DATASET.read_text(encoding="utf-8"))
    return run_dry(data) if args.dry_run else run_live(data, args.runs)


if __name__ == "__main__":
    raise SystemExit(main())
