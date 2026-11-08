# Folder Structure & Hygiene Review — team5_shiokmart

**Date:** 2026-11-08  
**Review Scope:** Main branch (commit 759f99b)  
**Demo Deadline:** Sat 21 Nov 2026 (13 days)

---

## Overall Hygiene Rating: **7.5/10** ✅ GOOD (with improvements needed)

**Strengths:**
- ✅ Clean root directory with single-entry-point pattern (streamlit frontend + backend)
- ✅ Comprehensive `.gitignore` (secrets, artifacts, environments properly excluded)
- ✅ Modular Python architecture (config, data, tools, guardrails, intent separation)
- ✅ Clear documentation structure (README, CLIENT_BRIEF, CHECKPOINTS, HARNESS_CHECKLIST)
- ✅ Tests folder with coverage of multiple concerns (integration, guardrails, conversation)

**Weaknesses:**
- ⚠️ No clear separation of concerns in root directory (6 Python files at root level)
- ⚠️ Backend + frontend entrypoints at root (conflates concerns)
- ⚠️ Missing `/src` or `/app` directory for source code organization
- ⚠️ No package structure (`__init__.py` missing from root)
- ⚠️ Scripts folder is loosely organized (setup, OCR, verification mixed together)
- ⚠️ No separation between application logic and utility/setup scripts
- ⚠️ `outputs/` directory not versioned/documented (only in `.gitignore`)

---

## Current Structure

```
team5_shiokmart/
├── ROOT CONFIG & DOCS (16 files)
│   ├── .env.example, .gitignore, README.md
│   ├── CHECKPOINTS.md, CLIENT_BRIEF.md, HARNESS_CHECKLIST.md
│   ├── conda-env.yml, docker-compose.yml
│   └── setup-dev.md
│
├── PYTHON MODULES (Root Level - 6 files)
│   ├── shiokmart_config.py        (30 lines)   ✅ Config management
│   ├── shiokmart_data.py          (178 lines)  ⚠️ Data access/schema
│   ├── shiokmart_tools.py         (215 lines)  ⚠️ LLM tool definitions
│   ├── shiokmart_intent.py        (94 lines)   ⚠️ Intent routing
│   ├── shiokmart_guardrails.py    (46 lines)   ✅ Safety layer
│   ├── langraph_rag_backend.py    (269 lines)  ⚠️ Agent orchestration (largest)
│   └── streamlit_rag_frontend.py  (99 lines)   ✅ User interface
│
├── docs/                          (10 files)
│   ├── Domain & Architecture      (*.md, *.mmd)
│   ├── Data Audit & Quality       (*.md)
│   ├── Business Reports           (*.md)
│   └── .gitkeep
│
├── scripts/                       (7 files)
│   ├── setup_data_layout.py       (Setup utilities)
│   ├── setup_readonly_mysql.sql   (DB init)
│   ├── check_api.py               (Budget/spend tracking)
│   ├── ocr_labels.py, verify_labels.py, extract_labels.py  (OCR pipeline)
│   └── test_verify_labels.py      (Test helper)
│
├── tests/                         (9 files)
│   ├── test_*.py                  (5 unit/integration tests)
│   ├── golden_test_cases.md       (Expected behavior catalog)
│   └── support.py                 (__init__.py missing)
│
└── data/                          (Read-only, downloaded externally)
    └── README.md
```

---

## Detailed Assessment

### 1. **Root Directory Organization** — ⚠️ NEEDS IMPROVEMENT

**Issues:**
- 6 Python modules at root level creates cognitive overload
- No clear module hierarchy or dependency visibility
- Hard to distinguish "app code" from "setup code" from "utilities"
- New team members must read each file to understand the system

**Current Layout:**
```
team5_shiokmart/
├── shiokmart_config.py
├── shiokmart_data.py
├── shiokmart_tools.py
├── shiokmart_intent.py
├── shiokmart_guardrails.py
├── langraph_rag_backend.py
└── streamlit_rag_frontend.py
```

**Recommended Structure:**
```
team5_shiokmart/
├── shiokmart/                     # NEW: Application package
│   ├── __init__.py                # Package marker
│   ├── config.py                  # (moved from root)
│   ├── data.py                    # (moved from root)
│   ├── tools.py                   # (moved from root)
│   ├── intent.py                  # (moved from root)
│   ├── guardrails.py              # (moved from root)
│   └── backend.py                 # (renamed from langraph_rag_backend.py)
│
├── streamlit_app.py               # (renamed from streamlit_rag_frontend.py)
├── scripts/                       # Setup & utility scripts (unchanged)
├── tests/                         # Tests (unchanged)
└── docs/                          # Documentation (unchanged)
```

**Benefits:**
- ✅ Clear boundary between "application" and "infrastructure"
- ✅ Can install as `pip install -e .` for development
- ✅ Eases future packaging/deployment
- ✅ Enables relative imports within `shiokmart/`

