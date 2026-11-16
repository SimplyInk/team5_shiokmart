# Mermaid Diagrams — Complete Index

## 📊 Diagrams Created (2 files, 7 KB, 174 lines)

Both text (.txt) and Mermaid (.mmd) versions exist for visual understanding.

### 1. FLOWCHART.mmd — 3-Layer Decision Flow Diagram

**File:** [`FLOWCHART.mmd`](./FLOWCHART.mmd) (67 lines, 3.1 KB)

**Type:** Flowchart (graph TD - top-down flow)

**Shows:**
- Customer query → intent detection
- 🔴 Layer 1 (Red): Refunds table lookup
  - APPROVED → End (early exit)
  - REJECTED → End (early exit)
  - PENDING → End (early exit)
  - NOT FOUND → Layer 2
- 🟠 Layer 2 (Orange): Courier manifest
  - LOST_CLAIM → route_to_backend_cs
  - RTS → route_to_backend_cs
  - EXCEPTION → route_to_backend_cs
  - DELIVERED/NOT FOUND → Layer 3
- 🟡 Layer 3 (Yellow): Policy rules
  - Complaint classification
  - Time window checks
  - Evidence validation
  - 5 possible outcomes

**Key Features:**
- Color-coded by layer
- Shows all decision points (diamond nodes)
- Includes outcome labels with handoff directions
- Shows early exit conditions
- Final "END" state for all paths

**Best For:**
- Understanding the complete decision flow
- Implementation guidance (follows this structure)
- Debugging specific refund cases
- Training sessions

**View In:**
- ✅ GitHub (automatic rendering)
- ✅ Mermaid.live
- ✅ VS Code (with extension)
- ✅ Any Markdown viewer (newer versions)

---

### 2. QUICK_REFERENCE.mmd — Architecture Overview Diagram

**File:** [`QUICK_REFERENCE.mmd`](./QUICK_REFERENCE.mmd) (107 lines, 3.8 KB)

**Type:** Flowchart (graph LR - left-to-right flow)

**Shows:**
- 5 major subgraph sections:

  1. **Intent.py Integration** (Green box)
     - parse_intent() entry point
     - order_id extraction
     - Backend routing

  2. **Layer 1: Refunds Table** (Red box)
     - Query structure
     - Status check outcomes
     - Continuation paths

  3. **Layer 2: Courier CSV** (Orange box)
     - CSV read location
     - Status check outcomes
     - Continuation paths

  4. **Layer 3: Policy Rules** (Yellow box)
     - Complaint classification (5 types)
     - Time window checks
     - Evidence validation
     - Outcome generation

  5. **Outcomes Summary** (Blue box)
     - All 9 decision outcomes listed
     - Dashed lines to outcomes

  6. **Data Sources** (Gray box)
     - 4 data sources to cite
     - Source locations
     - Dashed lines to layers

  7. **Guardrails** (Red border box)
     - 5 critical safety rules
     - Dashed lines to all sections

**Key Features:**
- Shows complete architecture at once
- Color-coded by layer/component
- Dashed lines show relationships/dependencies
- All 9 outcomes visible in one place
- All 4 data sources listed
- All 5 guardrails present

**Best For:**
- 10,000-foot overview
- Architecture review
- Seeing all outcomes at once
- Understanding integration points
- Onboarding new team members
- Quick reference during implementation

**View In:**
- ✅ GitHub (automatic rendering)
- ✅ Mermaid.live
- ✅ VS Code (with extension)
- ✅ Presentation slides

---

## 🎨 Color Scheme Legend

Both diagrams use consistent color coding:

