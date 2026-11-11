"""Token usage and cost monitoring for ShiokMart LLM calls.

Provides functions to track, aggregate, and report on LLM token consumption
and API costs across threads, sessions, and time periods.

All data persists in outputs/traces.sqlite (llm_calls and requests tables).
"""

import csv
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from shiokmart.config import settings


def cost_by_thread(thread_id: str) -> dict[str, Any]:
    """Aggregate token usage and cost for a specific conversation thread.

    Args:
        thread_id: Unique thread ID from Streamlit session state.

    Returns:
        dict with keys: thread_id, request_count, input_tokens, output_tokens,
        cost_usd, first_request_at, last_request_at, tools_used.
    """
    if not settings.trace_file.exists():
        return {
            "thread_id": thread_id,
            "request_count": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_usd": "0.00",
            "first_request_at": None,
            "last_request_at": None,
            "tools_used": [],
        }

    with closing(sqlite3.connect(settings.trace_file)) as connection, connection:
        # Check if requests table exists
        table_exists = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='requests'"
        ).fetchone()
        if not table_exists:
            return {
                "thread_id": thread_id,
                "request_count": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cost_usd": "0.00",
                "first_request_at": None,
                "last_request_at": None,
                "tools_used": [],
            }

        row = connection.execute(
            "SELECT COUNT(*), COALESCE(SUM(input_tokens), 0), "
            "COALESCE(SUM(output_tokens), 0), "
            "MIN(created_at), MAX(created_at) FROM requests WHERE thread_id = ?",
            (thread_id,),
        ).fetchone()

        cost_rows = connection.execute(
            "SELECT cost_usd FROM requests WHERE thread_id = ? AND cost_usd IS NOT NULL AND cost_usd != ''",
            (thread_id,),
        ).fetchall()

        tools = connection.execute(
            "SELECT DISTINCT tool FROM requests WHERE thread_id = ? AND tool != '' ORDER BY tool",
            (thread_id,),
        ).fetchall()

    total_cost = sum((Decimal(str(r[0])) for r in cost_rows), Decimal("0.00"))
    return {
        "thread_id": thread_id,
        "request_count": row[0] if row else 0,
        "input_tokens": row[1] if row else 0,
        "output_tokens": row[2] if row else 0,
        "cost_usd": str(total_cost),
        "first_request_at": datetime.fromtimestamp(row[3]).isoformat() if row and row[3] else None,
        "last_request_at": datetime.fromtimestamp(row[4]).isoformat() if row and row[4] else None,
        "tools_used": [t[0] for t in tools],
    }


def cost_by_session(session_id: str | None = None) -> dict[str, Any]:
    """Aggregate token usage and cost across all threads in a session.

    Args:
        session_id: Optional session identifier. If None, returns all-time totals.

    Returns:
        dict with keys: session_id (or "all"), thread_count, request_count,
        input_tokens, output_tokens, cost_usd, threads.
    """
    if not settings.trace_file.exists():
        return {
            "session_id": session_id or "all",
            "thread_count": 0,
            "request_count": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_usd": "0.00",
            "threads": [],
        }

    with closing(sqlite3.connect(settings.trace_file)) as connection, connection:
        table_exists = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='requests'"
        ).fetchone()
        if not table_exists:
            return {
                "session_id": session_id or "all",
                "thread_count": 0,
                "request_count": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cost_usd": "0.00",
                "threads": [],
            }

        threads = connection.execute(
            "SELECT DISTINCT thread_id FROM requests WHERE thread_id IS NOT NULL "
            "ORDER BY thread_id"
        ).fetchall()

        row = connection.execute(
            "SELECT COUNT(*), COALESCE(SUM(input_tokens), 0), "
            "COALESCE(SUM(output_tokens), 0) "
            "FROM requests"
        ).fetchone()

        cost_rows = connection.execute(
            "SELECT cost_usd FROM requests WHERE cost_usd IS NOT NULL AND cost_usd != ''"
        ).fetchall()

    thread_list = []
    for thread_id_row in threads:
        thread_id = thread_id_row[0]
        if thread_id:
            thread_list.append(cost_by_thread(thread_id))

    total_cost = sum((Decimal(str(r[0])) for r in cost_rows), Decimal("0.00"))
    return {
        "session_id": session_id or "all",
        "thread_count": len(thread_list),
        "request_count": row[0] if row else 0,
        "input_tokens": row[1] if row else 0,
        "output_tokens": row[2] if row else 0,
        "cost_usd": str(total_cost),
        "threads": thread_list,
    }


def cost_trend(days: int = 7) -> list[dict[str, Any]]:
    """Daily token usage and cost trend over the past N days.

    Args:
        days: Number of past days to include in trend (default 7).

    Returns:
        List of dicts with keys: date, request_count, input_tokens, output_tokens, cost_usd.
        Most recent day is last in list.
    """
    if not settings.trace_file.exists():
        return []

    with closing(sqlite3.connect(settings.trace_file)) as connection, connection:
        table_exists = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='requests'"
        ).fetchone()
        if not table_exists:
            return []

        rows = connection.execute(
            "SELECT DATE(DATETIME(created_at, 'unixepoch', 'localtime')) as day, "
            "COUNT(*), COALESCE(SUM(input_tokens), 0), COALESCE(SUM(output_tokens), 0), "
            "COALESCE(SUM(cost_usd), '0') FROM requests "
            "WHERE created_at >= ? GROUP BY day ORDER BY day",
            (datetime.now().timestamp() - (days * 86400),),
        ).fetchall()

    return [
        {
            "date": row[0],
            "request_count": row[1],
            "input_tokens": row[2],
            "output_tokens": row[3],
            "cost_usd": str(Decimal(row[4]) if row[4] else "0"),
        }
        for row in rows
    ]


