#!/usr/bin/env python3
"""Central test runner and timestamped JSONL/CSV report generator for ShiokMart.

Runs repository test suites (import smoke, offline pytest, scripts/test_*.py,
MySQL integration, golden cases, Track B 50-normal/15-multi-step eval gate, and
the 20 founder-brief customer questions) and writes a single central report:

    outputs/central_test_report_<YYYYMMDD_HHMMSS>.jsonl
    outputs/central_test_report_<YYYYMMDD_HHMMSS>.csv

By default (no flags), only offline-safe suites run under the ``off_off`` config;
live/MySQL suites are recorded as ``skipped``. Pass ``--live`` to run MySQL,
golden, founder-brief, and Track B 3x live evals. With ``--matrix all``,
``golden_cases``, ``founder_brief_20``, and ``eval_track_b`` (when Track B is
enabled) run across the Track A/B flag combinations, while ``import_smoke``,
``pytest_offline``, ``scripts_tests``, and ``mysql_integration`` run once under
the baseline config.

Usage:
    python scripts/run_central_tests.py                         # offline-safe default
    python scripts/run_central_tests.py --strict                # fail if any suite is skipped
    python scripts/run_central_tests.py --matrix all --live     # full 4-way Track A/B + live LLM/MySQL
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FOUNDER_BRIEF_DATASET = REPO / "tests" / "founder_brief_cases.json"
EVAL_TRACK_B_SCRIPT = REPO / "scripts" / "eval_track_b.py"


@dataclass(frozen=True)
class TrackConfig:
    """Flag combination for Track A (LLM routing) and Track B (agent loop)."""

    name: str
    track_a: bool
    track_b: bool

    @property
    def label(self) -> str:
        a = "on" if self.track_a else "off"
        b = "on" if self.track_b else "off"
        return f"track_a={a},track_b={b}"

    def env(self) -> dict[str, str]:
        env = dict(os.environ)
        env["ENABLE_LLM_ROUTING"] = "true" if self.track_a else "false"
        env["ENABLE_AGENT_LOOP"] = "true" if self.track_b else "false"
        return env


ALL_CONFIGS: tuple[TrackConfig, ...] = (
    TrackConfig("off_off", False, False),
    TrackConfig("a_only", True, False),
    TrackConfig("b_only", False, True),
    TrackConfig("a_and_b", True, True),
)


CSV_COLUMNS: tuple[str, ...] = (
    "id",
    "suite",
    "description",
    "type",
    "track_a",
    "track_b",
    "config",
    "query",
    "answer",
    "passed",
    "status",
    "duration_s",
    "error",
    "details",
    "timestamp",
)


def central_report_path(output_dir: Path | None = None, now: datetime | None = None) -> Path:
    """Return a timestamped JSONL path for a central test run."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%d_%H%M%S")
    return (output_dir or (REPO / "outputs")) / f"central_test_report_{stamp}.jsonl"


def central_csv_path(jsonl_path: Path) -> Path:
    """Return the companion CSV path for a central JSONL report."""
    return jsonl_path.with_suffix(".csv")


def write_csv_report(csv_path: Path, records: list[dict]) -> Path:
    """Write all central test records (including SUMMARY) to a UTF-8 CSV file."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for rec in records:
            row = dict(rec)
            if isinstance(row.get("details"), (dict, list)):
                row["details"] = json.dumps(row["details"], ensure_ascii=False)
            writer.writerow(row)
    return csv_path


def append_record(path: Path, record: dict) -> None:
    """Append one JSON record as a line to the central JSONL report."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _make_record(
    *,
    record_id: str,
    suite: str,
    description: str,
    record_type: str,
    cfg: TrackConfig,
    passed: bool | None,
    status: str,
    duration_s: float = 0.0,
    error: str | None = None,
    query: str | None = None,
    answer: str | None = None,
    details: dict | None = None,
) -> dict:
    return {
        "id": record_id,
        "suite": suite,
        "description": description,
        "type": record_type,
        "track_a": cfg.track_a,
        "track_b": cfg.track_b,
        "config": cfg.label,
        "query": query,
        "answer": answer,
        "passed": passed,
        "status": status,
        "duration_s": round(duration_s, 3),
        "error": error,
        "details": details,
        "timestamp": _now_iso(),
    }


