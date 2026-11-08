# Token Tracking & Cost Monitoring

## Overview

ShiokMart tracks all LLM API usage (tokens and costs) automatically in a persistent SQLite database. This enables:

- ✅ **Real-time cost visibility** — See what each conversation costs
- ✅ **Budget management** — Monitor spending against configured limits
- ✅ **Historical analysis** — Understand usage trends over time
- ✅ **Export capabilities** — Download reports for audit and demo day

**Key fact:** Token usage is stored persistently (`outputs/traces.sqlite`), survives app restarts, and aggregates across all sessions.

---

## Architecture

### Data Flow

```
User Message
    ↓
LLM API Call (intent.py) ← OpenAI API
    ↓
[A] Reserve cost ceiling (upfront budget hold)
    ↓
[B] Charge actual cost (post-call measurement)
    ↓
📊 llm_calls table (call-level: tokens, cost, status)
    ↓
📊 requests table (request-level: intent, tool, latency, thread_id)
    ↓
🔍 monitoring.py (aggregation: per-thread, per-session, trends)
    ↓
📈 Streamlit UI (sidebar widget + download reports)
```

### Database Schema

**Table: `llm_calls`** — Each OpenAI API call
```sql
id              TEXT PRIMARY KEY      -- Unique call identifier
model           TEXT                  -- "gpt-4o-mini" or other model
status          TEXT                  -- "reserved" or "completed"
input_tokens    INTEGER               -- Prompt tokens
output_tokens   INTEGER               -- Completion tokens
cost_usd        TEXT (Decimal)        -- USD cost (high precision)
```

**Table: `requests`** — Each conversational turn (aggregates llm_calls)
```sql
id              INTEGER PRIMARY KEY   -- Auto-increment
created_at      REAL (UNIX timestamp) -- When request completed
thread_id       TEXT                  -- Conversation ID (Streamlit session)
intent          TEXT                  -- "product", "order", "refund"
tool            TEXT                  -- "product_enquiry_tool", etc.
outcome         TEXT                  -- "found", "clarification", "handoff"
latency_ms      REAL                  -- End-to-end latency
tool_latency_ms REAL                  -- Tool call latency
input_tokens    INTEGER               -- From linked llm_calls
output_tokens   INTEGER               -- From linked llm_calls
cost_usd        TEXT (Decimal)        -- From linked llm_calls
request_id      TEXT                  -- Links to llm_calls.id
```

---

## Configuration

### Setting Up Budget Limits

Add to `.env`:

```bash
# API Budget (USD)
API_BUDGET_USD=10.00

# Model pricing (for budget reservation; must match your OpenAI plan)
OPENAI_MODEL=gpt-4o-mini
MODEL_INPUT_USD_PER_MILLION=0.15
MODEL_OUTPUT_USD_PER_MILLION=0.60
```

**Why reservation?** ShiokMart reserves a cost ceiling *before* calling the API (to ensure budget is available), then updates it with actual usage *after* the call completes. This prevents runaway costs due to unexpected token usage.

### Database Location

Token data is stored in:
```
outputs/traces.sqlite
```

Change location via `.env`:
```bash
TRACE_DB=path/to/my/traces.sqlite
```

---

## Using the Monitoring Module

### In Code

```python
from shiokmart.monitoring import (
    cost_by_thread,
    cost_by_session,
    cost_trend,
    get_budget_status,
    export_usage_report,
    spend_summary,
)

# Cost for this conversation thread
thread_usage = cost_by_thread("thread-id-123")
print(f"This thread spent: ${thread_usage['cost_usd']}")

# All-time totals
all_time = spend_summary()
print(f"Total requests: {all_time['requests']}")

# Budget status
budget = get_budget_status(budget_usd="10.00")
print(f"Budget used: {budget['percent_used']}%")
if budget['status'] == 'critical':
    print("WARNING: Over 90% of budget consumed!")

# Export usage report
csv = export_usage_report(format='csv', output_path='reports/usage.csv')
print(f"Report saved to: {csv}")

# 7-day trend
trend = cost_trend(days=7)
for day in trend:
    print(f"{day['date']}: ${day['cost_usd']}")
```

### In Streamlit UI

1. **Sidebar Widget** (📊 Usage & Monitoring)
   - Collapsible section showing current thread cost
   - Budget status with progress bar
   - 7-day spending trend (line chart)
   - Download buttons (CSV & JSON)

2. **Tool Trace** (expandable)
   - Shows which tool was used (product_enquiry_tool, etc.)
   - Request latency and tool latency
   - Data sources checked

---

## Troubleshooting

### "Token data isn't showing up"

**Check:**
1. `outputs/traces.sqlite` exists:
   ```bash
   ls -lh outputs/traces.sqlite
   ```