---

### 2. **Python Module Dependencies** — ⚠️ UNCLEAR

**Current Concern:**
No clear dependency map. Which files import which?

**Suggested Action:**
Add a **module dependency diagram** to `docs/`:

```
Dependency Flow (should be roughly linear, not circular):

shiokmart_config
    ↓
shiokmart_data ← (uses config)
    ↓
shiokmart_tools ← (uses data, config)
    ↓
shiokmart_intent ← (uses tools, config)
    ↓
shiokmart_guardrails ← (standalone safety layer)
    ↓
langraph_rag_backend ← (orchestrates intent, tools, guardrails)
    ↓
streamlit_rag_frontend ← (calls backend)
```

**Action:** Check for circular imports and document in `docs/module_architecture.md`.

---

### 3. **Scripts Folder** — ⚠️ LACKS ORGANIZATION

**Current Structure:**
```
scripts/
├── check_api.py              (Budget tracking — operational)
├── setup_data_layout.py      (One-time setup — initialization)
├── setup_readonly_mysql.sql  (Database init — infrastructure)
├── ocr_labels.py             (OCR pipeline — utility)
├── extract_labels.py         (OCR pipeline — utility)
├── verify_labels.py          (OCR pipeline — utility)
└── test_verify_labels.py     (OCR testing — test)
```

**Issues:**
- Mixed purposes: setup, monitoring, pipeline utilities, tests
- No clear naming convention (some prefixed `setup_`, some not)
- `test_verify_labels.py` belongs in `/tests`, not `/scripts`

**Recommended Refactor:**
```
scripts/
├── setup/                     # One-time initialization
│   ├── __init__.py
│   ├── data_layout.py         # (from setup_data_layout.py)
│   └── mysql_schema.sql       # (from setup_readonly_mysql.sql)
│
├── ocr/                       # OCR pipeline utilities
│   ├── __init__.py
│   ├── extract_labels.py      # (unchanged)
│   ├── ocr_labels.py          # (unchanged)
│   └── verify_labels.py       # (unchanged)
│
└── monitoring/                # Observability & budget tracking
    ├── __init__.py
    └── check_api.py           # (from check_api.py)

# Move to tests/
tests/
└── test_ocr_verify.py         # (from test_verify_labels.py)
```

**Benefits:**
- ✅ Clear purpose for each subdirectory
- ✅ Future scripts added know where to go
- ✅ Can be imported as `from scripts.ocr import extract_labels`

---

### 4. **Tests Organization** — ⚠️ MISSING `__init__.py`

**Current:**
```
tests/
├── __init__.py                (✅ present)
├── test_*.py                  (5 files)
├── golden_test_cases.md       (Test data)
└── support.py                 (Test utilities)
```

**Issues:**
- ✅ Actually looks okay! `__init__.py` is present
- Minor: `support.py` naming is vague (consider `conftest.py` or `fixtures.py`)

**Recommended:**
```
tests/
├── conftest.py                # (renamed from support.py - pytest standard)
├── unit/
│   ├── __init__.py
│   ├── test_guardrails.py
│   ├── test_intent_and_budget.py
│   └── test_conversation.py
├── integration/
│   ├── __init__.py
│   ├── test_mysql_integration.py
│   ├── test_sources_and_tools.py
│   └── golden_test_cases.md
└── README.md                  # Document how to run tests
```

**Benefits:**
- ✅ Clearer separation of test types
- ✅ Can run `pytest tests/unit/` or `pytest tests/integration/` independently
- ✅ Follows pytest convention (`conftest.py`)

---

### 5. **Data Directory** — ✅ ACCEPTABLE

**Current:**
```
data/
└── README.md                  (Instructions for download & setup)
```

**Status:** ✅ Good — external data is properly documented and gitignored.

**Recommendation:** Add a `.data/` subdirectory structure in `data/README.md` so team knows what to expect after unzipping:
```
data/
├── sql/
│   └── shiokmart_commerce.sql
├── docs/
│   ├── images/
│   │   └── product_labels/
│   ├── tabular/
│   │   └── courier_manifest_jun2026.csv
│   ├── policies/
│   │   └── returns_policy_v3_draft.txt
│   └── reviews.jsonl
├── tabular/
│   └── [3PL stock xlsx, etc.]
└── images/
    └── [additional images]
```

---

### 6. **Documentation** — ✅ STRONG

**Current:**
```
docs/
├── Architecture & Design
│   ├── solution_architecture_design.md
│   ├── domain_model.md
│   ├── er_diagram.md
│   └── customer_path.mmd
├── Data Quality
│   ├── data_audit.md
│   ├── data_quality_report.md
│   ├── review_data_audit.md
│   └── refund_exceeds_order_report.md
├── Operational
│   └── spend_log.md
└── .gitkeep
```