def _run_subprocess(
    cmd: list[str],
    *,
    env: dict[str, str],
    timeout: int,
) -> tuple[subprocess.CompletedProcess[str] | None, str | None]:
    """Run a subprocess with timeout handling, returning (proc, timeout_error)."""
    try:
        proc = subprocess.run(
            cmd,
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return proc, None
    except subprocess.TimeoutExpired as exc:
        tail = (exc.stderr or exc.stdout or "")
        if isinstance(tail, bytes):
            tail = tail.decode("utf-8", errors="replace")
        tail = tail.strip()[-500:]
        msg = f"timed out after {timeout}s"
        return None, f"{msg}: {tail}" if tail else msg


def _record_all(report_path: Path, records: list[dict]) -> list[dict]:
    for rec in records:
        append_record(report_path, rec)
    return records


def parse_junit_xml(xml_path: Path, suite: str, cfg: TrackConfig) -> list[dict]:
    """Parse pytest JUnit XML into per-testcase JSONL records."""
    if not xml_path.exists():
        return []
    tree = ET.parse(xml_path)
    records: list[dict] = []
    for tc in tree.getroot().iter("testcase"):
        classname = tc.attrib.get("classname", "")
        name = tc.attrib.get("name", "")
        node_id = f"{classname}::{name}" if classname else name
        dur = float(tc.attrib.get("time", "0") or 0.0)

        failure = tc.find("failure")
        error_el = tc.find("error")
        skipped = tc.find("skipped")
        if failure is not None:
            status, passed = "failed", False
            err = (failure.attrib.get("message") or failure.text or "failed").strip()
        elif error_el is not None:
            status, passed = "error", False
            err = (error_el.attrib.get("message") or error_el.text or "error").strip()
        elif skipped is not None:
            status, passed = "skipped", True
            err = (skipped.attrib.get("message") or skipped.text or "skipped").strip()
        else:
            status, passed, err = "passed", True, None

        records.append(
            _make_record(
                record_id=node_id,
                suite=suite,
                description=f"{suite} test case",
                record_type="pytest",
                cfg=cfg,
                passed=passed,
                status=status,
                duration_s=dur,
                error=err,
            )
        )
    return records


def run_import_smoke(report_path: Path, cfg: TrackConfig) -> list[dict]:
    """Run `from shiokmart import *` smoke check."""
    t0 = time.monotonic()
    proc, timeout_err = _run_subprocess(
        [sys.executable, "-c", "from shiokmart import *"],
        env=cfg.env(),
        timeout=60,
    )
    if timeout_err is not None or proc is None:
        rec = _make_record(
            record_id="import_smoke::shiokmart",
            suite="import_smoke",
            description="from shiokmart import *",
            record_type="smoke",
            cfg=cfg,
            passed=False,
            status="error",
            duration_s=time.monotonic() - t0,
            error=timeout_err,
        )
        return _record_all(report_path, [rec])

    ok = proc.returncode == 0
    rec = _make_record(
        record_id="import_smoke::shiokmart",
        suite="import_smoke",
        description="from shiokmart import *",
        record_type="smoke",
        cfg=cfg,
        passed=ok,
        status="passed" if ok else "failed",
        duration_s=time.monotonic() - t0,
        error=None if ok else (proc.stderr or proc.stdout).strip(),
    )
    return _record_all(report_path, [rec])


def run_pytest_offline(report_path: Path, cfg: TrackConfig) -> list[dict]:
    """Run offline pytest suite and emit one JSONL record per test case."""
    has_mock = importlib.util.find_spec("pytest_mock") is not None
    with tempfile.TemporaryDirectory() as tmp:
        xml_path = Path(tmp) / "pytest.xml"
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            "tests/",
            "--ignore=tests/test_golden.py",
            "--ignore=tests/test_mysql_integration.py",
            f"--junitxml={xml_path}",
            "-q",
        ]
        if not has_mock:
            cmd.append("--ignore=tests/test_refund_eligibility_check.py")

        t0 = time.monotonic()
        proc, timeout_err = _run_subprocess(cmd, env=cfg.env(), timeout=300)
        if timeout_err is not None or proc is None:
            records = [
                _make_record(
                    record_id="pytest_offline::runner",
                    suite="pytest_offline",
                    description="pytest offline suite",
                    record_type="pytest",
                    cfg=cfg,
                    passed=False,
                    status="error",
                    duration_s=time.monotonic() - t0,
                    error=timeout_err,
                )
            ]
        else:
            records = parse_junit_xml(xml_path, "pytest_offline", cfg)
            if not records:
                ok = proc.returncode == 0
                records = [
                    _make_record(
                        record_id="pytest_offline::runner",
                        suite="pytest_offline",
                        description="pytest offline suite",
                        record_type="pytest",
                        cfg=cfg,
                        passed=ok,
                        status="passed" if ok else "error",
                        duration_s=time.monotonic() - t0,
                        error=None if ok else (proc.stderr or proc.stdout).strip()[-1000:],
                    )
                ]
        if not has_mock:
            records.append(
                _make_record(
                    record_id="tests/test_refund_eligibility_check.py",
                    suite="pytest_offline",
                    description="skipped because pytest-mock is not installed in active env",
                    record_type="pytest",
                    cfg=cfg,
                    passed=True,
                    status="skipped",
                    error="pytest-mock not installed",
                )
            )
    return _record_all(report_path, records)


