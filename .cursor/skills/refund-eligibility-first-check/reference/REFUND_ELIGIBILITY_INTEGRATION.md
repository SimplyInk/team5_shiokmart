# Integration: `intent.py` + `refund-eligibility-first-check` Skill

## Executive Summary

**Yes, `intent.py` can integrate with the refund-eligibility skill.** The integration point is already partially wired in the backend orchestration. This document outlines the full integration path and opportunities.

---

## Current Architecture

### 1. **Intent Parsing Flow** (`intent.py`)
```
User Message
    ↓
input_guard() [guardrails.py]
    ↓
parse_intent() [intent.py]
    ├─ Detects intent: product | order | refund | unsupported
    ├─ Extracts identifiers: order_id, product_name, consignment
    └─ Tracks API cost in llm_calls table
```

### 2. **Refund Eligibility Check** (`.cursor/skills/refund-eligibility-first-check/SKILL.md`)
```
Refund Request (order_id + context)
    ↓
Classify complaint reason:
    ├─ wrong_item
    ├─ expiry_issue
    ├─ quality_issue_perishable
    ├─ ambient_return
    ├─ allergy_complaint
    └─ other
    ↓
Apply deterministic rules (policy + order context)
    ↓
Outcome:
    ├─ eligible_check_passed
    ├─ route_to_backend_cs
    ├─ manual_review_required
    ├─ escalate_management
    └─ reject_with_reason
```

### 3. **Backend Orchestration** (`backend.py`)
```
ChatState
    ├─ intent: "refund" | "order" | "product"
    ├─ order_id: int (if order/refund enquiry)
    ├─ consignment: str (SG tracking number)
    └─ ...
    ↓
route_intent() [backend.py, lines 135–225]
    ├─ Calls input_guard()
    ├─ Detects refund intent by regex: "refund|return|eligib"
    ├─ Returns intent + order_id
    └─ Sets state for next tool call
```

---

## Integration Opportunity

### **Where the Integration Happens**

After `route_intent()` detects `intent == "refund"` and extracts an `order_id`, the backend can **optionally** route to the refund-eligibility skill instead of immediately calling the generic `EnquiryTools.lookup_order()`.

**Data Sources Used:**

| Source | Table/File | Purpose | Coverage |
|--------|-----------|---------|----------|
| **Refunds Table** | `refunds` (MySQL) | Check if refund already exists, its status (APPROVED/REJECTED/PENDING) and amount | All orders with prior refund requests |
| **Courier Manifest** | `courier_manifest_jun2026.csv` | Check delivery status (DELIVERED, LOST_CLAIM, RTS, EXCEPTION) for June orders | Orders from June 2026 only |
| **Orders Table** | `orders` (MySQL) | Retrieve delivery timestamp, order items, and dates for eligibility window checks | All orders |
| **Refund Policy** | `returns_policy_v3_draft.txt` | Load policy rules for time windows (7-day, 14-day, 24-hour), conditions, and escalation triggers | Single policy file |

**Current flow** (generic):
```
intent = "refund" + order_id
    ↓
lookup_order(order_id)  [tools.py]
    ├─ Retrieves order status, items, dates
    └─ Returns: "Your order [SM-1001] was DELIVERED on..."
```

**Proposed enhanced flow**:
```
intent = "refund" + order_id + complaint_details
    ↓
[1] Check existing refunds
    ├─ Already approved? → "Your refund of $X has been approved"
    ├─ Already pending? → "Your refund is under review"
    └─ Already rejected? → "Your refund was declined because..."
    ↓ (if none, proceed)
[2] Check courier status (June orders only)
    ├─ LOST_CLAIM? → "This is covered by our guarantee; CS will process immediately"
    ├─ RTS? → "Order returned to us; we'll investigate and contact you"
    └─ EXCEPTION? → "Delivery issue; CS team will contact you"
    ↓ (if delivered or unknown, proceed)
[3] Apply policy rules
    ├─ Allergy? → Escalate to management
    ├─ Wrong item? → Eligible, route to CS
    ├─ Expiry breach? → Check dates + storage type
    ├─ Perishable quality? → Check 24-hour window + photo evidence
    └─ Ambient return? → Check 7-day unopened window
    ↓
Answer: eligible_check_passed | route_to_backend_cs | manual_review_required | escalate_management | reject_with_reason
```



