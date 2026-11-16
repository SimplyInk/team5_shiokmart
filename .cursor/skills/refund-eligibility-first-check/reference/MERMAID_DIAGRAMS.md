# Refund Eligibility Skill — Mermaid Diagrams

This document provides interactive Mermaid diagrams for visual understanding of the refund eligibility flow and quick reference architecture.

---

## 1. 3-Layer Decision Flow (FLOWCHART.mmd)

**Use this when:** You need to understand the exact decision path a refund request takes through all three data layers.

**What it shows:**
- Customer request → intent detection
- Layer 1: Refunds table lookup (early exits)
- Layer 2: Courier manifest check (June orders only)
- Layer 3: Policy rules application
- 9 possible outcomes with handoffs

**Visual highlights:**
- 🔴 Red = Layer 1 (database check)
- 🟠 Orange = Layer 2 (courier check)
- 🟡 Yellow = Layer 3 (policy rules)
- ✅ Green = Pass/eligible outcomes
- ❌ Red = Rejection outcomes
- ⏳ Gray = End states

**Best for:**
- Understanding the complete flow
- Implementing the three-layer decision logic
- Training/onboarding team members
- Architecture review

```mermaid
graph TD
    Start["👤 Customer: 'Refund for order SM-1001?'"]
    Start --> Route["🔄 route_intent() [backend.py]<br/>Detects intent='refund'<br/>Extracts order_id"]
    Route --> Execute["▶️ execute_refund_tool()"]
    
    Execute --> L1["<b>🔴 LAYER 1: Refunds Table MySQL</b><br/>SELECT * FROM refunds<br/>WHERE order_id = ?"]
    
    L1 --> L1Check{Refund<br/>Found?}
    
    L1Check -->|APPROVED| L1Approved["✅ already_approved<br/>Answer: 'Refund $X<br/>approved, 5-7 days'<br/>Handoff: NONE"]
    L1Check -->|REJECTED| L1Rejected["❌ already_rejected<br/>Answer: 'Declined<br/>because {reason}'<br/>Handoff: NONE"]
    L1Check -->|PENDING| L1Pending["⏳ pending_review<br/>Answer: 'Under review<br/>48 hours'<br/>Handoff: NONE"]
    L1Check -->|NOT FOUND| L2["<b>🟠 LAYER 2: Courier Manifest CSV</b><br/>READ courier_manifest_jun2026.csv<br/>MATCH order_ref = 'SM-1001'<br/>(June orders only)"]
    
    L2 --> L2Check{Delivery<br/>Status?}
    
    L2Check -->|LOST_CLAIM| L2Lost["🚚 route_to_backend_cs<br/>Answer: 'Covered by guarantee<br/>CS processes immediately'<br/>Handoff: route_to_cs"]
    L2Check -->|RTS| L2RTS["🚚 route_to_backend_cs<br/>Answer: 'Returned to us<br/>CS investigating'<br/>Handoff: route_to_cs"]
    L2Check -->|EXCEPTION| L2Exc["🚚 route_to_backend_cs<br/>Answer: 'Delivery issue<br/>CS will help'<br/>Handoff: route_to_cs"]
    L2Check -->|DELIVERED| L3["<b>🟡 LAYER 3: Policy Rules</b><br/>Apply deterministic rules:<br/>• Time windows (7d, 24h, 14d)<br/>• Complaint classification<br/>• Evidence checks"]
    L2Check -->|NOT FOUND| L3
    
    L3 --> Classify{Complaint<br/>Type?}
    
    Classify -->|wrong_item| P1["✅ ELIGIBLE"]
    Classify -->|allergy| P2["🚨 ESCALATE<br/>always escalate_management<br/>Answer: 'Escalated to team<br/>24h response'"]
    Classify -->|expiry_issue| P3{Check dates<br/>vs policy}
    Classify -->|quality_perishable| P4{Check 24h<br/>+ evidence}
    Classify -->|ambient_return| P5{Check 7-day<br/>unopened}
    
    P1 --> Policy["✅ eligible_check_passed<br/>Answer: 'Eligible<br/>CS will process'<br/>Handoff: route_to_cs"]
    P2 --> Escalate["🚨 escalate_management"]
    
    P3 -->|Within window| Policy
    P3 -->|Outside window| Reject["❌ reject_with_reason<br/>Answer: 'Outside policy<br/>window'"]
    
    P4 -->|<24h + photo| Policy
    P4 -->|Missing data| Manual["❓ manual_review_required<br/>Answer: 'Needs specialist<br/>review'<br/>Handoff: manual_review"]
    P4 -->|>24h| Reject
    
    P5 -->|<7d unopened| Policy
    P5 -->|>7d| Reject
    
    L1Approved --> End["✅ END - Response sent"]
    L1Rejected --> End
    L1Pending --> End
    L2Lost --> End
    L2RTS --> End
    L2Exc --> End
    Policy --> End
    Reject --> End
    Manual --> End
    Escalate --> End
    
    style L1 fill:#ffcccc
    style L2 fill:#ffe6cc
    style L3 fill:#ffffcc
    style Escalate fill:#ff6666
    style Policy fill:#99ff99
    style Manual fill:#ffff99
    style Reject fill:#ff6666
    style L1Approved fill:#ccffcc
    style L1Rejected fill:#ffcccc
    style L1Pending fill:#ffffcc
    style L2Lost fill:#99ff99
    style L2RTS fill:#99ff99
    style L2Exc fill:#99ff99
```