def run_scripts_tests(report_path: Path, cfg: TrackConfig) -> list[dict]:
    """Run all standalone scripts/test_*.py scripts."""
    scripts = sorted((REPO / "scripts").glob("test_*.py"))
    records: list[dict] = []
    for script in scripts:
        t0 = time.monotonic()
        proc, timeout_err = _run_subprocess(
            [sys.executable, str(script)],
            env=cfg.env(),
            timeout=120,
        )
        if timeout_err is not None or proc is None:
            records.append(
                _make_record(
                    record_id=f"scripts/{script.name}",
                    suite="scripts_tests",
                    description=f"script test {script.name}",
                    record_type="script",
                    cfg=cfg,
                    passed=False,
                    status="error",
                    duration_s=time.monotonic() - t0,
                    error=timeout_err,
                )
            )
            continue
        ok = proc.returncode == 0
        records.append(
            _make_record(
                record_id=f"scripts/{script.name}",
                suite="scripts_tests",
                description=f"script test {script.name}",
                record_type="script",
                cfg=cfg,
                passed=ok,
                status="passed" if ok else "failed",
                duration_s=time.monotonic() - t0,
                error=None if ok else (proc.stderr or proc.stdout).strip()[-1000:],
            )
        )
    return _record_all(report_path, records)


def run_mysql_integration(report_path: Path, cfg: TrackConfig, skip_reason: str | None) -> list[dict]:
    """Run MySQL integration suite (or record skipped when skip_reason is set)."""
    if skip_reason:
        rec = _make_record(
            record_id="tests/test_mysql_integration.py",
            suite="mysql_integration",
            description="MySQL integration suite",
            record_type="integration",
            cfg=cfg,
            passed=True,
            status="skipped",
            error=skip_reason,
        )
        return _record_all(report_path, [rec])

    env = cfg.env()
    env["RUN_MYSQL_INTEGRATION"] = "1"
    t0 = time.monotonic()
    proc, timeout_err = _run_subprocess(
        [sys.executable, "-m", "unittest", "tests.test_mysql_integration", "-v"],
        env=env,
        timeout=300,
    )
    if timeout_err is not None or proc is None:
        rec = _make_record(
            record_id="tests/test_mysql_integration.py",
            suite="mysql_integration",
            description="MySQL integration suite",
            record_type="integration",
            cfg=cfg,
            passed=False,
            status="error",
            duration_s=time.monotonic() - t0,
            error=timeout_err,
        )
        return _record_all(report_path, [rec])

    ok = proc.returncode == 0
    rec = _make_record(
        record_id="tests/test_mysql_integration.py",
        suite="mysql_integration",
        description="MySQL integration suite",
        record_type="integration",
        cfg=cfg,
        passed=ok,
        status="passed" if ok else "failed",
        duration_s=time.monotonic() - t0,
        error=None if ok else (proc.stderr or proc.stdout).strip()[-1500:],
    )
    return _record_all(report_path, [rec])


