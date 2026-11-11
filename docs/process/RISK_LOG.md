# Risk Log

**Purpose:** Track known risks, mitigations, and status.

**Last Updated:** 2026-11-08  
**Next Review:** 2026-11-15  
**Owner:** Tech Lead

---

## Executive Summary

**Active Risks:** 7  
**Resolved Risks:** 1  
**Critical Risks:** 1  
**Overall Risk Posture:** MEDIUM (under control with mitigations)  
**Operational Issues:** Realized defects and blockers are tracked separately in [ISSUE_LOG.md](./ISSUE_LOG.md) per PMI/PRINCE2 standards.

---

## Risk Register

### R-001: API Cost Overrun 🔴 CRITICAL

**Risk Statement:** OpenAI API calls exceed the US$50 team budget (hard cap for the whole project, per the course brief)

**Probability:** Medium (50%)  
**Impact:** High ($$$, could derail project if unfunded)  
**Priority:** Critical (Cost + Timeline)

**Current Status:** 🟡 Active Monitoring

**Mitigation 1: Rate Limiting**
- Implement per-query API timeout (30 seconds max)
- Implement monthly budget check script
- Status: ✅ Implemented in `scripts/monitoring/check_api.py`

**Mitigation 2: Query Caching**
- Cache repeated queries for same customer
- Status: ⬜ Planned for Week 3

**Mitigation 3: Budget Alerts**
- Weekly spend report (every Friday)
- Alert if weekly spend > 1/4 budget
- Status: ✅ Implemented, tracking in `docs/monitoring/spend_log.md`

**Mitigation 4: Graceful Degradation**
- If API fails, agent returns "Service temporarily unavailable"
- Status: 🟡 In progress (Fallback message added, fallback data TBD)

**Owner:** Data Engineer  
**Escalation:** If weekly spend > $125, escalate to PO for scope reduction

**Related:** [spend_log.md](../../monitoring/spend_log.md)

---

### R-002: Data Quality Issues 🟡 MEDIUM

**Risk Statement:** Labels/orders contain errors (incomplete, invalid, duplicate) that agent might amplify

**Probability:** High (80% — data is always messy)  
**Impact:** Medium (Agent provides incorrect info, loses credibility)  
**Priority:** High (Directly affects demo quality)

**Current Status:** ✅ Mitigated

**Finding 1: Refunds Exceeding Order Value**
- Found: **26 non-rejected refunds** with `refund_amount > order_total` (**22** exceed `order_total + shipping_fee`; **36** total if including rejected refunds; **29** across all 1,310 refunds vs `order_total + shipping_fee`)
- Impact: Agent could misstate refunded amounts if not flagged for reconciliation
- Mitigation: ✅ Validated & documented in [data_quality_report.md](../data/data_quality_report.md) and [refund_exceeds_order_report.md](../data/refund_exceeds_order_report.md)

**Finding 2: Missing Order Labels**
- Found: 12 orders without labels
- Impact: OCR couldn't extract labels for some orders
- Mitigation: ✅ Excluded from training; agent won't be asked about them

**Finding 3: Duplicate Orders**
- Found: 0 duplicates (schema has uniqueness constraint)
- Mitigation: ✅ Schema design prevented this