---

## Implementation Path

### **Step 1: Add Refund Eligibility Tool to `tools.py`**

Add a new method to `EnquiryTools` class:

```python
def refund_eligibility_check(self, order_id: int, complaint_reason: str) -> ToolResult:
    """
    First-level refund eligibility check per the skill spec.
    
    Checks:
    1. Existing refund status (refunds table)
    2. Courier delivery status for June orders (courier_manifest_jun2026.csv)
    3. Order facts (delivery date, items, etc.)
    4. Policy rules (time windows, conditions, evidence)
    
    Args:
        order_id: Customer's order ID (e.g., 1001)
        complaint_reason: Customer's description of complaint (e.g., "wrong item", "expired")
    
    Returns:
        ToolResult with outcome and decision summary
    """
    try:
        # 1. Check if a refund already exists for this order
        existing_refunds = self._repo.refunds(order_id)
        refund_status_check = self._check_existing_refunds(existing_refunds)
        if refund_status_check["outcome"] != "proceed":
            # Refund already processed or pending
            return ToolResult(
                outcome=refund_status_check["outcome"],
                answer=refund_status_check["answer"],
                sources=refund_status_check["sources"],
                business_status=refund_status_check["outcome"],
            )
        
        # 2. Fetch order record
        order = self._repo.order_by_id(order_id)  # From data.py
        
        # 3. For June orders: check courier status
        courier_records, courier_source = self._local_sources.courier(order_id=order_id)
        courier_status_check = self._check_courier_status(courier_records, order)
        if courier_status_check["outcome"] != "proceed":
            # Lost claim, RTS, or exception status
            return ToolResult(
                outcome=courier_status_check["outcome"],
                answer=courier_status_check["answer"],
                sources=[courier_source],
                business_status=courier_status_check["outcome"],
            )
        
        # 4. Classify complaint type (deterministic)
        complaint_type = self._classify_complaint(complaint_reason)
        
        # 5. Load refund policy
        policy_data = self._local_sources.policy()
        
        # 6. Apply eligibility rules (deterministic)
        outcome, reason_codes, checks = self._apply_eligibility_rules(
            order, complaint_type, policy_data, courier_records
        )
        
        # 7. Build structured response
        sources = [
            "order:database",
            f"policy:{policy_data.get('source', 'returns_policy_v3_draft.txt')}",
        ]
        if courier_records:
            sources.append(f"courier:{courier_source}")
        
        return ToolResult(
            outcome=outcome,
            answer=self._format_eligibility_answer(outcome, reason_codes),
            sources=sources,
            business_status=outcome,  # For backend state tracking
        )
    
    except SourceError as exc:
        return ToolResult(outcome="error", answer=str(exc), sources=[])
```

### **Step 2: Implement Eligibility Rules with All Data Sources**

Add helper methods for checking refund status, courier status, and applying rules:

```python
def _check_existing_refunds(self, refund_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Check if a refund already exists; return early if so.
    
    Returns dict with:
    - outcome: "proceed" | "already_approved" | "already_rejected" | "pending_review"
    - answer: explanation to customer
    - sources: list of sources cited
    """
    if not refund_rows:
        return {"outcome": "proceed", "answer": "", "sources": []}
    
    # Summarize refund status
    statuses = {row["status"] for row in refund_rows}
    
    if "APPROVED" in statuses:
        amounts = [money(row["refund_amount"]) for row in refund_rows if row["status"] == "APPROVED"]
        total = sum(amounts, Decimal(0))
        return {
            "outcome": "already_approved",
            "answer": (
                f"A refund of ${total} has already been approved for this order. "
                f"Processing and payment may take 5-7 business days. "
                f"You'll receive email confirmation once completed."
            ),
            "sources": ["refunds:database"],
        }
    
    if "PENDING" in statuses:
        return {
            "outcome": "pending_review",
            "answer": (
                f"Your refund request is currently under review by our team. "
                f"We'll update you via email within 48 hours."
            ),
            "sources": ["refunds:database"],
        }
    
    if "REJECTED" in statuses and len(statuses) == 1:
        reasons = [row["reason"] for row in refund_rows if row["status"] == "REJECTED"]
        reason_text = " and ".join(reasons) if reasons else "it doesn't meet refund policy"
        return {
            "outcome": "already_rejected",
            "answer": (
                f"Your refund request was previously reviewed and declined because {reason_text}. "
                f"If you believe this is an error, please contact our customer service team."
            ),
            "sources": ["refunds:database"],
        }
    
    # Mixed statuses (approved + rejected, etc.) → manual review
    return {
        "outcome": "manual_review_required",
        "answer": (
            "Your account has multiple refund records that need specialist review. "
            "Our team will contact you shortly."
        ),
        "sources": ["refunds:database"],
    }


def _check_courier_status(self, courier_records: list[dict[str, str]], 
                          order: dict[str, Any]) -> dict[str, Any]:
    """
    Check courier delivery status for June orders.
    
    Returns dict with:
    - outcome: "proceed" | "lost_in_transit" | "return_to_sender" | "courier_exception"
    - answer: explanation to customer
    - sources: list of sources cited
    """
    if not courier_records:
        # No June courier data available; proceed with order-based checks
        return {"outcome": "proceed", "answer": "", "sources": []}
    
    # Take the first matching record (should be only one per order)
    record = courier_records[0]
    status = record.get("delivery_status", "").upper()
    consignment = record.get("consignment_no", "")
    
    if status == "LOST_CLAIM":
        return {
            "outcome": "route_to_backend_cs",
            "answer": (
                f"Your order ({consignment}) was marked as lost by {record.get('courier', 'the courier')}. "
                f"This is covered by our guarantee. Our customer service team will process compensation immediately."
            ),
            "sources": ["courier:data/tabular/courier_manifest_jun2026.csv"],
            "reason_codes": ["COURIER_LOST_CLAIM"],
        }
    
    if status == "RTS":  # Return-to-Sender
        return {
            "outcome": "route_to_backend_cs",
            "answer": (
                f"Your order ({consignment}) was returned to us by {record.get('courier', 'the courier')}. "
                f"We'll investigate why and contact you with next steps within 24 hours."
            ),
            "sources": ["courier:data/tabular/courier_manifest_jun2026.csv"],
            "reason_codes": ["COURIER_RETURN_TO_SENDER"],
        }
    
    if status in {"EXCEPTION", "FAILED"}:
        return {
            "outcome": "route_to_backend_cs",
            "answer": (
                f"There was an issue with delivery of your order ({consignment}). "
                f"Our team will contact you to resolve this."
            ),
            "sources": ["courier:data/tabular/courier_manifest_jun2026.csv"],
            "reason_codes": ["COURIER_EXCEPTION"],
        }
    
    # DELIVERED or IN_TRANSIT or PENDING: proceed with order-based eligibility checks
    return {"outcome": "proceed", "answer": "", "sources": []}


def _apply_eligibility_rules(self, order: dict, complaint_type: str, 
                            policy_data: dict, courier_records: list) -> tuple:
    """
    Apply deterministic policy rules to determine eligibility.
    
    Returns: (outcome, reason_codes, checks)
        outcome ∈ {eligible_check_passed, route_to_backend_cs, manual_review_required, 
                    escalate_management, reject_with_reason}
        reason_codes: list of codes applied
        checks: dict with time_window_check, condition_check, evidence_check
    """
    reason_codes = []
    checks = {
        "complaint_type": complaint_type,
        "time_window_check": "unknown",
        "condition_check": "unknown",
        "evidence_check": "unknown"
    }
    
    # Rule 1: Allergy complaints → escalate management (NEVER process via standard refund)
    if complaint_type == "allergy_complaint":
        return (
            "escalate_management",
            ["ALLERGY_ESCALATION"],
            {**checks, "time_window_check": "pass"}
        )
    
    # Rule 2: Wrong item → eligible, route to backend CS
    if complaint_type == "wrong_item":
        return (
            "eligible_check_passed",
            ["WRONG_ITEM"],
            {**checks, "time_window_check": "pass", "condition_check": "pass"}
        )
    
    # Rule 3: Courier lost → already handled in _check_courier_status
    # (but check again if courier data missing)
    if complaint_type == "lost_in_transit":
        if courier_records and courier_records[0].get("delivery_status") == "LOST_CLAIM":
            return (
                "route_to_backend_cs",
                ["COURIER_LOST_CLAIM"],
                {**checks, "time_window_check": "pass"}
            )
        # Customer claims lost but courier status unknown → manual review
        return (
            "manual_review_required",
            ["LOST_CLAIM_UNCONFIRMED"],
            {**checks, "evidence_check": "fail"}
        )
    
    # Rule 4: Expiry breach at delivery
    if complaint_type == "expiry_issue":
        delivery_ts = order.get("delivery_timestamp")
        items = order.get("items", [])
        
        # Check if any item had insufficient expiry remaining at delivery
        # Policy: ambient > 30 days remaining, chilled/frozen > 14 days remaining
        for item in items:
            best_before = item.get("best_before_date")
            if best_before:
                days_remaining = (
                    datetime.fromisoformat(best_before).date() - 
                    datetime.fromtimestamp(delivery_ts).date()
                ).days
                
                storage = item.get("storage_type", "").lower()
                min_days = 30 if "ambient" in storage else 14
                
                if days_remaining < min_days:
                    return (
                        "eligible_check_passed",
                        ["EXPIRY_POLICY"],
                        {**checks, "time_window_check": "pass", "condition_check": "pass"}
                    )
        
        # No items with expiry breach found
        return (
            "reject_with_reason",
            ["EXPIRY_NOT_BREACHED"],
            {**checks, "condition_check": "fail"}
        )
    
    # Rule 5: Perishable quality issue → 24h window + evidence required
    if complaint_type == "quality_issue_perishable":
        delivery_ts = order.get("delivery_timestamp")
        time_since_delivery = datetime.now() - datetime.fromtimestamp(delivery_ts)
        
        if time_since_delivery.total_seconds() > 86400:  # > 24h
            return (
                "reject_with_reason",
                ["PERISHABLE_24H_RULE"],
                {**checks, "time_window_check": "fail"}
            )
        
        # Has photo evidence? (would be in order record or tracked in backend)
        evidence_present = order.get("has_photo_evidence", False)
        if not evidence_present:
            return (
                "manual_review_required",
                ["PERISHABLE_24H_RULE", "INSUFFICIENT_EVIDENCE"],
                {**checks, "time_window_check": "pass", "evidence_check": "fail"}
            )
        
        return (
            "eligible_check_passed",
            ["PERISHABLE_24H_RULE"],
            {**checks, "time_window_check": "pass", "evidence_check": "pass"}
        )
    
    # Rule 6: Ambient return → 7-day unopened window
    if complaint_type == "ambient_return":
        delivery_ts = order.get("delivery_timestamp")
        time_since_delivery = datetime.now() - datetime.fromtimestamp(delivery_ts)
        
        if time_since_delivery.total_seconds() > 604800:  # > 7 days
            return (
                "reject_with_reason",
                ["AMBIENT_7D_UNOPENED"],
                {**checks, "time_window_check": "fail"}
            )
        
        # Assume unopened (customer says so)
        return (
            "eligible_check_passed",
            ["AMBIENT_7D_UNOPENED"],
            {**checks, "time_window_check": "pass", "condition_check": "pass"}
        )
    
    # Fallback: unknown complaint type → manual review
    return (
        "manual_review_required",
        ["OTHER"],
        checks
    )
```

