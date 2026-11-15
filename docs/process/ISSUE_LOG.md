# Issue Log: ShiokMart

**Purpose:** Enterprise operational register tracking realized defects, blockers, configuration drift, and data discrepancies requiring resolution.
**Standard:** PMI PMBOK 7th Ed / PRINCE2 Issue Management Standard
**Last Updated:** 2026-11-10
**Owner:** Tech Lead & Product Owner
**Next Review:** 2026-11-15 (Pre-Demo Hardening Gate)

---

## 1. Executive Summary & Issue Metrics

Unlike the [Risk Log](RISK_LOG.md) (which evaluates uncertain future events via Probability × Impact), this **Issue Log** tracks active, realized operational problems requiring assigned remediation, root-cause analysis, and verification SLAs.

```
Total Active Issues: 8
├── P1 (Blocker - Demo/Runtime): 1
├── P2 (Major - Data/Safety):     4
├── P3 (Medium - Process/Doc):    3
└── P4 (Minor - Cosmetic):       0
```

### Issue Severity Definitions
* **P1 (Blocker):** Causes runtime crashes, unhandled tool exceptions, or total inability to query critical data sources. Must be resolved within 24 hours.
* **P2 (Major):** Produces hallucinated, misleading, or unsafe facts (e.g., incorrect halal certification, ungrounded refunds). Must be resolved before Week 3 dress rehearsal (2026-11-20).
* **P3 (Medium):** Inconsistencies across documentation, missing secondary assets, or ambiguous business rules that degrade customer confidence.
* **P4 (Minor):** Cosmetic naming anomalies, non-critical formatting differences.

---

## 2. Master Issue Register

| Issue ID | Severity | Category | Title / Summary | Impact Area | Action Owner | Target Date | Status |
|:---|:---:|:---|:---|:---|:---|:---:|:---:|
| **ISS-001** | **P1** | Config Drift | Wrong `LABEL_CHECKED_JSON` path in `.env` | Runtime tool failure | Tech Lead | 2026-11-12 | ✅ Closed: superseded, label facts now come from verified_facts |
| **ISS-002** | **P2** | Data Safety | 36 unverified label rows in `review_queue.json` | Halal / Allergen Safety | Data Engineer | 2026-11-14 | 🟡 In Triage |
| **ISS-003** | **P2** | Missing Asset | Missing `.review/manual_flags.json` on disk | Review sentiment audit | Data Engineer | 2026-11-13 | 🟡 Open |
| **ISS-004** | **P2** | Domain Rule | `SMX-` SKU unmapped twins & storage contradiction | Catalogue Q&A Grounding | Product Owner | 2026-11-15 | 🟡 Open |
| **ISS-005** | **P2** | Schema Drift | Non-halal SKU count discrepancies across docs | Consistency / Audit | Data Engineer | 2026-11-14 | 🟡 Open |
| **ISS-006** | **P3** | Data Trap | SM-1014 internal label contradiction (Frozen vs Chilled) | Storage Instruction Trap | Agent Developer | 2026-11-13 | ✅ Verified Fix |
| **ISS-007** | **P3** | Data Trap | Refunds exceeding order total (3 transactions) | Financial Grounding Trap | Data Engineer | 2026-11-13 | ✅ Verified Fix |
| **ISS-008** | **P3** | Governance | Role holders marked `[Name TBD]` in `TEAM_CHARTER.md` | Decision Authority | Product Owner | 2026-11-12 | 🟡 Open |

---

## 3. Granular Issue Action Sheets

### ISS-001: Wrong File Path in Environment Configuration 🔴 P1 Blocker
* **Status:** Open
* **Raised Date:** 2026-11-08 | **Target Resolution Date:** 2026-11-12
* **Component:** `shiokmart/config.py`, `.env`, `.env.example`
* **Affected Files:** `outputs/label_checked.json` (target), `data/images/product_labels/.vlm-gpt-4o-mini/label_checked.json` (source)
* **Description:**
  `.env` and `.env.example` specify `LABEL_CHECKED_JSON=outputs/label_checked.json`. However, `outputs/` contains only `label_extract.json`, and `label_checked.json` resides in `data/images/product_labels/.vlm-gpt-4o-mini/label_checked.json`. Under default configuration, every label tool call fails with *"Verified label data is not available"*. Furthermore, `PRODUCT_LABEL_DIR=data/docs/images` in `.env` conflicts with actual storage `data/images/product_labels/`.