**Status:** ✅ Excellent! Well-organized and aligned with HARNESS_CHECKLIST requirements.

**Minor Improvement:**
Add an `INDEX.md` that cross-references these docs:
```
# Documentation Index

## Architecture & Design
- [Solution Architecture](solution_architecture_design.md) — System components and data flow
- [Domain Model](domain_model.md) — Business entities and relationships
- [ER Diagram](er_diagram.md) — Database schema
- [Customer Journey](customer_path.mmd) — User interaction flows

## Data Quality
- [Data Audit](data_audit.md) — What was wrong with the data
- [Data Quality Report](data_quality_report.md) — How we fixed it (demo requirement #4)
- [Refund Anomalies](refund_exceeds_order_report.md) — Bonus finding for CFO

## Operational
- [API Spend Log](spend_log.md) — Budget tracking (HARNESS #7)
```

---

### 7. **Config & Dependencies** — ✅ GOOD

**Current:**
```
.env.example                   ✅ Template for secrets
.gitignore                     ✅ Comprehensive
conda-env.yml                  ✅ Locked dependencies
docker-compose.yml            ✅ MySQL container
setup-dev.md                   ✅ Setup guide
```

**Status:** ✅ Well-structured.

**Minor:** Consider adding `pyproject.toml` for Python packaging (if you plan to distribute).

---

## Priority Recommendations (By Demo Date Impact)

| Priority | Action | Effort | Impact | Due |
|----------|--------|--------|--------|-----|
| 🔴 **HIGH** | Add `shiokmart/` package with `__init__.py` | 15 min | Cleaner imports, easier testing | Before next merge |
| 🔴 **HIGH** | Organize `/scripts` into setup, ocr, monitoring | 20 min | Clearer team understanding | Before Fri 20 Nov |
| 🟡 **MEDIUM** | Create `docs/INDEX.md` cross-reference | 10 min | Better doc discoverability | Before Fri 20 Nov |
| 🟡 **MEDIUM** | Move `test_verify_labels.py` to `/tests/integration/` | 5 min | Test organization | Before Fri 20 Nov |
| 🟢 **LOW** | Add `module_architecture.md` (dependency graph) | 15 min | Future maintainability | After demo |
| 🟢 **LOW** | Rename `support.py` → `conftest.py` | 2 min | pytest convention | After demo |

---

## Implementation Roadmap

### Phase 1: Immediate (This Week)
```bash
# Create package structure
mkdir -p shiokmart
touch shiokmart/__init__.py

# Move Python modules
mv shiokmart_*.py shiokmart/
mv langraph_rag_backend.py shiokmart/backend.py
mv streamlit_rag_frontend.py shiokmart_app.py  # Keep at root for entry point

# Update imports in all files
# Example: from shiokmart_config import settings
#  → from shiokmart.config import settings
```

### Phase 2: Scripts Organization
```bash
mkdir -p scripts/{setup,ocr,monitoring}
touch scripts/{setup,ocr,monitoring}/__init__.py

mv scripts/setup_*.py scripts/setup/
mv scripts/{ocr_labels,extract_labels,verify_labels}.py scripts/ocr/
mv scripts/check_api.py scripts/monitoring/

# Move test
mv scripts/test_verify_labels.py tests/integration/test_ocr_verify.py
```

### Phase 3: Documentation
```bash
# Create index
cat > docs/INDEX.md << 'EOF'
# Documentation Index
[content as above]
EOF

# Add conftest.py
mv tests/support.py tests/conftest.py
```

---

## Testing After Refactor

```bash
# Verify all imports work
python -c "from shiokmart import backend, tools, data, intent, guardrails; print('✅ Imports OK')"

# Run existing tests
python -m pytest tests/ -v

# Quick sanity check
conda activate shiokmart
streamlit run shiokmart_app.py
```

---

## Summary

| Aspect | Rating | Notes |
|--------|--------|-------|
| **Documentation** | 9/10 | Excellent coverage, just needs INDEX |
| **Config & Secrets** | 9/10 | `.gitignore`, `.env.example` well done |
| **Tests** | 7/10 | Good coverage, needs clearer organization |
| **Source Code** | 6/10 | Modules at root; needs `/shiokmart/` package |
| **Scripts** | 5/10 | Mixed purposes; needs subdirectories |
| **Deployment Readiness** | 7/10 | Works, but not production-hardened |
| **Overall** | **7.5/10** | **GOOD** — refactor before demo for A+ impression |

**Bottom Line:** The team has strong application logic and documentation. The refactor recommendations are *not blocking* but will significantly improve code maturity for the demo and any post-capstone work.

---

**Prepared by:** Copilot Code Review  
**Next Review:** After implementation of Phase 1–2 (due Fri 20 Nov)