def ingest_golden_jsonl(golden_path: Path, cfg: TrackConfig) -> list[dict]:
    """Convert lines from a golden_results_*.jsonl file into central report records."""
    records: list[dict] = []
    for line in golden_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        passed = bool(item.get("passed"))
        records.append(
            _make_record(
                record_id=item["id"],
                suite="golden_cases",
                description=item.get("description", ""),
                record_type=item.get("type", "golden"),
                cfg=cfg,
                passed=passed,
                status="passed" if passed else "failed",
                error=item.get("error"),
                query=item.get("query"),
                answer=item.get("answer"),
            )
        )
    return records


def run_golden_suite(report_path: Path, cfg: TrackConfig, skip_reason: str | None) -> list[dict]:
    """Run tests.test_golden and ingest its generated JSONL into the central report."""
    if skip_reason:
        rec = _make_record(
            record_id="tests/test_golden.py",
            suite="golden_cases",
            description="Golden test suite (64 cases)",
            record_type="golden",
            cfg=cfg,
            passed=True,
            status="skipped",
            error=skip_reason,
        )
        return _record_all(report_path, [rec])

    outputs_dir = REPO / "outputs"
    before = set(outputs_dir.glob("golden_results_*.jsonl")) if outputs_dir.exists() else set()
    t0 = time.monotonic()
    proc, timeout_err = _run_subprocess(
        [sys.executable, "-m", "unittest", "tests.test_golden", "-v"],
        env=cfg.env(),
        timeout=600,
    )
    dur = time.monotonic() - t0
    if timeout_err is not None or proc is None:
        rec = _make_record(
            record_id="tests/test_golden.py",
            suite="golden_cases",
            description="Golden test suite runner",
            record_type="golden",
            cfg=cfg,
            passed=False,
            status="error",
            duration_s=dur,
            error=timeout_err,
        )
        return _record_all(report_path, [rec])

    after = set(outputs_dir.glob("golden_results_*.jsonl")) if outputs_dir.exists() else set()
    created = sorted(after - before)

    records: list[dict] = []
    if created:
        records.extend(ingest_golden_jsonl(created[-1], cfg))
    if not records or (proc.returncode != 0 and all(r["passed"] for r in records)):
        ok = proc.returncode == 0
        records.append(
            _make_record(
                record_id="tests/test_golden.py",
                suite="golden_cases",
                description="Golden test suite runner",
                record_type="golden",
                cfg=cfg,
                passed=ok,
                status="passed" if ok else "error",
                duration_s=dur,
                error=None if ok else (proc.stderr or proc.stdout).strip()[-1500:],
            )
        )
    return _record_all(report_path, records)


_FOUNDER_RUNNER_SNIPPET = """
import json, sqlite3, sys, tempfile, time, uuid
from pathlib import Path
from langgraph.checkpoint.sqlite import SqliteSaver
from shiokmart.backend import build_chatbot, safe_message

cases = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
out_path = Path(sys.argv[2])
with tempfile.TemporaryDirectory() as tmp:
    conn = sqlite3.connect(Path(tmp) / "fb.sqlite", check_same_thread=False)
    graph = build_chatbot(SqliteSaver(conn))
    results = []
    try:
        for c in cases:
            t0 = time.monotonic()
            tid = str(uuid.uuid4())
            try:
                res = graph.invoke({"messages": [safe_message(c["query"])]}, {"configurable": {"thread_id": tid}})
                results.append({
                    "id": c["id"],
                    "topic": c["topic"],
                    "query": c["query"],
                    "answer": res.get("answer", ""),
                    "outcome": res.get("outcome"),
                    "sources": res.get("sources"),
                    "passed": res.get("outcome") != "error",
                    "error": None,
                    "duration_s": time.monotonic() - t0,
                })
            except Exception as exc:
                results.append({
                    "id": c["id"],
                    "topic": c["topic"],
                    "query": c["query"],
                    "answer": None,
                    "outcome": "error",
                    "sources": None,
                    "passed": False,
                    "error": f"{type(exc).__name__}: {exc}",
                    "duration_s": time.monotonic() - t0,
                })
    finally:
        conn.close()
out_path.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
"""