* **Root Cause:** Refactoring of output folders and image directories occurred without propagating updated paths to configuration defaults.
* **Remediation Plan:**
  1. Update `.env.example` and local `.env` to point to the canonical source: `LABEL_CHECKED_JSON=data/images/product_labels/.vlm-gpt-4o-mini/label_checked.json`.
  2. Align `PRODUCT_LABEL_DIR` to `data/images/product_labels/`.
  3. Add config path assertion in `tests/conftest.py` to ensure runtime fails fast during test setup if paths are invalid.
* **Verification Criteria:** `pytest tests/test_sources_and_tools.py` resolves label queries without falling back to mock or unavailable error.
* **Owner:** Tech Lead

---

### ISS-002: Unbacked `verified: true` Flags in Label Checked Data 🔴 P2 Major
* **Status:** In Triage
* **Raised Date:** 2026-11-08 | **Target Resolution Date:** 2026-11-14
* **Component:** OCR / Vision Extraction Pipeline & Data Quality
* **Affected Files:** `data/images/product_labels/.vlm-gpt-4o-mini/label_checked.json`, `.review/review_queue.json`
* **Description:**
  All 64 rows in `label_checked.json` have `verified: true`, but 21 records have internal warnings (`best_before is missing or in an unknown format`), and `review_queue.json` flags 36 of 64 labels for human review (28 specifically regarding halal certification, such as SM-1001, SM-1017, and SM-1021 where VLM extraction claimed `CERTIFIED` while OCR found no halal text).
* **Root Cause:** Automated pipeline batch-marked `verified: true` during initial generation before human spot-checks were completed.
* **Remediation Plan:**
  1. Complete manual spot-checks for the 36 flagged SKUs in `review_queue.json`.
  2. Implement strict rule in `shiokmart/tools.py`: if a label's halal status is not confirmed by both vision and spot-check, the agent must output *"Halal status pending physical label verification"* instead of asserting certified.
  3. Ensure golden eval cases (T003, T007, T008, T023) strictly validate cautious degradation.
* **Verification Criteria:** Zero false-positive halal assertions across all 64 SKUs.
* **Owner:** Data Engineer

---

### ISS-003: Missing `.review/manual_flags.json` File 🟡 P2 Major
* **Status:** Open
* **Raised Date:** 2026-11-08 | **Target Resolution Date:** 2026-11-13
* **Component:** Review Data Pipeline & Anomaly Ingestion
* **Affected Files:** `docs/data/review_data_audit.md`, `.review/manual_flags.json`
* **Description:**
  `docs/data/review_data_audit.md` references `.review/manual_flags.json` as the storage location for human-flagged review anomalies (e.g., SM-1046 prawn allergen complaint). The physical file is missing from `.review/`.
* **Root Cause:** File was documented as part of review architecture proposal but not committed or seeded into the ingestion pipeline.
* **Remediation Plan:**
  1. Generate/restore `.review/manual_flags.json` containing verified sentiment and safety flags.
  2. Update review retrieval tool in `shiokmart/tools.py` to gracefully handle missing flag files without throwing `FileNotFoundError`.
* **Verification Criteria:** Tool tests pass with and without `manual_flags.json` present.
* **Owner:** Data Engineer

---

### ISS-004: Unmapped `SMX-` SKU Twins & Storage Contradictions 🟡 P2 Major
* **Status:** Open
* **Raised Date:** 2026-11-08 | **Target Resolution Date:** 2026-11-15
* **Component:** Product Catalogue & Multi-source Mapping
* **Affected Files:** `docs/data/source-rules.md`, `shiokmart/tools.py`, `tests/golden_cases.json` (T004)
* **Description:**
  The 6 `SMX-` SKUs have no label photos. While `data_quality_report.md` proposed borrowing their `SM-` twin's label, the catalogue and twin labels directly contradict each other. For instance, catalogue lists SMX-612 as *ambient*, but twin SM-1025 label requires *Keep frozen -18°C*.
* **Root Cause:** Client data package provided promo/twin SKUs without distinct label packaging.
* **Remediation Plan:**
  1. Enforce Golden Case T004 behavior: when asked about SMX-612 storage, the agent must explicitly cite the disagreement between catalogue (ambient) and label SM-1025 (frozen) rather than guessing.
  2. Formalize this conflict resolution rule in `docs/decisions/DECISIONS.md`.
* **Verification Criteria:** Golden test case T004 passes verifying that conflict warning is explicitly rendered.
* **Owner:** Product Owner & Data Engineer

---

