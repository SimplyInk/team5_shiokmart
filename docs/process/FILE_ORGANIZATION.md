# File Organization Analysis & Proposal

**Purpose:** Determine which root-level files should be reorganized into directories for better clarity and findability.

**Analysis:** 2026-11-08 · **Last updated:** 2026-11-09 (current layout, data rule, status below)
**Source of truth for the layout:** this file's "Current Structure" section. Older proposals below are history.

---

## Status (9 Nov 2026)

| Item from the 8 Nov proposal | Status |
|---|---|
| `setup-dev.md` → `docs/process/SETUP.md` | Done. One setup guide, merged into `SETUP.md`. |
| Docs moved out of root into `docs/` subfolders | Done, in subfolders (`architecture/`, `process/`, `project-brief/`, `monitoring/`, `data/`, `review/`), not flat in `docs/`. |
| `DECISIONS.md`, `ARCHITECTURE.md` | Done, at `docs/decisions/` and `docs/architecture/`. |
| `TEAM_CHARTER.md`, `RISK_LOG.md`, `TIMELINE.md` | Done, at `docs/process/`. |
| `DOCUMENTATION.md` root index | Not created. `docs/INDEX.md` is the index. |
| `shiokmart_app.py` at root | Not done. The app is `shiokmart/app.py`, run with `python -m streamlit run shiokmart/app.py`. |
| `setup_data_layout.py` / `data/docs/` copies | Removed. `data/` now uses the zip's own layout (see the data rule below). |
| Derived files in `data/` | Moved to `outputs/` (git-ignored). |

---

## Current Root-Level Files (9 Nov 2026)

```
team5_shiokmart/
├── README.md            → Project overview and first-run steps
├── AGENTS.md            → Team development standards and agent rules
├── .instructions.md     → Short instructions for AI agents (points to AGENTS.md)
├── conda-env.yml        → Python environment (single source of dependencies)
├── docker-compose.yml   → MySQL for local development (port 3307)
├── .env.example         → Environment template (copy to .env, never commit .env)
├── .gitignore           → Git rules
├── shiokmart/           → Application package (app, backend, data, tools)
├── scripts/             → Setup, OCR, monitoring utilities
├── tests/               → Test suite
├── docs/                → All documentation
├── data/                → Client source data from the team zip (git-ignored)
└── outputs/             → Derived run output (git-ignored)
```

---

## Categorization & Recommendation

### ✅ KEEP AT ROOT (5 files)

**Why at root:** Critical for setup, configuration, and entry point.

| File | Reason | Alternative |
|------|--------|-------------|
| `shiokmart_app.py` | Entry point (CLI: `streamlit run shiokmart_app.py`) | ❌ Not recommended — breaks user workflow |
| `conda-env.yml` | Dev environment setup (first step in README) | ❌ Not recommended — setup path breaks |
| `docker-compose.yml` | Infrastructure setup (dev prerequisite) | ❌ Not recommended — setup path breaks |
| `.env.example` | Environment template (referenced in README) | ❌ Not recommended — setup path breaks |
| `.gitignore` | Git configuration (automatic pickup at root) | ❌ Not recommended — Git won't find it |

---

### 🚀 MOVE TO `docs/` (7 files)

These are **documentation** and should live in the `docs/` directory:

| File | Current Location | New Location | Rationale |
|------|------------------|--------------|-----------|
| `README.md` | Root | `docs/README.md` + **link from root** | Master docs index; link from root for discoverability |
| `AGENTS.md` | Root | `docs/AGENTS.md` | Team development standards (documentation) |
| `CHECKPOINTS.md` | Root | `docs/CHECKPOINTS.md` | Progress tracking & milestones (documentation) |
| `CLIENT_BRIEF.md` | Root | `docs/CLIENT_BRIEF.md` | Client requirements (documentation) |
| `FOLDER_STRUCTURE_REVIEW.md` | Root | `docs/FOLDER_STRUCTURE_REVIEW.md` | Code hygiene audit (documentation) |
| `HARNESS_CHECKLIST.md` | Root | `docs/HARNESS_CHECKLIST.md` | Demo requirements (documentation) |
| `setup-dev.md` | Root | `docs/SETUP.md` | Developer setup guide (documentation) |