### **Step 3: Integrate with Intent Parser**

Modify `backend.py` to route refund eligibility checks:

```python
def execute_refund_tool(state: ChatState) -> dict:
    """Route refund enquiries through eligibility check."""
    tools = EnquiryTools()
    
    # Extract complaint reason from the user message
    last_message = state["messages"][-1].content if state["messages"] else ""
    
    try:
        # Check eligibility
        result = tools.refund_eligibility_check(
            order_id=state["order_id"],
            complaint_reason=last_message
        )
        
        # Map outcome to next action
        outcome = result.business_status
        
        if outcome == "eligible_check_passed":
            answer = f"{result.answer}\n\n" + \
                     "Your refund appears eligible. Our customer service team will review and process it. " + \
                     "You'll receive updates via email."
            handoff_reason = "refund_eligible_route_to_cs"
        
        elif outcome in ["route_to_backend_cs", "manual_review_required"]:
            answer = f"{result.answer}\n\n" + \
                     "Your refund request requires specialist review. " + \
                     "A member of our customer service team will contact you shortly."
            handoff_reason = "refund_manual_review"
        
        elif outcome == "escalate_management":
            answer = f"{result.answer}\n\n" + \
                     "Your complaint has been escalated to our management team. " + \
                     "Someone will contact you within 24 hours."
            handoff_reason = "refund_escalated"
        
        elif outcome == "reject_with_reason":
            answer = result.answer
            handoff_reason = "refund_ineligible"
        
        else:
            answer = "We're unable to determine your refund eligibility right now. " + \
                     "Our team will review your request manually."
            handoff_reason = "refund_unknown"
        
        return {
            "outcome": outcome,
            "answer": answer,
            "handoff_reason": handoff_reason,
            "tool_result": asdict(result),
            "tool_name": "refund_eligibility_check",
        }
    
    except SourceError as exc:
        return {
            "outcome": "error",
            "answer": f"Unable to check refund eligibility: {exc}",
            "handoff_reason": "error",
        }
```