---

## 2. Quick Reference Architecture (QUICK_REFERENCE.mmd)

**Use this when:** You need a bird's-eye view of all components, data sources, outcomes, and guardrails.

**What it shows:**
- Intent.py integration entry point
- Three-layer architecture at high level
- Data sources (4 sources to cite)
- All 9 decision outcomes
- Critical guardrails/safety rules

**Visual highlights:**
- 🔴 Pink = Layer 1 (database)
- 🟠 Orange = Layer 2 (courier)
- 🟡 Yellow = Layer 3 (policy)
- 🔵 Blue = Outcomes summary
- ⚪ Gray = Data sources
- 🔴 Red = Safety guardrails

**Best for:**
- Quick reference during implementation
- Understanding integration points
- Seeing all outcomes at once
- Safety guardrails checklist
- Team onboarding

```mermaid
graph LR
    subgraph Intent["Intent.py Integration"]
        I1["parse_intent() detects<br/>'refund' intent"]
        I2["Extracts order_id<br/>from message"]
        I3["Passes to backend<br/>for routing"]
        I1 --> I2 --> I3
    end
    
    subgraph Layer1["Layer 1: Refunds Table"]
        L1A["Query: SELECT *<br/>FROM refunds<br/>WHERE order_id = ?"]
        L1B{Status?}
        L1B -->|APPROVED| L1O1["✅ already_approved<br/>Refund $X, 5-7 days"]
        L1B -->|REJECTED| L1O2["❌ already_rejected<br/>Declined - {reason}"]
        L1B -->|PENDING| L1O3["⏳ pending_review<br/>Under review - 48h"]
        L1B -->|NOT FOUND| L1O4["➡️ Continue to Layer 2"]
        L1A --> L1B
    end
    
    subgraph Layer2["Layer 2: Courier CSV"]
        L2A["READ<br/>courier_manifest_jun2026.csv<br/>June orders only"]
        L2B{Delivery<br/>Status?}
        L2B -->|LOST_CLAIM| L2O1["🚚 route_to_backend_cs<br/>Covered by guarantee"]
        L2B -->|RTS| L2O2["🚚 route_to_backend_cs<br/>Returned to sender"]
        L2B -->|EXCEPTION| L2O3["🚚 route_to_backend_cs<br/>Delivery issue"]
        L2B -->|DELIVERED| L2O4["➡️ Continue to Layer 3"]
        L2B -->|NOT FOUND| L2O5["➡️ Continue to Layer 3"]
        L2A --> L2B
    end
    
    subgraph Layer3["Layer 3: Policy Rules"]
        L3A["Classify complaint type"]
        L3A -->|wrong_item| L3B["✅ ELIGIBLE<br/>Full refund + redelivery"]
        L3A -->|allergy| L3C["🚨 ESCALATE<br/>Management team"]
        L3A -->|expiry_issue| L3D["⏱️ Check date windows<br/>ambient >30d / chilled >14d"]
        L3A -->|quality_perishable| L3E["🕐 Check 24h window<br/>+ photo evidence"]
        L3A -->|ambient_return| L3F["📅 Check 7-day<br/>unopened window"]
        
        L3B --> L3O1["✅ eligible_check_passed<br/>CS will process"]
        L3C --> L3O2["🚨 escalate_management<br/>24h response"]
        L3D -->|Pass| L3O1
        L3D -->|Fail| L3O3["❌ reject_with_reason<br/>Outside window"]
        L3E -->|Pass| L3O1
        L3E -->|Fail check| L3O4["❓ manual_review_required<br/>Needs specialist"]
        L3F -->|Pass| L3O1
        L3F -->|Fail| L3O3
    end
    
    subgraph Outcomes["9 Decision Outcomes"]
        O1["1️⃣ already_approved"]
        O2["2️⃣ already_rejected"]
        O3["3️⃣ pending_review"]
        O4["4️⃣ eligible_check_passed"]
        O5["5️⃣ route_to_backend_cs"]
        O6["6️⃣ manual_review_required"]
        O7["7️⃣ escalate_management"]
        O8["8️⃣ reject_with_reason"]
        O9["9️⃣ error"]
    end
    
    subgraph Sources["Data Sources to Cite"]
        S1["📊 order:database<br/>orders table"]
        S2["📊 refunds:database<br/>refunds table"]
        S3["📁 courier:data/tabular/<br/>courier_manifest_jun2026.csv"]
        S4["📄 policy:data/docs/policies/<br/>returns_policy_v3_draft.txt"]
    end
    
    subgraph Guardrails["Critical Guardrails"]
        G1["🛡️ NO AUTO-APPROVAL<br/>All eligible → route to CS"]
        G2["🛡️ ALLERGY ESCALATES<br/>Never standard flow"]
        G3["🛡️ NO GUESSING<br/>Missing data → manual review"]
        G4["🛡️ FULL CITATIONS<br/>Name sources in answer"]
        G5["🛡️ HONEST DEGRADATION<br/>Errors never silent"]
    end
    
    I3 --> L1A
    L1O4 --> L2A
    L2O4 --> L3A
    L2O5 --> L3A
    
    L1O1 -.-> O1
    L1O2 -.-> O2
    L1O3 -.-> O3
    L3O1 -.-> O4
    L2O1 -.-> O5
    L2O2 -.-> O5
    L2O3 -.-> O5
    L3O4 -.-> O6
    L3O2 -.-> O7
    L3O3 -.-> O8
    
    L1A -.-> S1
    L1A -.-> S2
    L2A -.-> S3
    L3A -.-> S4
    
    Intent -.-> G1
    Intent -.-> G2
    Intent -.-> G3
    Intent -.-> G4
    Intent -.-> G5
    
    style Layer1 fill:#ffcccc
    style Layer2 fill:#ffe6cc
    style Layer3 fill:#ffffcc
    style Outcomes fill:#e6f3ff
    style Sources fill:#f0f0f0
    style Guardrails fill:#ffe6e6
```

