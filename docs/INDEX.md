# Documentation Index

**Purpose:** Master table of contents for all ShiokMart documentation.

**Navigation:** Organized by category and use case.

**Last Updated:** 2026-11-08

---

## 📚 Quick Navigation

### 🎯 For Getting Started
- [docs/process/SETUP.md](process/SETUP.md) — Developer environment setup
- [docs/project-brief/CLIENT_BRIEF.md](project-brief/CLIENT_BRIEF.md) — What we're building & why

### ✅ For Demo Preparation & Gate Reviews
- [docs/project-brief/presentation_deck.md](project-brief/presentation_deck.md) — **Demo Day Pitch Deck (5-Minute Script, Slides & Q&A Defense)**
- [docs/review/PDR_DELIVERY_REVIEW.md](review/PDR_DELIVERY_REVIEW.md) — Preliminary Design Review (PDR) & Stage-Gate Transition Report
- [docs/project-brief/Evaluation_Matrix.md](project-brief/Evaluation_Matrix.md) — **Ship-Readiness Evaluation Matrix (Go / No-Go Gates) & Detailed Eval Suite**
- [docs/project-brief/Evaluation_Matrix-chat.md](project-brief/Evaluation_Matrix-chat.md) — Transcript export for Evaluation Matrix design
- [docs/project-brief/HARNESS_CHECKLIST.md](project-brief/HARNESS_CHECKLIST.md) — 8 grading criteria (Grounding, citations, guardrails, error handling, state, human-in-loop, observability, evals)
- [docs/project-brief/CHECKPOINTS.md](project-brief/CHECKPOINTS.md) — Week-by-week milestones (Week 1 ✅ | Week 2 🟡 | Week 3 ⬜ | Demo 📅)
- [docs/review/checkpoint2/README.md](review/checkpoint2/README.md) — Checkpoint 2 evidence screenshots