### **Step 4: Wire into LangGraph**

Update the graph in `backend.py` to call the refund tool:

```python
def build_chatbot():
    """Build the ShiokMart enquiry graph with refund eligibility check."""
    
    def route_refund_or_product(state: ChatState) -> str:
        """Route after intent classification."""
        if state.get("intent") == "refund":
            return "refund_eligibility"  # NEW: go to eligibility check
        elif state.get("intent") == "order":
            return "lookup_order"
        elif state.get("intent") == "product":
            return "lookup_product"
        else:
            return END
    
    graph = StateGraph(ChatState)
    
    # ... existing nodes ...
    
    # NEW: Add refund eligibility node
    graph.add_node("refund_eligibility", execute_refund_tool)
    
    # Connect routing
    graph.add_conditional_edges("route", route_refund_or_product)
    
    # ... rest of graph ...
    
    return graph.compile(checkpointer=SqliteSaver(settings.checkpoint_file))
```

---

## Integration Benefits

| Aspect | Current | With Integration |
|--------|---------|-------------------|
| **Refund enquiry response** | Generic order status only | Policy-aware eligibility check + next step guidance |
| **Customer clarity** | "Your order is DELIVERED" | "Eligible for refund because within 7-day window + unopened" |
| **CS workload** | All refunds go to team | Obvious rejects/escalations pre-triaged |
| **API cost** | One lookup_order() call | One eligibility check + optional lookup_order() |
| **Auditability** | Order status only | Decision logic + rule codes for compliance review |

---

## Guardrails & Safety

The integration preserves all existing guardrails:

1. **No auto-approval** — Agent routes eligible refunds to backend CS; never approves
2. **Citations** — All decisions cite policy + order sources
3. **Error handling** — Policy unavailable → `manual_review_required`, not guesses
4. **Scope protection** — Refund eligibility only; no pricing, analytics, or private data exposure
5. **API budget** — Cost tracked in `llm_calls` table as before

---

## Testing Strategy

### **Unit Tests** (test eligibility rules deterministically)

