"""Unit tests for token tracking and cost monitoring."""

import sqlite3
import tempfile
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

from shiokmart.monitoring import (
    cost_by_session,
    cost_by_thread,
    cost_trend,
    export_usage_report,
    get_budget_status,
    spend_summary,
)


@pytest.fixture
def temp_db():
    """Create a temporary SQLite database for testing."""
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as f:
        db_path = Path(f.name)

    # Create test tables
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE llm_calls ("
        "id TEXT PRIMARY KEY, model TEXT, status TEXT, "
        "input_tokens INTEGER, output_tokens INTEGER, cost_usd TEXT)"
    )
    conn.execute(
        "CREATE TABLE requests ("
        "id INTEGER PRIMARY KEY, created_at REAL, thread_id TEXT, intent TEXT, "
        "tool TEXT, outcome TEXT, latency_ms REAL, tool_latency_ms REAL, "
        "input_tokens INTEGER, output_tokens INTEGER, cost_usd TEXT, request_id TEXT)"
    )
    conn.commit()
    conn.close()

    yield db_path

    # Cleanup
    db_path.unlink(missing_ok=True)


@pytest.fixture
def mock_settings(temp_db):
    """Mock the settings to use temporary database."""
    with patch("shiokmart.monitoring.settings") as mock:
        mock.trace_file = temp_db
        yield mock


def test_cost_by_thread_no_data(mock_settings):
    """Test cost_by_thread returns zeros when no data exists."""
    result = cost_by_thread("test-thread-1")
    assert result["thread_id"] == "test-thread-1"
    assert result["request_count"] == 0
    assert result["input_tokens"] == 0
    assert result["output_tokens"] == 0
    assert result["cost_usd"] == "0.00"


def test_cost_by_thread_with_data(mock_settings, temp_db):
    """Test cost_by_thread aggregates data for a specific thread."""
    conn = sqlite3.connect(str(temp_db))
    now = datetime.now().timestamp()
    conn.execute(
        "INSERT INTO requests (created_at, thread_id, intent, tool, outcome, "
        "latency_ms, tool_latency_ms, input_tokens, output_tokens, cost_usd, request_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (now, "thread-1", "product", "product_enquiry_tool", "found", 100, 50, 150, 75, "0.50", "req-1"),
    )
    conn.execute(
        "INSERT INTO requests (created_at, thread_id, intent, tool, outcome, "
        "latency_ms, tool_latency_ms, input_tokens, output_tokens, cost_usd, request_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (now + 10, "thread-1", "order", "order_enquiry_tool", "found", 200, 100, 100, 50, "0.30", "req-2"),
    )
    conn.commit()
    conn.close()

    result = cost_by_thread("thread-1")
    assert result["thread_id"] == "thread-1"
    assert result["request_count"] == 2
    assert result["input_tokens"] == 250  # 150 + 100
    assert result["output_tokens"] == 125  # 75 + 50
    assert result["cost_usd"] == "0.80"  # 0.50 + 0.30
    assert set(result["tools_used"]) == {"product_enquiry_tool", "order_enquiry_tool"}


def test_cost_by_thread_different_threads(mock_settings, temp_db):
    """Test cost_by_thread only sums data for specified thread."""
    conn = sqlite3.connect(str(temp_db))
    now = datetime.now().timestamp()
    # Thread 1
    conn.execute(
        "INSERT INTO requests (created_at, thread_id, intent, tool, outcome, "
        "latency_ms, tool_latency_ms, input_tokens, output_tokens, cost_usd, request_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (now, "thread-1", "product", "product_enquiry_tool", "found", 100, 50, 100, 50, "0.50", "req-1"),
    )
    # Thread 2
    conn.execute(
        "INSERT INTO requests (created_at, thread_id, intent, tool, outcome, "
        "latency_ms, tool_latency_ms, input_tokens, output_tokens, cost_usd, request_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (now, "thread-2", "order", "order_enquiry_tool", "found", 200, 100, 200, 100, "1.00", "req-2"),
    )
    conn.commit()
    conn.close()

    result1 = cost_by_thread("thread-1")
    assert result1["request_count"] == 1
    assert result1["input_tokens"] == 100

    result2 = cost_by_thread("thread-2")
    assert result2["request_count"] == 1
    assert result2["input_tokens"] == 200


def test_cost_by_session_all_time(mock_settings, temp_db):
    """Test cost_by_session aggregates across all threads."""
    conn = sqlite3.connect(str(temp_db))
    now = datetime.now().timestamp()
    for i in range(3):
        conn.execute(
            "INSERT INTO requests (created_at, thread_id, intent, tool, outcome, "
            "latency_ms, tool_latency_ms, input_tokens, output_tokens, cost_usd, request_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (now + i, f"thread-{i}", "product", "product_enquiry_tool", "found", 100, 50, 100, 50, "0.50", f"req-{i}"),
        )
    conn.commit()
    conn.close()

    result = cost_by_session()
    assert result["session_id"] == "all"
    assert result["thread_count"] == 3
    assert result["request_count"] == 3
    assert result["input_tokens"] == 300
    assert result["output_tokens"] == 150
    assert result["cost_usd"] == "1.50"


def test_cost_trend_no_data(mock_settings):
    """Test cost_trend returns empty list when no data."""
    result = cost_trend(days=7)
    assert result == []


