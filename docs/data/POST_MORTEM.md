# What Worked Well

1. **Harness-First Engineering:** Putting guardrails.py, SqliteSaver crash recovery, traces.sqlite cost metering, and golden_cases.json in place early meant every new feature was immediately testable offline at US$0 cost.

2. **4-Stage Label ETL + Human Review:** Separating VLM/OCR extraction from human sign-off (verified_facts MySQL store) reduced the risk of unverified AI transcriptions reaching customers. Facts that passed automatic checks without human review are still published, and the chatbot and the pitch need to state that.

3. **Customer Mode vs. Staff Mode:** Separating customer-facing clarity from internal CFO/CS audit flags (hide_staff_notes) solved the tension between transparency and customer confusion.

# What Went Wrong / Key Surprises

1. **Delay of Data Clarification:** PARTIAL_REFUND orders with REJECTED refund rows (39.4% non-approved), 57.7% orders vs courier mismatches, SMX- stale-promo twins, and BND-* legacy bundles required client rulings (17 Nov) rather than technical guesswork. Spotted data issues in week 1 but only done data clarification in week 3. This led to time crunch in the last mile of project delivery.

2. **Intent Routing & Guardrail False Positives (PR #78):**
 
* Over-sensitive allergy handoffs (TC-SM-P-002): Natural conversational filler mistakenly triggered manual-review escalations.

* Keyword hijacking (TC-SM-P-003): Pre-purchase queries containing "order" (e.g., "thinking to order SM-1001, when does it expire?") were misrouted to order-ID clarification instead of product lookup.

* Resolution: Refactored route() in backend.py, expanded guardrails.py, and updated the intent.py prompt. Test count to be confirmed from a dated run before it is quoted.

3. **Documentation & Config Drift:** Early docs drifted from code (e.g., ARCHITECTURE.md policy rule, .env.example paths, Evaluation_Matrix.md referencing unmerged FAISS flags). The docs were written before the design settled and were not updated as it changed. The team worked in an agile way and adjusted the architecture along the way.

4. **Data Pipeline for Human-Verified Facts:** We built a full staged pipeline (readings, rule checks, human review, publish) for the label photos, because label answers are safety-critical. We did not have time to apply the same staging to orders, courier, stock, reviews and policy. Those are read directly and cleaned in code at read time, which handles the known traps but gives less audit trail. Next time we would plan the pipeline per source by risk in week 1, and budget time for each.
    
5. **Limited Technical Roadmap & Scope Breakdown:** The team lacked deep software architecture expertise to define a clear technical roadmap upfront, as well as strong scope-decomposition support to translate requirements into well-defined tasks—leading to shifting roles and rework.


# What We Would Do Differently Next Time

1. **Lock Client Rulings in Week 1:** Formalize a 1-page data ambiguity questionnaire on Day 2 so SMX-, BND-*, and PARTIAL_REFUND rules don't wait until Week 3.

2. **Single Source of Truth for Docs:** Generate or validate doc status against code flags in CI so retired files (label_checked.json) and unimplemented flags (ENABLE_SEMANTIC_SEARCH) don't linger in active specs.

3. **Gate verified_facts Seeding in Test Setup:** Ensure local MySQL verified_facts seeding is part of the one-command dev/test bootstrap so test_conversation.py never fails on an unseeded local DB.

4. **Establish Upfront Architecture & Scope Ownership:** Assign a technical/software architect early to define a clear technical roadmap, and pair them with a delivery lead to break the scope into well-defined workstreams and stable team roles before build starts.