2. `OPENAI_API_KEY` is set in `.env`:
   ```bash
   grep OPENAI_API_KEY .env
   ```

3. Intent routing is enabled (if desired):
   ```bash
   grep ENABLE_LLM_ROUTING .env   # Should be "true" to use LLM intent parsing
   ```

4. At least one message has been sent through the app

### "Budget reservation is stuck (reserved_calls > 0)"

This means a call was reserved but never completed (timeout or crash).

**Resolution:**
- Manually reset by deleting `outputs/traces.sqlite` and restarting, OR
- Query the database and update the status:
  ```sql
  SELECT * FROM llm_calls WHERE status='reserved';
  UPDATE llm_calls SET status='abandoned' WHERE status='reserved';
  ```

### "Costs are lower than expected"

**Reasons:**
1. Only tracks LLM routing calls (intent parsing), not tool calls
2. Tool calls (database queries, OCR, etc.) are measured by latency, not tokens
3. Early-exit routes (e.g., guardrails blocking input) never reach the LLM

**Check:**
```sql
SELECT COUNT(*), SUM(input_tokens), SUM(output_tokens) FROM llm_calls 
WHERE status='completed';
```

### "Export file is empty or has wrong format"

**Solution:**
1. Verify requests table has data:
   ```sql
   SELECT COUNT(*) FROM requests;
   ```

2. Check format parameter:
   ```python
   # CSV
   csv = export_usage_report(format='csv')

   # JSON
   json_data = export_usage_report(format='json')
   ```

3. If file doesn't exist, specify output_path:
   ```python
   export_usage_report(format='csv', output_path='reports/usage.csv')
   ```

---

## Querying the Database Directly

### See all requests for a thread

```sql
SELECT created_at, intent, tool, outcome, cost_usd 
FROM requests 
WHERE thread_id='thread-123' 
ORDER BY created_at DESC;
```

### Cost by day

```sql
SELECT 
  DATE(DATETIME(created_at, 'unixepoch', 'localtime')) as day,
  COUNT(*) as requests,
  SUM(input_tokens) as input_tokens,
  SUM(output_tokens) as output_tokens,
  SUM(CAST(cost_usd as REAL)) as daily_cost
FROM requests
GROUP BY day
ORDER BY day DESC;
```

### Most expensive threads

```sql
SELECT 
  thread_id, 
  COUNT(*) as requests,
  SUM(CAST(cost_usd as REAL)) as total_cost
FROM requests
WHERE thread_id IS NOT NULL
GROUP BY thread_id
ORDER BY total_cost DESC
LIMIT 10;
```

### Budget utilization

```sql
SELECT 
  COUNT(*) as total_requests,
  SUM(CAST(input_tokens as INTEGER)) as total_input,
  SUM(CAST(output_tokens as INTEGER)) as total_output,
  SUM(CAST(cost_usd as REAL)) as total_cost
FROM requests;
```

---

## Demo Day Preparation

### Generate Usage Report for Judges

```python
# In Python REPL or script
from shiokmart.monitoring import export_usage_report

csv_report = export_usage_report(format='csv', output_path='demo_usage_report.csv')
json_report = export_usage_report(format='json', output_path='demo_usage_report.json')

print(f"CSV: {csv_report}")
print(f"JSON: {json_report}")
```

### What to Show Judges

1. **CSV export** with timestamp, thread, tool, cost columns
2. **Budget status** screenshot from sidebar (% used, days remaining)
3. **Cost trend** chart (7-day visualization)
4. **Sample queries** showing transparency

**Key message:** "Every LLM call is tracked, costs are visible, and budget is enforced. All data persists for audit."

---

## Performance Notes

- ✅ SQLite queries are fast (< 100ms for typical usage reports)
- ✅ No external dependencies required (sqlite3 is built-in)
- ✅ Database grows ~0.5 KB per request (negligible)
- ✅ No impact on chatbot latency (tracking is async)

---

## Future Enhancements

- [ ] Pre-compute aggregates in `token_aggregates` table for faster reporting
- [ ] Grafana dashboard for 24/7 monitoring
- [ ] Slack alerts when budget threshold reached
- [ ] Per-model cost breakdown (compare gpt-4 vs. gpt-4o-mini)
- [ ] Caching layer to reduce token usage for repeated queries

---

## References

- [OpenAI API pricing](https://openai.com/pricing)
- [AGENTS.md § 7 Observability](../../AGENTS.md#7-observability)
- [ARCHITECTURE.md § Observability](../architecture/ARCHITECTURE.md#observability)
- [shiokmart/monitoring.py source](../../shiokmart/monitoring.py)
- [shiokmart/app.py sidebar widget](../../shiokmart/app.py)