def test_cost_trend_with_data(mock_settings, temp_db):
    """Test cost_trend groups by date correctly."""
    conn = sqlite3.connect(str(temp_db))
    now = datetime.now().timestamp()
    # Add data for today and yesterday
    for i in range(2):
        conn.execute(
            "INSERT INTO requests (created_at, thread_id, intent, tool, outcome, "
            "latency_ms, tool_latency_ms, input_tokens, output_tokens, cost_usd, request_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (now - (24 * 3600 * i), f"thread-{i}", "product", "product_enquiry_tool", "found", 100, 50, 100, 50, "0.50", f"req-{i}"),
        )
    conn.commit()
    conn.close()

    result = cost_trend(days=7)
    assert len(result) >= 1
    for day in result:
        assert "date" in day
        assert "request_count" in day
        assert "input_tokens" in day
        assert "cost_usd" in day


def test_get_budget_status_under_limit():
    """Test budget status when spending is under limit."""
    result = get_budget_status(budget_usd="10.00", spent_usd="3.00")
    assert result["budget_usd"] == "10.00"
    assert result["spent_usd"] == "3.00"
    assert result["remaining_usd"] == "7.00"
    assert result["percent_used"] == 30.0
    assert result["status"] == "ok"


def test_get_budget_status_warning():
    """Test budget status when spending is in warning range."""
    result = get_budget_status(budget_usd="10.00", spent_usd="6.00")
    assert result["status"] == "warning"
    assert result["percent_used"] == 60.0


def test_get_budget_status_critical():
    """Test budget status when spending exceeds critical threshold."""
    result = get_budget_status(budget_usd="10.00", spent_usd="9.50")
    assert result["status"] == "critical"
    assert result["percent_used"] == 95.0


def test_get_budget_status_no_spending(mock_settings, temp_db):
    """Test budget status fetches from database when spending not provided."""
    conn = sqlite3.connect(str(temp_db))
    conn.execute(
        "INSERT INTO llm_calls VALUES (?, ?, ?, ?, ?, ?)",
        ("call-1", "gpt-4o-mini", "completed", 100, 50, "0.50"),
    )
    conn.commit()
    conn.close()

    result = get_budget_status(budget_usd="10.00")
    assert result["budget_usd"] == "10.00"
    assert result["spent_usd"] == "0.50"


def test_spend_summary_no_data(mock_settings):
    """Test spend_summary returns zeros when no data."""
    result = spend_summary()
    assert result["requests"] == 0
    assert result["input_tokens"] == 0
    assert result["output_tokens"] == 0
    assert result["cost_usd"] == "0.00"


def test_spend_summary_with_data(mock_settings, temp_db):
    """Test spend_summary aggregates all-time totals."""
    conn = sqlite3.connect(str(temp_db))
    conn.execute(
        "INSERT INTO llm_calls VALUES (?, ?, ?, ?, ?, ?)",
        ("call-1", "gpt-4o-mini", "completed", 100, 50, "0.50"),
    )
    conn.execute(
        "INSERT INTO llm_calls VALUES (?, ?, ?, ?, ?, ?)",
        ("call-2", "gpt-4o-mini", "completed", 200, 100, "1.00"),
    )
    conn.commit()
    conn.close()

    result = spend_summary()
    assert result["input_tokens"] == 300
    assert result["output_tokens"] == 150
    assert result["cost_usd"] == "1.50"


def test_export_usage_report_csv(mock_settings, temp_db):
    """Test CSV export of usage report."""
    conn = sqlite3.connect(str(temp_db))
    now = datetime.now().timestamp()
    conn.execute(
        "INSERT INTO requests (created_at, thread_id, intent, tool, outcome, "
        "latency_ms, tool_latency_ms, input_tokens, output_tokens, cost_usd, request_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (now, "thread-1", "product", "product_enquiry_tool", "found", 100, 50, 100, 50, "0.50", "req-1"),
    )
    conn.commit()
    conn.close()

    result = export_usage_report(format="csv")
    assert "timestamp" in result
    assert "thread_id" in result
    assert "thread-1" in result
    assert "product_enquiry_tool" in result


def test_export_usage_report_json(mock_settings, temp_db):
    """Test JSON export of usage report."""
    conn = sqlite3.connect(str(temp_db))
    now = datetime.now().timestamp()
    conn.execute(
        "INSERT INTO requests (created_at, thread_id, intent, tool, outcome, "
        "latency_ms, tool_latency_ms, input_tokens, output_tokens, cost_usd, request_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (now, "thread-1", "product", "product_enquiry_tool", "found", 100, 50, 100, 50, "0.50", "req-1"),
    )
    conn.commit()
    conn.close()

    result = export_usage_report(format="json")
    import json
    data = json.loads(result)
    assert len(data) == 1
    assert data[0]["thread_id"] == "thread-1"
    assert data[0]["tool"] == "product_enquiry_tool"


def test_export_usage_report_to_file(mock_settings, temp_db):
    """Test saving export to file."""
    with tempfile.TemporaryDirectory() as tmpdir:
        output_path = Path(tmpdir) / "export.csv"
        result = export_usage_report(format="csv", output_path=output_path)
        assert Path(result).exists()
        assert output_path.read_text()  # File has content