def run_founder_brief(report_path: Path, cfg: TrackConfig, skip_reason: str | None) -> list[dict]:
    """Run the 20 founder-brief customer questions under one Track A/B config."""
    if skip_reason:
        rec = _make_record(
            record_id="tests/founder_brief_cases.json",
            suite="founder_brief_20",
            description="20 founder-brief customer questions",
            record_type="founder_brief",
            cfg=cfg,
            passed=True,
            status="skipped",
            error=skip_reason,
        )
        return _record_all(report_path, [rec])

    if not FOUNDER_BRIEF_DATASET.exists():
        rec = _make_record(
            record_id="tests/founder_brief_cases.json",
            suite="founder_brief_20",
            description="20 founder-brief customer questions",
            record_type="founder_brief",
            cfg=cfg,
            passed=False,
            status="error",
            error=f"missing dataset: {FOUNDER_BRIEF_DATASET}",
        )
        return _record_all(report_path, [rec])

    with tempfile.TemporaryDirectory() as tmp:
        out_json = Path(tmp) / "founder_out.json"
        t0 = time.monotonic()
        proc, timeout_err = _run_subprocess(
            [sys.executable, "-c", _FOUNDER_RUNNER_SNIPPET, str(FOUNDER_BRIEF_DATASET), str(out_json)],
            env=cfg.env(),
            timeout=600,
        )
        if timeout_err is not None or proc is None:
            rec = _make_record(
                record_id="tests/founder_brief_cases.json",
                suite="founder_brief_20",
                description="20 founder-brief customer questions",
                record_type="founder_brief",
                cfg=cfg,
                passed=False,
                status="error",
                duration_s=time.monotonic() - t0,
                error=timeout_err,
            )
            return _record_all(report_path, [rec])
        if proc.returncode != 0 or not out_json.exists():
            rec = _make_record(
                record_id="tests/founder_brief_cases.json",
                suite="founder_brief_20",
                description="20 founder-brief customer questions",
                record_type="founder_brief",
                cfg=cfg,
                passed=False,
                status="error",
                duration_s=time.monotonic() - t0,
                error=(proc.stderr or proc.stdout).strip()[-1500:],
            )
            return _record_all(report_path, [rec])

        items = json.loads(out_json.read_text(encoding="utf-8"))
        records = []
        for item in items:
            errored = not bool(item.get("passed")) or item.get("outcome") == "error"
            records.append(
                _make_record(
                    record_id=item["id"],
                    suite="founder_brief_20",
                    description=item["topic"],
                    record_type="founder_brief",
                    cfg=cfg,
                    passed=False if errored else None,
                    status="failed" if errored else "needs_review",
                    duration_s=item.get("duration_s", 0.0),
                    error=item.get("error"),
                    query=item["query"],
                    answer=item.get("answer"),
                    details={"outcome": item.get("outcome"), "sources": item.get("sources")},
                )
            )
        return _record_all(report_path, records)


def ingest_eval_track_b_json(eval_path: Path, cfg: TrackConfig) -> list[dict]:
    """Convert per-case results from outputs/eval_track_b_*.json into informational records."""
    payload = json.loads(eval_path.read_text(encoding="utf-8"))
    records: list[dict] = []
    for run_entry in payload.get("runs", []):
        run_idx = run_entry.get("run")
        for case in run_entry.get("cases", []):
            passed = bool(case.get("passed"))
            records.append(
                _make_record(
                    record_id=f"run{run_idx}:{case['id']}",
                    suite="eval_track_b",
                    description=f"Track B eval ({case.get('category', 'normal')}, run {run_idx})",
                    record_type=case.get("category", "eval_live"),
                    cfg=cfg,
                    passed=passed,
                    status="info",
                    query=case.get("query"),
                    answer=case.get("answer"),
                    details={
                        "run": run_idx,
                        "turns": case.get("turns"),
                        "outcome": case.get("outcome"),
                        "case_passed": passed,
                    },
                )
            )
    return records


