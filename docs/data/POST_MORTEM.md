# What Worked Well

1. **Harness-First Engineering:** Putting guardrails.py, SqliteSaver crash recovery, traces.sqlite cost metering, and golden_cases.json in place early meant every new feature was immediately testable offline at US$0 cost.

2. **4-Stage Label ETL + Human Review:** Separating VLM/OCR extraction from human sign-off (verified_facts MySQL store) eliminated the risk of unverified AI transcriptions reaching customers.

3. **Customer Mode vs. Staff Mode:** Separating customer-facing clarity from internal CFO/CS audit flags (hide_staff_notes) solved the tension between transparency and customer confusion.

# What Went Wrong / Key Surprises

1. **Unbacked verified:** true Flags (ISS-002): Early label_checked.json marked all 64 rows verified: true before human spot-checks, even though 36 rows were flagged in review_queue.json (28 on halal). Fix: Retired label_checked.json in PR #37 in favour of Stage 4 MySQL verified_facts.

2. **Hidden Data Landmines:** PARTIAL_REFUND orders with REJECTED refund rows (39.4% non-approved), 57.7% orders vs courier mismatches, SMX- stale-promo twins, and BND-* legacy bundles required client rulings (17 Nov) rather than technical guesswork.

3. **Routing & Guardrail Edge Cases (PR #78):**

- Conversational filler in allergy questions triggered false manual-review handoffs (TC-SM-P-002).

- Pre-purchase phrasing like "thinking to order SM-1001, when does it expire?" was hijacked by the word "order" into order-ID clarification (TC-SM-P-003).

- Fix: Refactored route() in backend.py, expanded guardrails.py, and updated intent.py prompt (127/127 non-DB tests passing).

4. **Documentation & Config Drift:** Early docs drifted from code (e.g., ARCHITECTURE.md policy rule, .env.example paths, Evaluation_Matrix.md referencing unmerged FAISS flags).

# What We Would Do Differently Next Time

1. **Lock Client Rulings in Week 1:** Formalize a 1-page data ambiguity questionnaire on Day 2 so SMX-, BND-*, and PARTIAL_REFUND rules don't wait until Week 3.

2. **Single Source of Truth for Docs:** Generate or validate doc status against code flags in CI so retired files (label_checked.json) and unimplemented flags (ENABLE_SEMANTIC_SEARCH) don't linger in active specs.

3. **Gate verified_facts Seeding in Test Setup:** Ensure local MySQL verified_facts seeding is part of the one-command dev/test bootstrap so test_conversation.py never fails on an unseeded local DB.