**Benefits:**
- ✅ Cleaner root directory
- ✅ All documentation centralized in `docs/`
- ✅ Easier to navigate (single entry point)
- ✅ Follows Python project conventions

---

### 📋 NEW: CREATE INDEX FILE AT ROOT

**File:** `DOCUMENTATION.md` (root level)

**Purpose:** Master index pointing to all docs, setup, and architecture.

**Content:**
```markdown
# ShiokMart Documentation Index

Quick Links:
- 📖 [Getting Started](docs/SETUP.md) — Developer setup & first run
- 🎯 [Project Brief](docs/CLIENT_BRIEF.md) — Customer requirements
- 🏗️ [Architecture](docs/ARCHITECTURE.md) — System design
- ✅ [Checklist](docs/HARNESS_CHECKLIST.md) — Demo day requirements
- 📊 [Decisions](docs/DECISIONS.md) — Architecture & design decisions
- 👥 [Team Standards](docs/AGENTS.md) — Development practices
- 📈 [Progress](docs/CHECKPOINTS.md) — Weekly milestones
- 🔍 [File Organization](docs/FILE_ORGANIZATION.md) — Where everything is

## Quick Start
```bash
git clone https://github.com/fde-sctp-aieng-PT-Cohort1/team5_shiokmart.git
cd team5_shiokmart
conda env create -f conda-env.yml
conda activate shiokmart
streamlit run shiokmart_app.py
```

See [SETUP.md](docs/SETUP.md) for detailed instructions.
```

---

## Current Structure (9 Nov 2026)

```
docs/
├── INDEX.md                         ← Index of all docs
├── architecture/                    ARCHITECTURE.md, solution_architecture_design.md,
│                                    domain_model.md, customer_path.mmd
├── decisions/                       DECISIONS.md (ADRs)
├── monitoring/                      spend_log.md, TOKEN_TRACKING.md
├── process/                         SETUP.md, TEAM_CHARTER.md, RISK_LOG.md,
│                                    TIMELINE.md, FILE_ORGANIZATION.md
├── project-brief/                   CLIENT_BRIEF.md, CHECKPOINTS.md,
│                                    HARNESS_CHECKLIST.md, README.md
│   └── source/                      Course PDFs (instructor material, committed)
├── data/                            Data audit, quality report, ER diagram, refund report
└── review/                          Historical review documents (not current)

shiokmart/                           app.py, backend.py, data.py, tools.py, config.py,
                                     guardrails.py, intent.py, monitoring.py
scripts/
├── setup/                           mysql_schema.sql, run_mysql_tests.py
├── ocr/                             ocr_labels.py, extract_labels.py, verify_labels.py
├── monitoring/                      check_api.py
└── label_store.py, spend_log.py     (on feat/label-store; not yet on main)
tests/                               unit/, integration/, test_*.py, golden_test_cases.md
```

### Data and derived files

The team zip is the single source of truth for source data, and its layout is used as delivered:

```
data/                                ← git-ignored, from the team zip, never edited
├── sql/shiokmart_commerce.sql
├── tabular/                         3pl_stock_on_hand.xlsx, courier_manifest_jun2026.csv
├── images/product_labels/           label_<SKU>.jpg (64)
└── docs/                            policies/, reviews/, emails/

outputs/                             ← git-ignored, derived by our scripts
├── label_checked.json               extraction output (Whale's file)
├── ocr-tesseract/                   OCR text and line data per label
├── review/                          review queue and manual flags
├── label_extract.json               extraction run output
├── chatbot.sqlite                   LangGraph checkpoints
└── traces.sqlite                    request traces and cost
```

Rules are in [AGENTS.md](../../AGENTS.md) ("Data & Derived Files"). Nothing is copied or renamed in `data/`, and nothing under `data/` or `outputs/` is committed.

---

## Missing Documentation: ADD THESE

### 1. **DECISIONS.md** — Design Decision Record (NEW)

**Purpose:** Centralized record of "why we chose X over Y"

**Location:** `docs/DECISIONS.md`