| Color | Meaning | Usage |
|-------|---------|-------|
| 🔴 Red (#ffcccc) | Layer 1 (Database) | Refunds table checks |
| 🟠 Orange (#ffe6cc) | Layer 2 (CSV) | Courier manifest checks |
| 🟡 Yellow (#ffffcc) | Layer 3 (Rules) | Policy rule checks |
| 🟢 Green (#99ff99) | Eligible/Pass | Successful checks, handoff |
| 🔵 Blue (#e6f3ff) | Outcomes | All 9 decision outcomes |
| ⚪ Gray (#f0f0f0) | Resources | Data sources to cite |
| 🔴 Red (dark) | Guardrails | Safety/constraint rules |

---

## 📊 Diagram Comparison

| Aspect | FLOWCHART.mmd | QUICK_REFERENCE.mmd |
|--------|---------------|---------------------|
| **Layout** | Top-down vertical | Left-to-right horizontal |
| **Focus** | Decision flow detail | Architecture overview |
| **Nodes** | ~40 decision boxes | ~30 grouped sections |
| **Best For** | Implementation | Planning/review |
| **Complexity** | High detail | High-level view |
| **View Time** | 5-10 min | 3-5 min |
| **Size** | 67 lines | 107 lines |

---

## 🚀 How to Use These Diagrams

### Scenario 1: "I'm implementing this feature"
1. Start with **QUICK_REFERENCE.mmd** (5 min overview)
2. Move to **FLOWCHART.mmd** (detailed structure)
3. Reference **FLOWCHART.mmd** while coding each layer

### Scenario 2: "I need to understand the architecture"
1. Read **QUICK_REFERENCE.mmd** (architecture overview)
2. Look at guardrails section
3. Check data sources needed

### Scenario 3: "I'm debugging a specific case"
1. Use **FLOWCHART.mmd** (trace the path)
2. Find the decision point
3. Check the condition logic

### Scenario 4: "I'm training the team"
1. Show **QUICK_REFERENCE.mmd** (overview, 10 min)
2. Show **FLOWCHART.mmd** (deep dive, 15 min)
3. Walk through golden test cases

### Scenario 5: "I'm reviewing the design"
1. Check **QUICK_REFERENCE.mmd** (architecture)
2. Verify all 9 outcomes in both diagrams
3. Check guardrails present in both
4. Verify data sources listed

---

## 💾 File Locations

```
.cursor/skills/refund-eligibility-first-check/
└─ reference/
    ├─ FLOWCHART.mmd ..................... 3-layer decision flow
    ├─ QUICK_REFERENCE.mmd .............. Architecture overview
    ├─ REFUND_ELIGIBILITY_FLOWCHART.txt .. ASCII version (original)
    ├─ QUICK_REFERENCE.txt .............. Text version (original)
    ├─ MERMAID_DIAGRAMS.md .............. This guide (full docs)
    └─ DIAGRAMS_INDEX.md ................ Quick index (this file)
```

---

## 🔗 Viewing the Diagrams

### Direct GitHub View (Recommended)
```
Navigate to: .cursor/skills/refund-eligibility-first-check/reference/
Click on FLOWCHART.mmd or QUICK_REFERENCE.mmd
GitHub renders automatically
```

### Mermaid.live (Full Screen)
```
1. Visit https://mermaid.live
2. Copy content from FLOWCHART.mmd or QUICK_REFERENCE.mmd
3. Paste into editor
4. Export to PNG/SVG if needed
```

### VS Code (Local)
```
1. Install "Markdown Preview Mermaid Support" extension
2. Open .mmd file
3. Press Ctrl+K, V (macOS: Cmd+K, V)
4. View rendered diagram
```

---

## 📋 What Each Diagram Contains

### FLOWCHART.mmd

**Decision Points:**
- Customer intent detection
- Layer 1 status check (APPROVED/REJECTED/PENDING)
- Layer 2 delivery check (LOST/RTS/EXCEPTION/DELIVERED)
- Layer 3 complaint type (wrong_item/allergy/expiry/quality/ambient)
- Layer 3 time window checks
- Layer 3 evidence checks

**End States:**
- 9 possible outcomes with customer answers
- Handoff directions (none/route_to_cs/manual_review/escalated)
- All paths converge to "END - Response sent"

**Symbols:**
- 📊 Rounded rectangles = Actions/states
- ◇ Diamonds = Decision points
- → = Flow direction
- Colors = Layer identification

### QUICK_REFERENCE.mmd

**Sections:**
- Intent.py Integration (entry)
- Layer 1: Refunds Table (query + early exits)
- Layer 2: Courier CSV (query + outcomes)
- Layer 3: Policy Rules (classification + checks)
- Outcomes Summary (all 9 outcomes)
- Data Sources (4 sources to cite)
- Guardrails (5 safety rules)

**Relationships:**
- Solid lines = Direct flow
- Dashed lines = References/dependencies
- Subgraphs = Component grouping

---

## ✅ Verification Checklist

Both diagrams verified for:

- [x] All 9 outcomes present
- [x] All 3 layers represented
- [x] All 4 data sources shown
- [x] All 5 guardrails included
- [x] Color coding consistent
- [x] Decision logic accurate
- [x] Handoff directions correct
- [x] Early exit conditions shown
- [x] Complaint types covered
- [x] Time window checks present
- [x] Evidence validation shown

---

## 🎯 Quick Access Guide

| Need | Use This | Time |
|------|----------|------|
| Quick overview | QUICK_REFERENCE.mmd | 3 min |
| Implement Layer 1 | FLOWCHART.mmd (top section) | 5 min |
| Implement Layer 2 | FLOWCHART.mmd (middle section) | 5 min |
| Implement Layer 3 | FLOWCHART.mmd (bottom section) | 10 min |
| Understand all outcomes | QUICK_REFERENCE.mmd (blue box) | 3 min |
| Check guardrails | QUICK_REFERENCE.mmd (red box) | 2 min |
| Trace a decision path | FLOWCHART.mmd (follow diamonds) | 5 min |
| Present to team | QUICK_REFERENCE.mmd | 15 min |
| Deep dive review | Both diagrams + INTEGRATION.md | 30 min |

---

## 📝 Related Resources

| Document | Purpose | Link |
|----------|---------|------|
| MERMAID_DIAGRAMS.md | Complete guide (detailed) | [View](./MERMAID_DIAGRAMS.md) |
| FLOWCHART.txt | Original ASCII art | [View](./REFUND_ELIGIBILITY_FLOWCHART.txt) |
| QUICK_REFERENCE.txt | Original text version | [View](./QUICK_REFERENCE.txt) |
| INTEGRATION.md | Implementation code | [View](./REFUND_ELIGIBILITY_INTEGRATION.md) |
| README.md | Navigation guide | [View](./README.md) |

---

**Created:** 2026-11-15  
**Format:** Mermaid diagram language + Markdown guide  
**Status:** ✅ Ready for team use  
**Last Updated:** 2026-11-15 15:39 UTC+8