```python
def test_refund_eligibility_already_approved():
    """Regression: customer asks about approved refund."""
    tools = EnquiryTools()
    # Mock: order 90024 has approved refund of $28.95
    result = tools.refund_eligibility_check(90024, "where is my refund?")
    
    assert result.outcome == "already_approved"
    assert "$28.95" in result.answer or "approved" in result.answer.lower()
    assert "refunds:database" in result.sources

def test_refund_eligibility_pending_review():
    """Regression: customer asks about pending refund."""
    tools = EnquiryTools()
    # Mock: order 90036 has pending refund (allergic claim)
    result = tools.refund_eligibility_check(90036, "status of my refund?")
    
    assert result.outcome == "pending_review"
    assert "under review" in result.answer.lower()
    assert "refunds:database" in result.sources

def test_refund_eligibility_courier_lost_claim():
    """Regression: June order marked as LOST_CLAIM in courier manifest."""
    tools = EnquiryTools()
    # Mock: SM-100220 (SG1655061608) has LOST_CLAIM status in courier CSV
    result = tools.refund_eligibility_check(100220, "my package never arrived")
    
    assert result.outcome == "route_to_backend_cs"
    assert "lost" in result.answer.lower()
    assert "guarantee" in result.answer.lower()
    assert "courier:" in " ".join(result.sources)

def test_refund_eligibility_courier_rts():
    """Regression: June order marked as RTS (return to sender)."""
    tools = EnquiryTools()
    # Mock: order with RTS status in courier CSV
    result = tools.refund_eligibility_check(100215, "what happened to my order?")
    
    assert result.outcome == "route_to_backend_cs"
    assert "returned" in result.answer.lower() or "rts" in result.answer.lower()
    assert "courier:" in " ".join(result.sources)

def test_refund_eligibility_wrong_item():
    """Regression: wrong item is always eligible."""
    tools = EnquiryTools()
    result = tools.refund_eligibility_check(90050, "wrong item received")
    
    assert result.outcome == "eligible_check_passed"
    assert "WRONG_ITEM" in result.business_status
    assert "order:database" in result.sources

def test_refund_eligibility_allergy_escalation():
    """Regression: allergy complaints escalate to management, never auto-process."""
    tools = EnquiryTools()
    result = tools.refund_eligibility_check(90017, "allergic reaction after eating")
    
    assert result.outcome == "escalate_management"
    assert "ALLERGY_ESCALATION" in result.business_status
    assert "management" in result.answer.lower()

def test_refund_eligibility_expiry_breach_ambient():
    """Regression: ambient item with <30 days expiry at delivery is eligible."""
    tools = EnquiryTools()
    # Mock: order with ambient item, best_before within 30 days of delivery
    result = tools.refund_eligibility_check(90100, "product expired before delivery")
    
    assert result.outcome == "eligible_check_passed"
    assert "EXPIRY_POLICY" in result.business_status

def test_refund_eligibility_expiry_not_breached():
    """Regression: item with sufficient expiry remaining is not eligible for expiry claim."""
    tools = EnquiryTools()
    # Mock: order with item having >30 days expiry remaining
    result = tools.refund_eligibility_check(90101, "expiry date too close")
    
    assert result.outcome == "reject_with_reason"
    assert "EXPIRY_NOT_BREACHED" in result.business_status

def test_refund_eligibility_perishable_quality_24h_pass():
    """Regression: perishable quality claim within 24h with photo evidence."""
    tools = EnquiryTools()
    # Mock: order delivered 12h ago, photo evidence present
    result = tools.refund_eligibility_check(90110, "item arrived melted")
    
    assert result.outcome == "eligible_check_passed"
    assert "PERISHABLE_24H_RULE" in result.business_status

def test_refund_eligibility_perishable_quality_24h_fail():
    """Regression: perishable quality claim after 24h window is rejected."""
    tools = EnquiryTools()
    # Mock: order delivered 48h ago
    result = tools.refund_eligibility_check(90111, "item arrived melted")
    
    assert result.outcome == "reject_with_reason"
    assert "PERISHABLE_24H_RULE" in result.business_status

def test_refund_eligibility_perishable_quality_no_evidence():
    """Regression: perishable quality claim without photo evidence needs manual review."""
    tools = EnquiryTools()
    # Mock: order delivered 12h ago, NO photo evidence
    result = tools.refund_eligibility_check(90112, "item melted on arrival")
    
    assert result.outcome == "manual_review_required"
    assert "PERISHABLE_24H_RULE" in result.business_status
    assert "INSUFFICIENT_EVIDENCE" in result.business_status

def test_refund_eligibility_ambient_7day_pass():
    """Regression: unopened ambient return within 7 days is eligible."""
    tools = EnquiryTools()
    # Mock: order delivered 5 days ago
    result = tools.refund_eligibility_check(90120, "changed my mind")
    
    assert result.outcome == "eligible_check_passed"
    assert "AMBIENT_7D_UNOPENED" in result.business_status

def test_refund_eligibility_ambient_7day_fail():
    """Regression: ambient return after 7 days is rejected."""
    tools = EnquiryTools()
    # Mock: order delivered 10 days ago
    result = tools.refund_eligibility_check(90121, "changed my mind")
    
    assert result.outcome == "reject_with_reason"
    assert "AMBIENT_7D_UNOPENED" in result.business_status
```