**Content Template:**
```markdown
# Architecture Decision Record (ADR)

## ADR-001: Read-Only Agent (No Refund Approvals)

**Status:** Accepted (Week 1)

**Context:**
Client brief asks to "apply returns policy correctly."
Team discussed: refund approvals vs. read-only.

**Decision:**
Implement as read-only. Only explain policy, never approve refunds.

**Rationale:**
- Lower risk (no accidental refunds)
- Simpler (no approval workflow)
- Aligns with capstone scope
- Demo-safe

**Alternatives Considered:**
- Human-in-the-loop approvals
  → Rejected: Requires persistence, audit trails, auth framework

**Consequences:**
- ✅ Safer demo
- ✅ Faster implementation
- ❌ Can't auto-approve popular requests
- ❌ Future scaling requires rework

---

## ADR-002: Grounding Over Hallucination

...
```

---

### 2. **DECISIONS_LOG.md** — Ongoing Decision Log (NEW)

**Purpose:** Quick-reference log of weekly decisions

**Location:** `docs/DECISIONS_LOG.md`

**Content:**
```markdown
# Weekly Decision Log

## Week 2 (Nov 8)

**Refactored folder structure**
- Created `shiokmart/` package (moved 6 modules)
- Reorganized `scripts/` into: setup, ocr, monitoring
- Split `tests/` into: unit, integration
- Reason: Professional structure, easier codebase understanding
- Decision Maker: Team5 + Copilot review
- Impact: 28 files reorganized, no functional changes

**Established agentic coding framework**
- Created AGENTS.md with team standards
- Defined 7 core principles (grounding, citations, guardrails, etc.)
- Reason: Enable consistent AI-assisted development
- Decision Maker: Copilot Code Review
- Impact: Future PRs reference AGENTS.md for guidance

...
```

---

### 3. **TEAM_CHARTER.md** — Team Roles & Responsibilities (NEW)

**Purpose:** Define team member roles and decision-making authority

**Location:** `docs/TEAM_CHARTER.md`

**Content:**
```markdown
# Team Charter — ShiokMart

## Team Members

### [Name] — Backend Engineer
**Owns:** shiokmart/ package, database queries, tools

### [Name] — Frontend Engineer  
**Owns:** shiokmart_app.py (Streamlit UI), UX

### [Name] — QA/Testing
**Owns:** tests/, golden test cases, demo rehearsal

### [Name] — DevOps/Infrastructure
**Owns:** scripts/, docker-compose.yml, environment setup

## Decision-Making

**Code Changes:**
- Small fixes: Can commit directly (< 20 lines)
- Features: Must be PR with 1 approval
- Architecture: Must be PR with 2 approvals + linked to ADR

**Escalation:**
- Blocked > 1 hour: Message team chat
- Decision needed: Sync standby (15 min)
- Conflict: Escalate to instructor

**Demo Preparation:**
- Fri 20 Nov: Dry run with hostile Q&A
- Sat 21 Nov: Final checks + pitch rehearsal
```

---

### 4. **RISK_LOG.md** — Risk Register (NEW)

**Purpose:** Track known risks and mitigation

**Location:** `docs/RISK_LOG.md`

**Content:**
```markdown
# Risk Register

## 🔴 HIGH RISKS

### Risk: API Spend Overrun
- **Impact:** Exceed the US$50 team budget before demo
- **Probability:** Medium (depends on intent tuning)
- **Mitigation:** Weekly spend review, hard cap on experiments
- **Owner:** [DevOps lead]
- **Status:** Monitoring (under US$1 logged as of 8 Nov 2026; see docs/monitoring/spend_log.md)

### Risk: OCR Brittleness
- **Impact:** Can't read 10%+ of labels (poor image quality)
- **Probability:** Medium (depends on label variability)
- **Mitigation:** Fallback to manual label entry; test on 20+ samples
- **Owner:** [QA]
- **Status:** Needs testing (golden_test_cases.md item #7)

## 🟡 MEDIUM RISKS

### Risk: Multi-Turn Context Loss
- **Impact:** Follow-up questions don't resolve ("And for that other SKU?")
- **Probability:** Low (LangGraph handles this)
- **Mitigation:** Test in test_conversation.py before demo
- **Owner:** [Backend]
- **Status:** Covered by tests

...
```