def get_budget_status(budget_usd: Decimal | float | str, spent_usd: Decimal | float | str | None = None) -> dict[str, Any]:
    """Compare current spending against API budget.

    Args:
        budget_usd: Total API budget in USD.
        spent_usd: Current spending in USD. If None, fetches from trace DB.

    Returns:
        dict with keys: budget_usd, spent_usd, remaining_usd, percent_used,
        status (ok/warning/critical), forecasted_daily_rate, days_until_exhausted.
    """
    budget = Decimal(str(budget_usd))

    if spent_usd is None:
        summary = spend_summary()
        spent = Decimal(summary.get("cost_usd", "0"))
    else:
        spent = Decimal(str(spent_usd))

    if spent > budget:
        spent = budget  # Cap at budget to avoid negative remaining

    remaining = budget - spent
    percent_used = (spent / budget * 100) if budget > 0 else 0
    status = "ok" if percent_used < 50 else ("warning" if percent_used < 90 else "critical")

    # Estimate daily rate from trend
    trend = cost_trend(days=7)
    daily_costs = [Decimal(t["cost_usd"]) for t in trend if t["cost_usd"] != "0"]
    avg_daily = (sum(daily_costs) / len(daily_costs)) if daily_costs else Decimal("0")
    days_until_exhausted = (remaining / avg_daily) if avg_daily > 0 else None

    return {
        "budget_usd": str(budget),
        "spent_usd": str(spent),
        "remaining_usd": str(remaining),
        "percent_used": round(float(percent_used), 1),
        "status": status,
        "forecasted_daily_rate": str(avg_daily),
        "days_until_exhausted": round(float(days_until_exhausted), 1) if days_until_exhausted else None,
    }


def export_usage_report(format: str = "csv", output_path: Path | str | None = None) -> str:
    """Export usage report in CSV or JSON format.

    Args:
        format: 'csv' or 'json' (default 'csv').
        output_path: Optional file path to save report. If None, returns as string.

    Returns:
        Report content as string (CSV or JSON).
        If output_path provided, also writes to file and returns path.
    """
    if not settings.trace_file.exists():
        if format.lower() == "json":
            return json.dumps({"error": "No trace database found"}, indent=2)
        return "error,No trace database found\n"

    with closing(sqlite3.connect(settings.trace_file)) as connection, connection:
        table_exists = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='requests'"
        ).fetchone()
        if not table_exists:
            if format.lower() == "json":
                return json.dumps({"error": "No requests table found"}, indent=2)
            return "error,No requests table found\n"

        rows = connection.execute(
            "SELECT created_at, thread_id, intent, tool, outcome, latency_ms, "
            "tool_latency_ms, input_tokens, output_tokens, cost_usd, request_id "
            "FROM requests ORDER BY created_at DESC"
        ).fetchall()

    if format.lower() == "json":
        data = [
            {
                "timestamp": datetime.fromtimestamp(row[0]).isoformat() if row[0] else None,
                "thread_id": row[1],
                "intent": row[2],
                "tool": row[3],
                "outcome": row[4],
                "latency_ms": row[5],
                "tool_latency_ms": row[6],
                "input_tokens": row[7],
                "output_tokens": row[8],
                "cost_usd": row[9],
                "request_id": row[10],
            }
            for row in rows
        ]
        content = json.dumps(data, indent=2)
    else:  # CSV
        import io
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "timestamp",
                "thread_id",
                "intent",
                "tool",
                "outcome",
                "latency_ms",
                "tool_latency_ms",
                "input_tokens",
                "output_tokens",
                "cost_usd",
                "request_id",
            ]
        )
        for row in rows:
            writer.writerow(
                [
                    datetime.fromtimestamp(row[0]).isoformat() if row[0] else "",
                    row[1] or "",
                    row[2] or "",
                    row[3] or "",
                    row[4] or "",
                    row[5] or "",
                    row[6] or "",
                    row[7] or "",
                    row[8] or "",
                    row[9] or "",
                    row[10] or "",
                ]
            )
        content = output.getvalue()

    if output_path:
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(content)
        return str(output_file)

    return content


def spend_summary() -> dict[str, object]:
    """Total token usage and cost across all time (read-only summary).

    DEPRECATED: Use cost_by_session() for new code.
    Kept for backward compatibility with existing app.py code.

    Returns:
        dict with keys: requests, input_tokens, output_tokens, cost_usd, reserved_calls.
    """
    if not settings.trace_file.exists():
        return {"requests": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": "0.00", "reserved_calls": 0}

    with closing(sqlite3.connect(settings.trace_file)) as connection, connection:
        # Try to get from requests table
        table_exists = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='requests'"
        ).fetchone()
        if table_exists:
            row = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(input_tokens), 0), "
                "COALESCE(SUM(output_tokens), 0) FROM requests"
            ).fetchone()
        else:
            row = (0, 0, 0)

        # Get cost from llm_calls table if it exists
        has_llm = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='llm_calls'"
        ).fetchone()
        calls = (
            connection.execute("SELECT input_tokens, output_tokens, cost_usd, status FROM llm_calls").fetchall()
            if has_llm
            else []
        )

    return {
        "requests": row[0],
        "input_tokens": sum(call[0] for call in calls) if calls else 0,
        "output_tokens": sum(call[1] for call in calls) if calls else 0,
        "cost_usd": str(sum((Decimal(str(call[2])) for call in calls), Decimal("0.00"))),
        "reserved_calls": sum(1 for call in calls if call[3] != "completed") if calls else 0,
    }