---

## 📊 How to View These Diagrams

### Option 1: GitHub (Recommended)
1. Open the `.mmd` files directly in GitHub
2. GitHub renders Mermaid diagrams automatically
3. Click "Open in mermaid.live" for full-screen view

**Files:**
- [`FLOWCHART.mmd`](./FLOWCHART.mmd) — 3-layer decision flow
- [`QUICK_REFERENCE.mmd`](./QUICK_REFERENCE.mmd) — Architecture overview

### Option 2: Mermaid.live
1. Visit https://mermaid.live
2. Copy the diagram content (everything under ` ```mermaid `)
3. Paste into the editor
4. Zoom, pan, export to PNG/SVG

### Option 3: VS Code
1. Install Mermaid extension: "Markdown Preview Mermaid Support"
2. Open `.mmd` files in VS Code
3. Preview with Ctrl+K, V (macOS: Cmd+K, V)

### Option 4: Git Client (GitLens, GitHub Desktop)
1. Open `.mmd` files in your Git GUI
2. Many Git clients render Mermaid diagrams

---

## 📚 Diagram Cross-References

### FLOWCHART.mmd (Complete Decision Flow)

| Layer | Focus | Key Elements |
|-------|-------|--------------|
| **Layer 1** | Existing refunds | 3 early exits (APPROVED/REJECTED/PENDING) |
| **Layer 2** | Courier status | 4 outcomes (LOST/RTS/EXCEPTION/route to CS) |
| **Layer 3** | Policy rules | 5 complaint types + deterministic checks |
| **Outcomes** | All 9 endpoints | Customer answers + handoff directions |

### QUICK_REFERENCE.mmd (Architecture Summary)

| Section | Focus | Key Elements |
|---------|-------|--------------|
| **Intent** | Entry point | parse_intent() → order_id extraction |
| **Layers** | Data checks | L1 (table) → L2 (CSV) → L3 (rules) |
| **Outcomes** | Decision mapping | 9 possible results + handoffs |
| **Sources** | Data citation | 4 sources to cite in every answer |
| **Guardrails** | Safety rules | 5 critical constraints |

---

## 🎯 When to Use Each Diagram

### FLOWCHART.mmd
✅ **When:**
- Implementing the decision logic
- Debugging a specific refund case
- Understanding edge cases
- Training team on the flow
- Code review/walkthrough

❌ **Not for:**
- Quick overview (use QUICK_REFERENCE.mmd)
- Presentation (diagram is too detailed)

### QUICK_REFERENCE.mmd
✅ **When:**
- Getting a 10,000-foot view
- Understanding architecture
- Checking integration points
- Reviewing guardrails
- Onboarding new team members

❌ **Not for:**
- Implementation details (use FLOWCHART.mmd)
- Deep dives into Layer 3 rules

---

## 🔗 Related Documents

| Document | Purpose | Link |
|----------|---------|------|
| SKILL.md | Formal specification | [SKILL.md](../SKILL.md) |
| FLOWCHART.txt | ASCII art version | [FLOWCHART.txt](./REFUND_ELIGIBILITY_FLOWCHART.txt) |
| QUICK_REFERENCE.txt | Text version | [QUICK_REFERENCE.txt](./QUICK_REFERENCE.txt) |
| INTEGRATION.md | Step-by-step code | [INTEGRATION.md](./REFUND_ELIGIBILITY_INTEGRATION.md) |
| DATA_SOURCES.md | Data schemas | [DATA_SOURCES.md](./REFUND_ELIGIBILITY_DATA_SOURCES.md) |
| README.md | Navigation guide | [README.md](./README.md) |

---

## 💾 File Formats

```
reference/
├─ FLOWCHART.mmd ................. Mermaid (decision flow)
├─ QUICK_REFERENCE.mmd .......... Mermaid (architecture)
├─ REFUND_ELIGIBILITY_FLOWCHART.txt .... ASCII art (original)
└─ QUICK_REFERENCE.txt ........... Text format (original)
```

**Note:** Both Mermaid (`.mmd`) and original text (`.txt`) versions exist. Use whichever format is most useful:
- **Mermaid (.mmd):** Interactive, can be rendered in GitHub/VS Code
- **Text (.txt):** Original ASCII art, useful for offline/printing

---

## 🚀 Implementation Workflow

```
1. Read FLOWCHART.mmd (understand the flow)
     ↓
2. Read QUICK_REFERENCE.mmd (understand architecture)
     ↓
3. Read REFUND_ELIGIBILITY_INTEGRATION.md (code examples)
     ↓
4. Implement refund_eligibility_check() in tools.py
     ↓
5. Reference FLOWCHART.mmd while coding (Layer 1, 2, 3)
     ↓
6. Use QUICK_REFERENCE.txt testing checklist
     ↓
7. Validate against SKILL.md requirements
```

---

## 📝 Notes

- Both diagrams are **read-only** (no editing needed in `.mmd` files)
- Original `.txt` versions remain for reference/comparison
- Mermaid diagrams render automatically in GitHub
- Can export to PNG/SVG from mermaid.live or VS Code extensions
- All colors and symbols are intentional (color-code layers)

---

**Last Updated:** 2026-11-15  
**Format:** Mermaid diagram language  
**Status:** Ready for team use
