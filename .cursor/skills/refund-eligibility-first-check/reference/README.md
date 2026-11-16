# Refund Eligibility Integration — Reference Documentation

This folder contains comprehensive implementation guidance for integrating the refund eligibility check with `intent.py`.

## 📖 Reading Order

### For Quick Start (15 minutes)
1. **00-START-HERE.md** — Overview and architecture summary
2. **SUMMARY.md** — High-level implementation phases

### For Developers (1-2 hours)
1. **QUICK_REFERENCE.txt** — Code structure and testing checklist
2. **REFUND_ELIGIBILITY_INTEGRATION.md** — Full technical spec with code examples

### For Architects (30-45 minutes)
1. **REFUND_ELIGIBILITY_FLOWCHART.txt** — Visual 3-layer decision flow
2. **REFUND_ELIGIBILITY_DATA_SOURCES.md** — Data schemas and queries

## 📋 Document Descriptions

### 00-START-HERE.md
Entry point with architecture overview, quick summary of three layers, and reading guide for different roles.

### SUMMARY.md
High-level overview of the integration, 4-phase implementation plan (Foundation → Implementation → Integration → Validation), safety guarantees, and example responses.

### QUICK_REFERENCE.txt
Developer cheat sheet including:
- Intent parsing flow
- Three-layer data check summary
- Nine decision outcomes
- Code structure template
- Helper method signatures
- Testing checklist (15+ cases)
- Performance expectations
- Rollout plan

### REFUND_ELIGIBILITY_FLOWCHART.txt
Visual ASCII flowchart showing:
- 3-layer decision tree
- Early exit conditions
- Outcome mapping to backend handoff reasons
- Critical guardrails

### REFUND_ELIGIBILITY_DATA_SOURCES.md
Quick reference for data sources:
- Refunds table schema with examples
- Courier manifest CSV structure
- Orders table usage
- Query patterns for each source
- Decision trees per data layer
- Source citation format
- Implementation checklist

### REFUND_ELIGIBILITY_INTEGRATION.md
**FULL TECHNICAL SPECIFICATION** including:
- Architecture overview
- Step 1: Add tool to tools.py (50+ LOC)
- Step 2: Implement eligibility rules (300+ LOC)
- Step 3: Integrate with intent parser
- Step 4: Wire into LangGraph backend
- 20+ test cases (unit + integration)
- Rollout plan and backward compatibility

## 🎯 Implementation Path

**Phase 1: Foundation** (TODAY)
- Read 00-START-HERE.md + SUMMARY.md

**Phase 2: Implement** (TOMORROW)
- Follow REFUND_ELIGIBILITY_INTEGRATION.md (Step 1-2)
- Add 400-500 LOC to tools.py
- Write 200+ LOC of tests

**Phase 3: Integrate** (NEXT DAY)
- Follow REFUND_ELIGIBILITY_INTEGRATION.md (Step 3-4)
- Add 80-100 LOC to backend.py
- Write integration tests

**Phase 4: Validate** (BEFORE MERGE)
- Run full test suite
- Verify cost tracking
- PR review + approval

## 🔄 Three-Layer Integration

1. **Layer 1: Refunds Table (MySQL)**
   - Check if refund already exists (APPROVED/REJECTED/PENDING)
   - Early exit if found

2. **Layer 2: Courier Manifest (CSV) — June orders only**
   - Check delivery status (LOST_CLAIM/RTS/EXCEPTION/DELIVERED)
   - Route to CS if problematic

3. **Layer 3: Policy Rules (Deterministic)**
   - Apply eligibility logic
   - Check time windows, conditions, evidence

## ✅ Key Features

- ✓ Seamless integration with intent.py (no changes to parse_intent)
- ✓ Zero LLM calls (fully deterministic)
- ✓ 9 distinct outcomes with clear handoff logic
- ✓ No auto-approval (routes to backend CS)
- ✓ Allergy escalation to management
- ✓ Full source citations
- ✓ Comprehensive test coverage

## 📊 At a Glance

| Metric | Value |
|--------|-------|
| Implementation LOC | 400-500 |
| Test LOC | 200+ |
| Total Timeline | 7-11 hours |
| Data Sources | 4 (refunds, courier, orders, policy) |
| Decision Outcomes | 9 |
| Test Cases | 15+ unit + 3+ integration |
| LLM Calls | 0 (deterministic) |
| API Cost Impact | None |

## 🛡️ Safety Guarantees

All implementations must enforce:
- Never auto-approve refunds
- Always escalate allergy complaints
- No guessing on missing data
- Full citations on all answers
- Honest error handling
- Grounded in runtime data

## 📚 Cross-References

- **Skill Specification:** [SKILL.md](../SKILL.md)
- **Project Charter:** [AGENTS.md](../../../../AGENTS.md) — Ground Rules 3, 4, 7
- **Data Source Rules:** [docs/data/source-rules.md](../../../../docs/data/source-rules.md)

## 🚀 Getting Started

1. Read `00-START-HERE.md` (5 min)
2. Choose your path based on role
3. Follow the implementation guide in `REFUND_ELIGIBILITY_INTEGRATION.md`
4. Use `QUICK_REFERENCE.txt` for code structure
5. Reference `SKILL.md` for validation

---

**Questions?** Refer to the appropriate document:
- "How does it work?" → REFUND_ELIGIBILITY_FLOWCHART.txt
- "What's the implementation?" → REFUND_ELIGIBILITY_INTEGRATION.md
- "What data do I need?" → REFUND_ELIGIBILITY_DATA_SOURCES.md
- "Quick code reference?" → QUICK_REFERENCE.txt
- "High-level overview?" → SUMMARY.md + 00-START-HERE.md