---

### 5. **TIMELINE.md** — Project Schedule (NEW)

**Purpose:** Clear milestones and deadlines

**Location:** `docs/TIMELINE.md`

**Content:**
```markdown
# Project Timeline

## Week 1: Data Audit (Due Thu 5 Nov)
- [x] Every file in data/ examined
- [x] ER diagram created
- [x] Architecture proposal drafted
- [x] Trap list (issues) documented

## Week 2: Integration & Retrieval (Due Sat 14 Nov) ← Current
- [ ] Ingestion working on 2+ sources (SQL + images + OCR)
- [ ] One Q&A example with source citations
- [ ] Vision/OCR pipeline functional
- [ ] API spend tracked against budget
- **Current Date:** Nov 8 (6 days left)

## Week 3: Demo Hardening (Final Sprint Fri 20 Nov)
- [ ] Agent + tools complete
- [ ] Guardrails + eval suite (20+ cases) passing
- [ ] Data quality report finished
- [ ] Dress rehearsal with hostile Q&A
- [ ] Pitch (5 min) rehearsed
- **Target Date:** Fri Nov 20

## Demo Day (Sat 21 Nov)
- 5-minute pitch
- 5-minute live demo
- Q&A from judges
- **Target:** 7/10+ score on all rubric items
```

---

## Implementation Roadmap

### Phase 1: Create New Documentation (30 min)

```bash
# Create missing docs
cat > docs/DECISIONS.md          # ADR template + ADR-001, ADR-002
cat > docs/DECISIONS_LOG.md      # Weekly decisions (nov 8 entry)
cat > docs/TEAM_CHARTER.md       # Roles & responsibilities
cat > docs/RISK_LOG.md           # Risks + mitigations
cat > docs/TIMELINE.md           # Project milestones

# Create new root index
cat > DOCUMENTATION.md           # Master index
```

### Phase 2: Move Documentation Files (20 min)

```bash
# Move docs from root to docs/
mv README.md docs/README.md
mv setup-dev.md docs/SETUP.md
mv AGENTS.md docs/AGENTS.md
mv CHECKPOINTS.md docs/CHECKPOINTS.md
mv CLIENT_BRIEF.md docs/CLIENT_BRIEF.md
mv HARNESS_CHECKLIST.md docs/HARNESS_CHECKLIST.md
mv FOLDER_STRUCTURE_REVIEW.md docs/FOLDER_STRUCTURE_REVIEW.md

# Create link from root (for discoverability)
cat > README.md << 'EOF'
# ShiokMart — AI Engineering Capstone

Quick start and documentation links available below.

## 📖 Documentation

**New to the project?** Start here:
- [Getting Started](docs/SETUP.md)
- [Client Brief](docs/CLIENT_BRIEF.md)
- [Architecture](docs/ARCHITECTURE.md)

**Team development?** Read these:
- [Team Standards](docs/AGENTS.md)
- [Team Charter](docs/TEAM_CHARTER.md)
- [Architecture Decisions](docs/DECISIONS.md)

**Demo preparation?** Check:
- [Harness Checklist](docs/HARNESS_CHECKLIST.md)
- [Timeline](docs/TIMELINE.md)
- [Risk Log](docs/RISK_LOG.md)

**Everything else?** See:
- [Full Documentation Index](DOCUMENTATION.md)

## Quick Start

\`\`\`bash
conda env create -f conda-env.yml
conda activate shiokmart
streamlit run shiokmart_app.py
\`\`\`

See [Getting Started](docs/SETUP.md) for detailed steps.
EOF
```

### Phase 3: Update Cross-References (15 min)

```bash
# Find all docs that reference files at root
grep -r "README.md" docs/
grep -r "AGENTS.md" docs/
grep -r "setup-dev.md" docs/

# Update links from root/ to docs/
# Example: [setup-dev.md](setup-dev.md) → [setup-dev.md](docs/SETUP.md)
```

### Phase 4: Commit & Push (10 min)