**Mitigations:**
1. ✅ Data audit completed and documented
2. ✅ Data quality report approved by PO
3. ✅ Demo script avoids problematic data
4. ✅ Agent uses read-only access (can't introduce new issues)
5. 🟡 Active anomalies & label review queue tracked in [ISSUE_LOG.md](./ISSUE_LOG.md) (ISS-002, ISS-004, ISS-005, ISS-007)

**Owner:** Data Engineer  
**Status:** Resolved / Actively Tracked in [ISSUE_LOG.md](./ISSUE_LOG.md)

---

### R-003: Agent Hallucination 🟡 MEDIUM

**Risk Statement:** Agent invents information instead of grounding responses in data

**Probability:** High (75% — LLMs hallucinate by default)  
**Impact:** High (Core demo requirement #2: Grounding)  
**Priority:** Critical (Demo requirement)

**Current Status:** 🟡 Mitigated by Design

**Mitigation 1: Grounding Policy**
- Policy: "Every fact must come from a tool call at query time"
- Status: ✅ Documented in [DECISIONS.md](../../decisions/DECISIONS.md) (ADR-002)

**Mitigation 2: No RAG/Retrieval Training**
- Agent doesn't have vector DB or retrieval memory
- Forces real-time tool calls for all facts
- Status: ✅ Implemented

**Mitigation 3: Output Guard**
- Validate agent response format before returning
- Status: 🟡 In progress (format checker implemented, fact checker TBD)

**Mitigation 4: Test Cases**
- Agent behavior tests verify grounding
- Status: 🟡 In progress (basic tests done, comprehensive tests by Wed 19 Nov)

**Owner:** Agent Developer  
**Success Metric:** 100% of demo scenarios produce grounded responses

---

### R-004: Guardrails Bypass 🟡 MEDIUM

**Risk Statement:** Agent performs unauthorized actions (approves refund, deletes data, etc.)

**Probability:** Low (15% — guardrails are strict)  
**Impact:** Critical (Security, demo failure)  
**Priority:** Critical (Safety)

**Current Status:** ✅ Mitigated by Design

**Mitigation 1: Read-Only Agent**
- Agent has no write permissions (no refund approval)
- Status: ✅ Implemented & documented in [DECISIONS.md](../../decisions/DECISIONS.md) (ADR-001)

**Mitigation 2: Input Guard**
- Detects and rejects malicious queries
- Checks for SQL injection, prompt injection, etc.
- Status: ✅ Implemented in `shiokmart/guardrails.py`

**Mitigation 3: Output Guard**
- Validates agent response (no write actions, no secrets, etc.)
- Status: ✅ Implemented

**Mitigation 4: Tool Restrictions**
- Agent can only call specific tools (order_status, return_reason, etc.)
- Status: ✅ Implemented in LangGraph workflow

**Mitigation 5: Logging & Monitoring**
- All agent decisions logged and reviewable
- Status: ✅ Logging in place, log review process TBD

**Owner:** Agent Developer + Tech Lead  
**Success Metric:** Zero unauthorized actions in demo

---

### R-005: Database Connection Failure 🟡 MEDIUM

**Risk Statement:** MySQL connection drops during demo, agent can't respond

**Probability:** Low (10% — MySQL is stable)  
**Impact:** High (Demo halts)  
**Priority:** High (Demo blocker)

**Current Status:** 🟡 Mitigated by Design

**Mitigation 1: Connection Pooling**
- Reuse connections instead of creating new ones
- Status: 🟡 In progress (SQLAlchemy pool configured, tuning needed)

**Mitigation 2: Timeout & Retry**
- Auto-retry failed queries (up to 3 times, 1-second delay)
- Status: ✅ Implemented

**Mitigation 3: Graceful Degradation**
- If DB unavailable, agent says "Database temporarily unavailable"
- Status: 🟡 In progress

**Mitigation 4: Backup Connection Info**
- Demo sheet has MySQL host, port, credentials in case manual intervention needed
- Status: ⬜ Planned for Wed 19 Nov

**Mitigation 5: Monitoring**
- Monitor DB connection health before demo starts
- Status: ✅ Script exists (`check_api.py`), extend for DB health

**Owner:** Tech Lead + Data Engineer  
**Success Metric:** Demo runs for 15 minutes without DB connection failure

---

### R-006: API Latency Issues 🟡 MEDIUM

**Risk Statement:** LangGraph or OpenAI API is slow (>5 seconds per query), demo looks sluggish

**Probability:** Medium (40% — depends on prompt complexity)  
**Impact:** Medium (Demo looks bad, not critical)  
**Priority:** Medium (Polish)

**Current Status:** 🟡 Monitoring

**Mitigation 1: Prompt Optimization**
- Use concise prompts to reduce token processing time
- Status: 🟡 In progress (agent dev optimizing)

**Mitigation 2: Caching**
- Cache repeated queries (same customer, same question)
- Status: ⬜ Planned for Week 3

**Mitigation 3: Profiling**
- Measure latency for each component (LangGraph, OpenAI, DB)
- Status: ⬜ Planned for Wed 19 Nov

**Mitigation 4: Demo Script Optimization**
- Choose queries that are naturally fast (common cases)
- Status: 🟡 In progress

**Owner:** Tech Lead (performance), Agent Developer (prompt)  
**Success Metric:** 95th percentile query latency < 5 seconds

---

### R-007: Demo Day Disaster 🔴 CRITICAL

**Risk Statement:** Agent doesn't respond, crashes, or produces nonsensical output during live demo

**Probability:** Medium (30% — we're still building)  
**Impact:** Critical (Demo fails, no score)  
**Priority:** Critical (Mission-critical)

**Current Status:** 🟡 Mitigations in Progress

**Mitigation 1: Comprehensive Testing**
- Unit tests, integration tests, end-to-end tests
- Status: 🟡 In progress (unit tests done, E2E tests by Wed 19 Nov)

**Mitigation 2: Dress Rehearsal**
- Full demo run on Fri 20 Nov (1 day before demo)
- Identify and fix issues same day
- Status: ⬜ Scheduled for Fri 20 Nov

**Mitigation 3: Demo Script & Backup**
- Finalized script with known working queries
- Backup script if main scenario fails
- Status: ⬜ Due by Wed 19 Nov

**Mitigation 4: Rollback Plan**
- If agent is broken Saturday morning, rollback to last working version
- Status: ✅ Git history enables this

**Mitigation 5: Offline Fallback**
- Pre-recorded demo video (last resort)
- Status: ⬜ Planned for Fri 20 Nov if needed

**Mitigation 6: Manual Intervention Capability**
- Agent developer can manually intervene (if agent stuck)
- Status: ⬜ Planned for Wed 19 Nov

**Owner:** Tech Lead (overall), Agent Developer (execution)  
**Success Metric:** Demo executes flawlessly Sat 21 Nov

**Related:** [TIMELINE.md](./TIMELINE.md) (Week 3 prep), [TEAM_CHARTER.md](./TEAM_CHARTER.md) (Demo day roles)

---

## Risk Trend

### Week 1 (Nov 1-7)
- ✅ Data quality issues identified & resolved
- ✅ Architecture documented
- 🟡 API cost tracking started
- 🟡 Guardrails implemented

### Week 2 (Nov 8-14) ← Current
- 🟡 API cost monitoring (ongoing)
- 🟡 Performance optimization starting
- 🟡 Testing expanding
- ⬜ Demo rehearsal scheduled

### Week 3 (Nov 15-20)
- ✅ Data quality finalized
- 🟡 Performance tuned
- 🟡 Testing complete
- ⬜ Dress rehearsal (Fri 20 Nov)

---

## Risk Matrix

```
        Low         Medium      High
Low   ------      R-006       R-005
      (none)      API         DB
                Latency    Failure

Med   ------      R-002       R-001
      (none)     Data Qual   API Cost

High  R-004       R-003       R-007
     Guardrails  Halluc      Demo
     (Mitigated) (Mitigated) Failure
```

---

## Monitoring Plan

| Risk | Metric | Check Frequency | Owner |
|------|--------|-----------------|-------|
| R-001 | Weekly API spend | Every Friday | Data Eng |
| R-002 | Data quality | Pre-demo | Data Eng |
| R-003 | Hallucination rate | Daily tests | Agent Dev |
| R-004 | Guardrail violations | Code review | Tech Lead |
| R-005 | DB connection errors | Continuous | Tech Lead |
| R-006 | Query latency (p95) | Daily perf tests | Tech Lead |
| R-007 | Test pass rate | Daily CI/CD | Tech Lead |

---

## Escalation Protocol

**If any risk becomes unmitigated:**
1. Document in this log immediately
2. Alert Tech Lead within 1 hour
3. Tech Lead convenes decision meeting
4. Team decides: Continue as-is, add mitigation, or pivot scope
5. PO gets notified if demo impact

**Critical escalation path:**
```
Risk detected → Tech Lead → PO (if demo impact) → Program Manager (if funding impact)
```

---

## Lessons Learned (To Be Updated Post-Demo)

### Week 1 Learnings
- ✅ Data audit early prevented big issues later
- ✅ Architecture docs helped align team
- ⚠️ Should have done more performance testing upfront

### Week 2 Learnings
(To be filled after Week 2)

### Post-Demo Learnings
(To be filled after Sat 21 Nov demo)

---

**Version:** 0.2  
**Status:** Active Monitoring  
**Last Reviewed:** 2026-11-08  
**Next Review:** 2026-11-15  
**Owner:** Tech Lead  
**Related Docs:** [ISSUE_LOG.md](./ISSUE_LOG.md), [TEAM_CHARTER.md](./TEAM_CHARTER.md), [TIMELINE.md](./TIMELINE.md), [DECISIONS.md](../../decisions/DECISIONS.md), [PDR_DELIVERY_REVIEW.md](../review/PDR_DELIVERY_REVIEW.md)