### 🏗️ For Understanding Architecture
- [ARCHITECTURE.md](#architecture) — System design, layers, data flow
- [solution_architecture_design.md](#architecture) — Architecture diagrams (Mermaid)
- [domain_model.md](#data-model) — Business entities & relationships
- [er_diagram.md](#data-model) — Database schema (ER diagram)
- [customer_path.mmd](#architecture) — User interaction flow (Mermaid)

### 📊 For Understanding Data
- [DATA_ENGINEERING_REVIEW.md](review/DATA_ENGINEERING_REVIEW.md) — Deep-dive Data Engineering review, SSOT, sanitization pipeline, and FAISS vector search design
- [PRD_orders_courier_refunds_audit.md](review/PRD_orders_courier_refunds_audit.md) — PRD & technical spec for cross-source audit of `orders`, `courier_manifest_jun2026.csv`, and `refunds`
- [source-rules.md](data/source-rules.md) — Source precedence, evidence, and unresolved data conflicts
- [data_audit.md](#data-quality) — What data issues were found
- [data_quality_report.md](#data-quality) — How we fixed them (Demo requirement)
- [review_data_audit.md](#data-quality) — Detailed audit findings
- [refund_exceeds_order_report.md](#data-quality) — Bonus finding for CFO

### 📋 For Team & Process
- [AGENTS.md](../AGENTS.md) — Development standards & agentic coding rules
- [DECISIONS.md](#decisions) — Architecture decision records (ADRs)
- [TEAM_CHARTER.md](process/TEAM_CHARTER.md) — Roles & responsibilities
- [ISSUE_LOG.md](process/ISSUE_LOG.md) — Active operational issue register (P1–P4 defects & blockers)
- [RISK_LOG.md](process/RISK_LOG.md) — Risk register & forward-looking mitigation plan
- [TIMELINE.md](process/TIMELINE.md) — Project milestones through demo

### 💰 For Budget & Observability
- [spend_log.md](#observability) — API spend tracking (Updated weekly)

### 🔍 For Project Organization
- [FILE_ORGANIZATION.md](#file-organization) — File structure analysis & proposal
- [FOLDER_STRUCTURE_REVIEW.md](../FOLDER_STRUCTURE_REVIEW.md) — Code hygiene audit

### 🛠️ For Feature & Enhancement Reviews
- [review/refund_eligibility/](review/refund_eligibility/README.md) — Refund eligibility feature enhancement documentation
  - [REFUND_ENHANCEMENT_INDEX.md](review/refund_eligibility/REFUND_ENHANCEMENT_INDEX.md) — Master navigation for refund enhancements
  - [REFUND_ELIGIBILITY_ENHANCEMENT_SUMMARY.md](review/refund_eligibility/REFUND_ELIGIBILITY_ENHANCEMENT_SUMMARY.md) — High-level enhancement summary
  - [REFUND_ELIGIBILITY_ENHANCEMENT_REPORT.md](review/refund_eligibility/REFUND_ELIGIBILITY_ENHANCEMENT_REPORT.md) — Detailed technical report
  - [REFUND_ELIGIBILITY_TEST_REPORT.md](review/refund_eligibility/REFUND_ELIGIBILITY_TEST_REPORT.md) — Comprehensive test results

---

## 📁 Detailed Catalog

### Architecture
**Files:** 4 documents + 2 diagrams

| File | Size | Purpose |
|------|------|---------|
| **ARCHITECTURE.md** | 451 lines | Complete system design with 5 layers, component flows, decision rationale |
| **solution_architecture_design.md** | 338 lines | High-level architecture diagrams (Mermaid flowcharts) |
| **customer_path.mmd** | 9 lines | Customer interaction sequence (Mermaid) |
| **domain_model.md** | 201 lines | Business entities, relationships, and domain constraints |

**How to Use:**
- Start with `ARCHITECTURE.md` for overview
- Drill into diagrams in `solution_architecture_design.md`
- Reference `domain_model.md` for business rules

**Best For:** Judges, new developers, architecture reviews

---

### Data Model & Schema

**Files:** 2 diagrams + 5 quality reports

| File | Size | Purpose |
|------|------|---------|
| **er_diagram.md** | 149 lines | MySQL schema in ER diagram (Mermaid) |
| **data_audit.md** | 15 lines | Quick summary of data issues found |
| **data_quality_report.md** | 40 lines | How issues were resolved (**Demo requirement #4**) |
| **review_data_audit.md** | 37 lines | Detailed audit findings |
| **refund_exceeds_order_report.md** | 52 lines | Bonus finding: refunds > order value |
| **source-rules.md** | Source guide | Governing sources, precedence rationale, and open conflicts |

**How to Use:**
- Reference `er_diagram.md` for DB schema questions
- Use `data_quality_report.md` for demo (shows you handled messy data)
- Check `review_data_audit.md` for technical details
- Consult `source-rules.md` for fact-specific source precedence and unresolved conflicts

**Best For:** Judges (demo), developers (schema reference), data team

---

### Architecture Decisions

**Files:** 1 document

| File | Size | Purpose |
|------|------|---------|
| **DECISIONS.md** | 352 lines | 6 Architecture Decision Records (ADRs) with context, rationale, alternatives |

**ADRs Included:**
1. Read-only agent (no refund approvals)
2. Grounding over hallucination
3. Guardrails in code, not prompts
4. Modular package architecture
5. Three-layer testing
6. Single-operator demo (no auth)

**How to Use:**
- Reference when justifying design choices
- Add new ADRs when making significant decisions
- Use as template for future architecture work

**Best For:** Judges, team discussions, documenting "why"

---

### Data Quality & Observability

**Files:** 1 document

| File | Size | Purpose |
|------|------|---------|
| **spend_log.md** | 15 lines | API spend tracking (Updated weekly on Friday) |

**How to Use:**
- Run `scripts/monitoring/check_api.py` weekly
- Update with cumulative spend, daily rates, projection
- Reference for budget compliance

**Best For:** Budget tracking, team accountability

---

### Project Organization & Process

**Files:** 2 analysis documents

| File | Size | Purpose |
|------|------|---------|
| **FILE_ORGANIZATION.md** | 405 lines | Current file organization + recommendations for improvement |
| **FOLDER_STRUCTURE_REVIEW.md** | (parent) | Code hygiene audit (7.5/10 → 9/10 after refactor) |

**How to Use:**
- Reference for where files should go
- Use for onboarding new team members
- Update if structure changes

**Best For:** Team navigation, future organization decisions

---

## 📊 Documentation Statistics

| Category | Files | Lines | Purpose |
|----------|-------|-------|---------|
| **Architecture** | 4 | 999 | System design & flows |
| **Data Model** | 5 | 294 | Schema, audit, quality |
| **Decisions** | 1 | 352 | Design rationale |
| **Observability** | 1 | 15 | Budget tracking |
| **Organization** | 2 | 405 | File structure |
| **TOTAL** | 13 | 2065 | Complete documentation |

---

## 🗂️ Recommended Organization

### Current: Flat Structure
```
docs/
├── ARCHITECTURE.md
├── DECISIONS.md
├── FILE_ORGANIZATION.md
├── customer_path.mmd
├── data_audit.md
├── data_quality_report.md
├── domain_model.md
├── er_diagram.md
├── refund_exceeds_order_report.md
├── review_data_audit.md
├── solution_architecture_design.md
└── spend_log.md
```

### Proposed: Organized Structure
```
docs/
├── INDEX.md                    ← Master table of contents
│
├── architecture/               ← System design (4 files)
│   ├── ARCHITECTURE.md
│   ├── solution_architecture_design.md
│   ├── domain_model.md
│   └── customer_path.mmd
│
├── data/                       ← Data model & quality (5 files)
│   ├── er_diagram.md
│   ├── data_audit.md
│   ├── data_quality_report.md
│   ├── review_data_audit.md
│   └── refund_exceeds_order_report.md
│
├── decisions/                  ← Decision records (1 file)
│   └── DECISIONS.md
│
├── process/                    ← Process & organization (2 files)
│   ├── FILE_ORGANIZATION.md
│   └── FOLDER_STRUCTURE_REVIEW.md
│
└── monitoring/                 ← Budget & tracking (1 file)
    └── spend_log.md
```

---

## ✅ Current State Assessment

### Strengths ✅
- ✅ All critical docs exist (architecture, data, decisions)
- ✅ Good coverage of demo requirements (data quality report exists)
- ✅ Diagrams included (Mermaid ER, architecture flows)
- ✅ Recent additions (ARCHITECTURE.md, DECISIONS.md)

### Weaknesses ⚠️
- ⚠️ Flat structure (13 files at same level = hard to navigate)
- ⚠️ No subdirectories (related docs not grouped)
- ⚠️ Missing: SETUP.md (setup instructions), TEAM_CHARTER.md, RISK_LOG.md, TIMELINE.md
- ⚠️ No master index (this file just created)

### Recommendations 🎯

| Priority | Action | Effort | Impact |
|----------|--------|--------|--------|
| 🔴 HIGH | Create subdirectories (architecture/, data/, decisions/, etc.) | 15 min | Navigate faster |
| 🔴 HIGH | Move files into logical subdirectories | 10 min | Better organization |
| 🟡 MEDIUM | Create INDEX.md (this file) as master index | 5 min | Easy discovery |
| 🟡 MEDIUM | Update cross-references in docs | 10 min | Links still work |
| 🟢 LOW | Add missing docs (SETUP, TEAM_CHARTER, RISK_LOG) | 20 min | Complete coverage |

---

## 🚀 Next Steps

### Phase 1: Add Master Index (Already Done)
- ✅ INDEX.md created (this file)
- ✅ Quick navigation links added
- ✅ Catalog organized by category

### Phase 2: Create Subdirectories (Recommended This Week)
```bash
mkdir -p docs/architecture docs/data docs/decisions docs/process docs/monitoring
```

### Phase 3: Move Files (Recommended This Week)
```bash
# Architecture
mv docs/solution_architecture_design.md docs/architecture/
mv docs/domain_model.md docs/architecture/
mv docs/customer_path.mmd docs/architecture/

# Data
mv docs/er_diagram.md docs/data/
mv docs/data_audit.md docs/data/
mv docs/data_quality_report.md docs/data/
mv docs/review_data_audit.md docs/data/
mv docs/refund_exceeds_order_report.md docs/data/

# Decisions
mv docs/DECISIONS.md docs/decisions/

# Process
mv docs/FILE_ORGANIZATION.md docs/process/

# Monitoring
mv docs/spend_log.md docs/monitoring/
```

### Phase 4: Add Missing Docs (Before Demo)
- SETUP.md (developer environment setup)
- TEAM_CHARTER.md (team roles & responsibilities)
- RISK_LOG.md (known risks & mitigations)
- TIMELINE.md (project milestones)

### Phase 5: Update Links (Final)
- Update all cross-references to use new paths
- Verify all links work: `docs/architecture/ARCHITECTURE.md` etc.
- Update root `DOCUMENTATION.md` with new structure

---

## 📋 Implementation Checklist

### Create Subdirectories
- [ ] `docs/architecture/`
- [ ] `docs/data/`
- [ ] `docs/decisions/`
- [ ] `docs/process/`
- [ ] `docs/monitoring/`

### Move Files
- [ ] `solution_architecture_design.md` → `docs/architecture/`
- [ ] `domain_model.md` → `docs/architecture/`
- [ ] `customer_path.mmd` → `docs/architecture/`
- [ ] `er_diagram.md` → `docs/data/`
- [ ] `data_audit.md` → `docs/data/`
- [ ] `data_quality_report.md` → `docs/data/`
- [ ] `review_data_audit.md` → `docs/data/`
- [ ] `refund_exceeds_order_report.md` → `docs/data/`
- [ ] `DECISIONS.md` → `docs/decisions/`
- [ ] `FILE_ORGANIZATION.md` → `docs/process/`
- [ ] `spend_log.md` → `docs/monitoring/`

### Create Missing Docs
- [ ] `docs/SETUP.md` (developer setup instructions)
- [ ] `docs/TEAM_CHARTER.md` (roles & responsibilities)
- [ ] `docs/RISK_LOG.md` (risk register)
- [ ] `docs/TIMELINE.md` (project milestones)

### Update Cross-References
- [ ] Find all links pointing to docs/
- [ ] Update paths to new subdirectories
- [ ] Test all links work

### Commit
- [ ] Single clean commit: "docs: organize documentation into logical subdirectories"
- [ ] Include rationale in commit message
- [ ] Push to main

---

## 📖 How to Use This Index

**Finding Documentation:**
1. Know what you're looking for? → Use **Quick Navigation** at top
2. Need to browse by category? → Use **Detailed Catalog** section
3. Want to understand organization? → See **Recommended Organization**
4. Ready to organize? → Follow **Implementation Checklist**

**For Judges:**
- Start with [ARCHITECTURE.md](./ARCHITECTURE.md)
- Then [data_quality_report.md](./data/data_quality_report.md) (Demo requirement #4)
- Reference [DECISIONS.md](./decisions/DECISIONS.md) for design rationale
- Check [HARNESS_CHECKLIST.md](../HARNESS_CHECKLIST.md) for all 7 requirements

**For Team Members:**
- [SETUP.md](./SETUP.md) — First time setup
- [AGENTS.md](../docs/AGENTS.md) — Development standards
- [FILE_ORGANIZATION.md](./process/FILE_ORGANIZATION.md) — Where files go
- [DECISIONS.md](./decisions/DECISIONS.md) — Why we made choices
- [TIMELINE.md](./TIMELINE.md) — Project deadlines

**For New Developers:**
1. Read [SETUP.md](./SETUP.md) (5 min)
2. Read [ARCHITECTURE.md](./ARCHITECTURE.md) (15 min)
3. Skim [domain_model.md](./architecture/domain_model.md) (5 min)
4. Check [AGENTS.md](../docs/AGENTS.md) (10 min)
5. Ready to code!

---

**Document Version:** 0.1  
**Last Updated:** 2026-11-08  
**Next Review:** After documentation organization completes (Phase 1-5)  
**Owner:** Team5 + Copilot Code Review