```bash
git add -A
git commit -m "docs: reorganize documentation and add architecture decision records

CHANGES
-------
- Move 7 documentation files from root to docs/
- Create new root-level index: DOCUMENTATION.md
- Add 5 new documentation files:
  - docs/ARCHITECTURE.md (system design & layers)
  - docs/DECISIONS.md (architecture decision records)
  - docs/DECISIONS_LOG.md (weekly decisions)
  - docs/TEAM_CHARTER.md (roles & responsibilities)
  - docs/RISK_LOG.md (known risks & mitigations)
  - docs/TIMELINE.md (project milestones)
  - docs/FILE_ORGANIZATION.md (this file)

BENEFITS
--------
- Root directory cleaner (8 files vs 15)
- Documentation centralized in docs/
- Master index for easy navigation
- Complete ADR trail for decision tracking
- Team charter clarifies roles
- Risk register enables proactive management

LINKS
-----
See docs/ARCHITECTURE.md for system design
See docs/DECISIONS.md for design rationale
See docs/TEAM_CHARTER.md for roles & responsibilities

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"

git push origin main
```

---

## File Organization Comparison

### Before Refactor

```
Root Level: 12 files
├── Config: 4 (conda-env, docker-compose, .env.example, .gitignore)
├── Entry: 1 (shiokmart_app.py)
├── Docs: 7 (README, AGENTS, CHECKPOINTS, CLIENT_BRIEF, HARNESS, setup-dev, FOLDER_STRUCTURE_REVIEW)

Docs/: 9 files (mixed content)
├── Architecture: 4 (ER diagram, domain model, solution design, spend_log)
├── Data Audit: 3 (data audit, quality report, refund report)
└── Other: 2 (.gitkeep, customer_path.mmd)

Total Clarity: ⭐⭐⭐ (some docs at root, some in docs/)
```

### After Refactor (Recommended)

```
Root Level: 8 files
├── Config: 4 (conda-env, docker-compose, .env.example, .gitignore)
├── Entry: 1 (shiokmart_app.py)
├── Docs: 2 (README.md for quick ref, DOCUMENTATION.md for index)
├── Codebase: 3 (shiokmart/, scripts/, tests/)

Docs/: 16+ files (organized by purpose)
├── Setup & Reference: 1 (SETUP.md)
├── Architecture & Design: 3 (ARCHITECTURE.md, DECISIONS.md, DECISIONS_LOG.md)
├── Team & Process: 3 (AGENTS.md, TEAM_CHARTER.md, RISK_LOG.md)
├── Project Management: 3 (CHECKPOINTS.md, TIMELINE.md, FILE_ORGANIZATION.md)
├── Client & Brief: 1 (CLIENT_BRIEF.md)
├── Demo Preparation: 1 (HARNESS_CHECKLIST.md)
├── Code Quality: 1 (FOLDER_STRUCTURE_REVIEW.md)
└── Data & Architecture: 10+ (diagrams, reports, etc.)

Total Clarity: ⭐⭐⭐⭐⭐ (Everything organized logically)
```

---

## Validation Checklist

After implementing this reorganization:

- [ ] All 8 root-level files are present (config, entry, docs)
- [ ] All docs moved to `docs/` directory
- [ ] DOCUMENTATION.md index created and links work
- [ ] New docs created: ARCHITECTURE, DECISIONS, TIMELINE, TEAM_CHARTER, RISK_LOG
- [ ] All links updated (docs/ references in cross-files)
- [ ] README.md at root links to docs/SETUP.md
- [ ] Git history is clean (single commit for reorganization)
- [ ] Team has reviewed new docs and agreed on processes

---

**Estimated Time to Implement:** ~75 minutes (Phase 1–4)  
**Recommended Timing:** Week 2, after refactor (before Fri 20 Nov)  
**Impact on Demo:** Positive (professional organization impresses judges)

---

## Related Documents

- [ARCHITECTURE.md](./ARCHITECTURE.md) — Detailed system design
- [AGENTS.md](./AGENTS.md) — Team development standards
- [FOLDER_STRUCTURE_REVIEW.md](./FOLDER_STRUCTURE_REVIEW.md) — Code organization audit

---

**Document Prepared By:** Copilot Code Review  
**Date:** 2026-11-08  
**Status:** Proposal (Ready for Team Review)