def run_eval_track_b(report_path: Path, cfg: TrackConfig, live: bool, skip_mysql: bool) -> list[dict]:
    """Run Track B 50-normal / 15-multi-step eval gate (dry-run always; 3x live if enabled)."""
    if not EVAL_TRACK_B_SCRIPT.exists():
        rec = _make_record(
            record_id="scripts/eval_track_b.py",
            suite="eval_track_b",
            description="Track B eval gate script",
            record_type="eval",
            cfg=cfg,
            passed=True,
            status="skipped",
            error="scripts/eval_track_b.py not present on this branch",
        )
        return _record_all(report_path, [rec])

    records: list[dict] = []
    t0 = time.monotonic()
    dry, dry_timeout_err = _run_subprocess(
        [sys.executable, str(EVAL_TRACK_B_SCRIPT), "--dry-run"],
        env=cfg.env(),
        timeout=120,
    )
    if dry_timeout_err is not None or dry is None:
        records.append(
            _make_record(
                record_id="eval_track_b::dry_run",
                suite="eval_track_b",
                description="50-normal / 15-multi-step dataset + guardrail dry-run",
                record_type="eval_dry_run",
                cfg=cfg,
                passed=False,
                status="error",
                duration_s=time.monotonic() - t0,
                error=dry_timeout_err,
            )
        )
    else:
        dry_ok = dry.returncode == 0
        records.append(
            _make_record(
                record_id="eval_track_b::dry_run",
                suite="eval_track_b",
                description="50-normal / 15-multi-step dataset + guardrail dry-run",
                record_type="eval_dry_run",
                cfg=cfg,
                passed=dry_ok,
                status="passed" if dry_ok else "failed",
                duration_s=time.monotonic() - t0,
                error=None if dry_ok else (dry.stderr or dry.stdout).strip()[-1000:],
                details={"stdout": dry.stdout.strip()},
            )
        )

    if live and cfg.track_b and not skip_mysql:
        outputs_dir = REPO / "outputs"
        before = set(outputs_dir.glob("eval_track_b_*.json")) if outputs_dir.exists() else set()
        t1 = time.monotonic()
        live_proc, live_timeout_err = _run_subprocess(
            [sys.executable, str(EVAL_TRACK_B_SCRIPT), "--runs", "3"],
            env=cfg.env(),
            timeout=1200,
        )
        dur = time.monotonic() - t1
        if live_timeout_err is not None or live_proc is None:
            records.append(
                _make_record(
                    record_id="eval_track_b::live_3x",
                    suite="eval_track_b",
                    description="50-normal / 15-multi-step 3x live gate",
                    record_type="eval_live",
                    cfg=cfg,
                    passed=False,
                    status="error",
                    duration_s=dur,
                    error=live_timeout_err,
                )
            )
            return _record_all(report_path, records)

        after = set(outputs_dir.glob("eval_track_b_*.json")) if outputs_dir.exists() else set()
        created = sorted(after - before)
        live_ok = live_proc.returncode == 0
        if created:
            records.extend(ingest_eval_track_b_json(created[-1], cfg))
            raw_eval = json.loads(created[-1].read_text(encoding="utf-8"))
            details = {
                "worst_false_refusals": raw_eval.get("worst_false_refusals"),
                "worst_normal_pct": raw_eval.get("worst_normal_pct"),
                "worst_multi_pct": raw_eval.get("worst_multi_pct"),
                "runs": [
                    {k: v for k, v in r.items() if k != "cases"}
                    for r in raw_eval.get("runs", [])
                ],
            }
        else:
            details = {"stdout": live_proc.stdout.strip()}
        records.append(
            _make_record(
                record_id="eval_track_b::live_3x",
                suite="eval_track_b",
                description="50-normal / 15-multi-step 3x live gate",
                record_type="eval_live",
                cfg=cfg,
                passed=live_ok,
                status="passed" if live_ok else "failed",
                duration_s=dur,
                error=None if live_ok else (live_proc.stderr or live_proc.stdout).strip()[-1000:],
                details=details,
            )
        )
    else:
        reason = "requires --live and Track B enabled (without --skip-mysql)"
        records.append(
            _make_record(
                record_id="eval_track_b::live_3x",
                suite="eval_track_b",
                description="50-normal / 15-multi-step 3x live gate",
                record_type="eval_live",
                cfg=cfg,
                passed=True,
                status="skipped",
                error=reason,
            )
        )
    return _record_all(report_path, records)


