# Refund Eligibility Skill — Index

## 📚 Documentation Structure

```
.cursor/skills/refund-eligibility-first-check/
├─ SKILL.md ............................ The formal skill specification
└─ reference/ .......................... Implementation guidance & examples
    ├─ README.md ....................... Navigation guide (START HERE)
    ├─ 00-START-HERE.md ................ Quick architecture overview
    ├─ SUMMARY.md ...................... High-level phases & examples
    ├─ QUICK_REFERENCE.txt ............ Developer cheat sheet
    ├─ REFUND_ELIGIBILITY_FLOWCHART.txt  Visual 3-layer flow
    ├─ REFUND_ELIGIBILITY_DATA_SOURCES.md  Data schemas
    └─ REFUND_ELIGIBILITY_INTEGRATION.md   Full technical spec
```

## 🎯 Quick Navigation

### I want to understand the requirement
→ Read: `SKILL.md`

### I want a quick overview (5-15 minutes)
→ Read: 
1. `reference/README.md` (navigation guide)
2. `reference/00-START-HERE.md` (architecture)
3. `reference/SUMMARY.md` (phases & examples)

### I'm a developer, show me the code
→ Read:
1. `reference/README.md` (choose "For Developers" path)
2. `reference/QUICK_REFERENCE.txt` (code structure)
3. `reference/REFUND_ELIGIBILITY_INTEGRATION.md` (implementation)

### I'm an architect
→ Read:
1. `reference/00-START-HERE.md` (architecture diagram)
2. `reference/REFUND_ELIGIBILITY_FLOWCHART.txt` (visual flow)
3. `reference/REFUND_ELIGIBILITY_DATA_SOURCES.md` (data design)

### I need specific information
- "How does it work?" → `REFUND_ELIGIBILITY_FLOWCHART.txt`
- "What data do I need?" → `REFUND_ELIGIBILITY_DATA_SOURCES.md`
- "What's the implementation?" → `REFUND_ELIGIBILITY_INTEGRATION.md`
- "Quick code reference?" → `QUICK_REFERENCE.txt`
- "Show me examples" → `SUMMARY.md`

## 📋 Reference Folder Contents (108 KB)

| File | Size | Purpose | Read Time |
|------|------|---------|-----------|
| README.md | 4.8K | Navigation guide for all roles | 5 min |
| 00-START-HERE.md | 9.3K | Architecture overview & quick summary | 5 min |
| SUMMARY.md | 5.6K | High-level overview + 4 phases | 5 min |
| QUICK_REFERENCE.txt | 12K | Developer cheat sheet + tests | 10 min |
| REFUND_ELIGIBILITY_FLOWCHART.txt | 11K | Visual 3-layer decision tree | 5 min |
| REFUND_ELIGIBILITY_DATA_SOURCES.md | 8.3K | Data schemas + queries + decisions | 15 min |
| REFUND_ELIGIBILITY_INTEGRATION.md | 29K | **FULL TECH SPEC** + code + tests | 30-45 min |

## ✅ What's Included

**Documentation (7 documents, 108 KB)**
- Complete architecture overview
- Three-layer data check design
- 9 decision outcomes
- Full technical specification
- 50+ code examples
- 20+ test cases
- Visual flowcharts
- Data source schemas

**Implementation Guidance**
- Step-by-step code walkthrough
- Helper method templates
- Test checklist (15+ unit, 3+ integration)
- Rollout plan (4 phases)
- Safety guardrails

**Reference Material**
- Quick lookup tables
- Decision trees per data layer
- Example responses
- Performance metrics
- Backward compatibility notes

## 🚀 Getting Started

**For your first read:**
1. Open `reference/README.md`
2. Choose your role (PM/Dev/Architect)
3. Follow the recommended reading order
4. Deep dive into INTEGRATION.md when ready

**For implementation:**
1. Read the skill spec: `SKILL.md`
2. Follow Phase 1-4 in `reference/SUMMARY.md`
3. Use code examples from `reference/REFUND_ELIGIBILITY_INTEGRATION.md`
4. Test using checklist from `reference/QUICK_REFERENCE.txt`
5. Validate against `SKILL.md` requirements

## 📊 At a Glance

- **Effort**: 7-11 hours (4 phases)
- **Code**: 400-500 LOC + 200+ LOC tests
- **Data Sources**: 4 (refunds table, courier CSV, orders, policy)
- **Outcomes**: 9 types
- **Test Cases**: 15+ unit + 3+ integration
- **LLM Cost**: None (fully deterministic)
- **Breaking Changes**: None (backward compatible)

## 🎯 Key Outcomes

1. `already_approved` — Refund already processed
2. `already_rejected` — Refund was declined
3. `pending_review` — Refund under review
4. `eligible_check_passed` — Passes eligibility
5. `route_to_backend_cs` — Courier issue or eligible
6. `manual_review_required` — Needs specialist
7. `escalate_management` — Allergy or urgent
8. `reject_with_reason` — Outside policy windows
9. `error` — Tool failure

## 🛡️ Safety Guarantees

All implementations enforce:
- ✓ Never auto-approve refunds
- ✓ Always escalate allergy complaints
- ✓ No guessing on missing data
- ✓ Full source citations
- ✓ Honest error handling
- ✓ Grounded in runtime data

## 📚 Cross-References

- **Skill Spec**: `SKILL.md` (requirements)
- **Project Charter**: `../../../AGENTS.md` (Ground Rules 3, 4, 7)
- **Data Rules**: `../../../docs/data/source-rules.md`

## 🔗 File Relationships

```
SKILL.md (What to build)
    ↓
reference/README.md (How to read docs)
    ↓
    ├─→ reference/00-START-HERE.md (Overview)
    ├─→ reference/SUMMARY.md (Phases)
    ├─→ reference/QUICK_REFERENCE.txt (Code)
    ├─→ reference/FLOWCHART.txt (Flow)
    ├─→ reference/DATA_SOURCES.md (Data)
    └─→ reference/INTEGRATION.md (Implementation)
```

---

**Start with:** `reference/README.md`  
**For code:** `reference/REFUND_ELIGIBILITY_INTEGRATION.md`  
**For visual:** `reference/REFUND_ELIGIBILITY_FLOWCHART.txt`  
**For data:** `reference/REFUND_ELIGIBILITY_DATA_SOURCES.md`