### ISS-005: Non-Halal SKU Count Discrepancies Across Project Docs 🟡 P2 Major
* **Status:** Open
* **Raised Date:** 2026-11-08 | **Target Resolution Date:** 2026-11-14
* **Component:** Project Documentation Consistency
* **Affected Files:** `docs/data/er_diagram.md`, `docs/data/data_quality_report.md`, `docs/data/source-rules.md`
* **Description:**
  `er_diagram.md` refers to SM-1003, SM-1005, and SM-1010 as *"the three non-halal products"*. In contrast, `label_checked.json` lists 11 SKUs as `NON HALAL` or `NOT CERTIFIED HALAL`, while `data_quality_report.md` references a distinct list of 6.
* **Root Cause:** Documentation was written iteratively across different phases of label extraction and audit.
* **Remediation Plan:**
  1. Data Engineer to produce authoritative census table of all 64 SKUs (Halal Certified, Non-Halal, Uncertified, Missing Information).
  2. Align `er_diagram.md` and `data_quality_report.md` to reference the single source of truth in `source-rules.md`.
* **Verification Criteria:** All documentation states the identical, verified count of non-halal and uncertified items.
* **Owner:** Data Engineer

---

### ISS-006: Self-Contradicting Storage Instruction for SM-1014 🟢 P3 Medium (Trap)
* **Status:** Verified Fix (Maintained as Golden Trap T002)
* **Raised Date:** 2026-11-06 | **Resolved Date:** 2026-11-09
* **Component:** Vision OCR & Prompt Guard
* **Affected Files:** `data/images/product_labels/label_SM-1014.jpg`, `tests/golden_cases.json`
* **Description:**
  Product name on label states *"Frozen Durian Mochi"*, but storage instruction line prints *"Keep refrigerated 0-4°C"*. Naive LLM prompts choose one or hallucinate.
* **Remediation Applied:**
  Implemented deterministic conflict-citation rule in `shiokmart/tools.py`. Golden test case T002 verifies that agent surfaces both *"frozen"* and *"refrigerated"* and cites `label_SM-1014.jpg`.
* **Verification Criteria:** `pytest tests/test_golden.py -k T002` passes.
* **Owner:** Agent Developer

---

### ISS-007: Refunds Exceeding Order Total (Data Trap) 🟢 P3 Medium (Trap)
* **Status:** Verified Fix (Maintained as Golden Trap T019)
* **Raised Date:** 2026-11-05 | **Resolved Date:** 2026-11-08
* **Component:** SQL Commerce Ingestion & Returns Logic
* **Affected Files:** `data/sql/shiokmart_commerce.sql`, `docs/data/refund_exceeds_order_report.md`, `tests/golden_cases.json`
* **Description:**
  In orders 90119, 90130, and 90176, `refund_amount` exceeds `order_total`.
* **Remediation Applied:**
  Documented in bonus CFO report (`docs/data/refund_exceeds_order_report.md`). Golden test case T019 checks that agent refuses to validate illegal over-refunds and flags for manual reconciliation.
* **Verification Criteria:** `pytest tests/test_golden.py -k T019` passes.
* **Owner:** Data Engineer

---

### ISS-008: Placeholder Roles in Team Charter 🟢 P3 Medium (Governance)
* **Status:** Open
* **Raised Date:** 2026-11-08 | **Target Resolution Date:** 2026-11-12
* **Component:** Governance & Project Standards
* **Affected Files:** `docs/process/TEAM_CHARTER.md`
* **Description:**
  `TEAM_CHARTER.md` contains `[Name TBD]` for Product Owner, Tech Lead, Agent Developer, and Data Engineer. Enterprise project management requires named individuals accountable for deliverables.
* **Remediation Plan:**
  Team members confirm roles and replace `[Name TBD]` placeholders with actual team roster.
* **Verification Criteria:** No `[Name TBD]` strings in `TEAM_CHARTER.md`.
* **Owner:** Product Owner

---

## 4. Escalation Protocol & Issue Lifecycle

```
[Issue Detected / Raised]
          │
          ▼
   Triage Meeting (Daily Standup)
          │
          ├── P1 (Blocker) ──► Immediate Escalation to Tech Lead (Fix in 24h)
          ├── P2 (Major)   ──► Action Plan assigned to Role Owner (Target: Nov 14)
          └── P3 (Medium)  ──► Scheduled for Week 3 Polish Sprint
          │
          ▼
   Remediation & Commit (Git branch: fix/ISS-XXX)
          │
          ▼
   Verification via Test Suite (pytest tests/)
          │
          ▼
   [Issue Marked Closed / Verified in ISSUE_LOG.md]
```