def build_summary(records: list[dict], *, strict: bool = False) -> dict:
    """Aggregate pass/fail/skip/error/info/needs_review counts overall, by suite, and by config."""
    by_suite: dict[str, dict[str, int]] = {}
    by_config: dict[str, dict[str, int]] = {}
    base_counts = {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "error": 0, "info": 0, "needs_review": 0}
    totals = dict(base_counts)

    for rec in records:
        st = rec["status"]
        totals["total"] += 1
        totals[st] = totals.get(st, 0) + 1
        for bucket, key in ((by_suite, rec["suite"]), (by_config, rec["config"])):
            entry = bucket.setdefault(key, dict(base_counts))
            entry["total"] += 1
            entry[st] = entry.get(st, 0) + 1

    all_ok = totals["failed"] == 0 and totals["error"] == 0 and (not strict or totals["skipped"] == 0)
    return {
        "id": "SUMMARY",
        "suite": "summary",
        "description": "Central test report summary",
        "type": "summary",
        "track_a": None,
        "track_b": None,
        "config": "all",
        "passed": all_ok,
        "status": "passed" if all_ok else "failed",
        "details": {"totals": totals, "by_suite": by_suite, "by_config": by_config, "strict": strict},
        "timestamp": _now_iso(),
    }


def select_configs(matrix: str) -> tuple[TrackConfig, ...]:
    """Return Track A/B configurations for 'offline' or 'all'."""
    return ALL_CONFIGS if matrix == "all" else (ALL_CONFIGS[0],)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run ShiokMart tests into one central timestamped JSONL/CSV.")
    parser.add_argument("--matrix", choices=["offline", "all"], default="offline")
    parser.add_argument("--live", action="store_true", help="Run live LLM & MySQL suites (MySQL, golden, founder_brief, eval_track_b --runs 3)")
    parser.add_argument("--skip-mysql", action="store_true", help="Skip MySQL/DB-dependent suites even when --live is set")
    parser.add_argument("--skip-scripts", action="store_true", help="Skip scripts/test_*.py")
    parser.add_argument("--strict", action="store_true", help="Fail (exit 1) if any suite or test case is skipped")
    parser.add_argument("--output", type=Path, default=None, help="Custom JSONL output path (truncated if it exists)")
    args = parser.parse_args(argv)

    report_path = args.output or central_report_path()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("", encoding="utf-8")

    configs = select_configs(args.matrix)
    baseline = configs[0]
    if not args.live:
        live_skip_reason: str | None = "requires --live"
    elif args.skip_mysql:
        live_skip_reason = "skipped via --skip-mysql"
    else:
        live_skip_reason = None

    all_records: list[dict] = []
    all_records.extend(run_import_smoke(report_path, baseline))
    all_records.extend(run_pytest_offline(report_path, baseline))
    if not args.skip_scripts:
        all_records.extend(run_scripts_tests(report_path, baseline))
    all_records.extend(run_mysql_integration(report_path, baseline, live_skip_reason))

    for cfg in configs:
        run_golden_for_cfg = cfg == baseline or args.live
        if run_golden_for_cfg:
            all_records.extend(run_golden_suite(report_path, cfg, live_skip_reason))
        run_fb_for_cfg = cfg == baseline or args.live
        if run_fb_for_cfg:
            all_records.extend(run_founder_brief(report_path, cfg, live_skip_reason))
        if cfg.track_b or cfg == baseline:
            all_records.extend(run_eval_track_b(report_path, cfg, args.live, args.skip_mysql))

    summary = build_summary(all_records, strict=args.strict)
    append_record(report_path, summary)
    csv_path = write_csv_report(central_csv_path(report_path), all_records + [summary])
    totals = summary["details"]["totals"]
    print(f"Central JSONL report written: {report_path}")
    print(f"Central CSV report written: {csv_path}")
    print(
        f"Summary: status={summary['status']} | passed={totals['passed']} "
        f"failed={totals['failed']} error={totals['error']} skipped={totals['skipped']} "
        f"info={totals['info']} needs_review={totals['needs_review']}"
    )
    print(json.dumps(totals, indent=2))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