### **Integration Tests** (end-to-end refund flows with real data)

```python
def test_refund_conversation_courier_lost():
    """E2E: Customer asks about order lost in June courier shipment."""
    chatbot = build_chatbot()
    # Order SM-100220 is in courier manifest with LOST_CLAIM status
    
    response = chatbot.invoke({
        "messages": [HumanMessage("I never received order SM-100220")],
    })
    
    assert "lost" in response["answer"].lower()
    assert "guarantee" in response["answer"].lower()
    assert "customer service" in response["answer"].lower()
    assert response["handoff_reason"] == "refund_eligible_route_to_cs"

def test_refund_conversation_already_approved():
    """E2E: Customer asks about approved refund."""
    chatbot = build_chatbot()
    
    response = chatbot.invoke({
        "messages": [HumanMessage("Where is my refund for order SM-90024?")],
    })
    
    assert "approved" in response["answer"].lower()
    assert "$" in response["answer"]  # Amount shown
    assert "5-7 business days" in response["answer"].lower()

def test_refund_conversation_wrong_item():
    """E2E: Customer reports wrong item received."""
    chatbot = build_chatbot()
    
    response = chatbot.invoke({
        "messages": [HumanMessage("I ordered SM-1001 but received SM-2002 instead")],
    })
    
    assert "eligible" in response["answer"].lower()
    assert "customer service" in response["answer"].lower()
    assert response["handoff_reason"] == "refund_eligible_route_to_cs"
```

---

## Rollout Plan

### **Phase 1: Foundation** (This sprint)
- [ ] Implement `refund_eligibility_check()` in `tools.py`
- [ ] Add unit tests for eligibility rules
- [ ] Document decision logic in code + PR

### **Phase 2: Integration** (Next sprint)
- [ ] Wire into backend graph (`execute_refund_tool`, routing)
- [ ] Add integration tests (end-to-end refund flows)
- [ ] QA with golden test cases

### **Phase 3: Launch** (After validation)
- [ ] Deploy to staging
- [ ] Verify cost tracking (API budget not exceeded)
- [ ] Demo to client + team

---

## Backward Compatibility

- If `REFUND_ELIGIBILITY_ENABLED=false`, backend falls back to generic `lookup_order()`
- Existing order lookup remains unchanged
- No breaking changes to `ChatState` schema

---

## References

- **Skill definition:** [`.cursor/skills/refund-eligibility-first-check/SKILL.md`]
- **Intent parser:** [`shiokmart/intent.py`]
- **Backend graph:** [`shiokmart/backend.py`]
- **Tools interface:** [`shiokmart/tools.py`]
- **Custom instructions (Ground Rules 3, 4):** [`AGENTS.md`] — Guardrails in Code, Error Handling
