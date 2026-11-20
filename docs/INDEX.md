# Documentation index

Where things are. Each folder has a README with more detail. Archived material is in `archive/` and is not maintained.

## Start here

If you read only three things:

- [data/client_rulings_17nov.md](data/client_rulings_17nov.md): the client's nine rulings, what the app does now, and where each is built. This wins where an older doc disagrees.
- [data/source-rules.md](data/source-rules.md): what each data source means and how the app treats it.
- [data/pdpa_note.md](data/pdpa_note.md): what personal data exists and how the app handles it.

Then:

- [process/SETUP.md](process/SETUP.md): one-time machine setup, then starting the app and the setup checklist.
- [process/LABEL_RUNBOOK.md](process/LABEL_RUNBOOK.md): running the product label pipeline (first build, stages 1 to 4, review page, checks).
- [process/LOAD_STORE.md](process/LOAD_STORE.md): loading the team's reviewed label store instead of building it.
- [project-brief/CLIENT_BRIEF.md](project-brief/CLIENT_BRIEF.md): the client's problem and requirements. Read first.
- [project-brief/HARNESS_CHECKLIST.md](project-brief/HARNESS_CHECKLIST.md): the eight grading criteria.
- [project-brief/CHECKPOINTS.md](project-brief/CHECKPOINTS.md): weekly milestones.

## Architecture (`architecture/`)

- [ARCHITECTURE.md](architecture/ARCHITECTURE.md): layers and components.
- [solution_architecture_design.md](architecture/solution_architecture_design.md): solution design and diagrams.
- [data_stores.md](architecture/data_stores.md): which store holds what, one database per stage.
- [domain_model.md](architecture/domain_model.md): entities and relationships.
- [customer_path.mmd](architecture/customer_path.mmd): the customer journey, as a Mermaid diagram.
- [track_b_agent_loop_design.md](architecture/track_b_agent_loop_design.md): post-demo LangGraph agent loop, typed tools, fact checker, and evaluation gate.

## Data (`data/`)

- [etl/README.md](data/etl/README.md): stage specs for the label pipeline.
  - [label-to-chatbot-spec.md](data/etl/label-to-chatbot-spec.md): end to end, label photos to a cited chatbot answer.
  - [stage1-spec.md](data/etl/stage1-spec.md), [stage2-spec.md](data/etl/stage2-spec.md), [stage3-spec.md](data/etl/stage3-spec.md), [stage4-spec.md](data/etl/stage4-spec.md): one spec per stage.
  - [ETL-principles.md](data/etl/ETL-principles.md): rules every stage follows.
  - [pipeline-spec.md](data/etl/pipeline-spec.md): per-source checks for all sources (draft).
- [data_audit.md](data/data_audit.md), [review_data_audit.md](data/review_data_audit.md): what was found in the client data.
- [data_quality_report.md](data/data_quality_report.md): what was wrong and what was done about it.
- [er_diagram.md](data/er_diagram.md): entity-relationship diagram of the cleaned schema.
- [pdpa_note.md](data/pdpa_note.md): what personal data exists, what the app does with it, and its limits.
- [source-rules.md](data/source-rules.md): rules for each data source.
- [refund_exceeds_order_report.md](data/refund_exceeds_order_report.md): refunds larger than the order total.
- [POST_MORTEM.md](data/POST_MORTEM.md): what worked, what went wrong, and what we would do differently.

## Decisions (`decisions/`)

- [DECISIONS.md](decisions/DECISIONS.md): architecture decision records.

## Process (`process/`)

- [SETUP.md](process/SETUP.md), [LABEL_RUNBOOK.md](process/LABEL_RUNBOOK.md), [LOAD_STORE.md](process/LOAD_STORE.md): see Start here.
- [TEAM_CHARTER.md](process/TEAM_CHARTER.md): roles and responsibilities.
- [ISSUE_LOG.md](process/ISSUE_LOG.md): open operational issues.
- [RISK_LOG.md](process/RISK_LOG.md): risks and mitigations.
- [TIMELINE.md](process/TIMELINE.md): milestones through demo day.

## Monitoring and spend (`monitoring/`, `spend/`)

### 🛠️ For Feature & Enhancement Reviews
- [review/refund_eligibility/](review/refund_eligibility/README.md) — Refund eligibility feature enhancement documentation
  - [REFUND_ENHANCEMENT_INDEX.md](review/refund_eligibility/REFUND_ENHANCEMENT_INDEX.md) — Master navigation for refund enhancements
  - [REFUND_ELIGIBILITY_ENHANCEMENT_SUMMARY.md](review/refund_eligibility/REFUND_ELIGIBILITY_ENHANCEMENT_SUMMARY.md) — High-level enhancement summary
  - [REFUND_ELIGIBILITY_ENHANCEMENT_REPORT.md](review/refund_eligibility/REFUND_ELIGIBILITY_ENHANCEMENT_REPORT.md) — Detailed technical report
  - [REFUND_ELIGIBILITY_TEST_REPORT.md](review/refund_eligibility/REFUND_ELIGIBILITY_TEST_REPORT.md) — Comprehensive test results

---
- [TOKEN_TRACKING.md](monitoring/TOKEN_TRACKING.md): how API calls are tracked.
- [spend_log.md](monitoring/spend_log.md): spend summary.
- `spend/`: one file per team member, one line per paid run.

## Project brief (`project-brief/`)

- [README.md](project-brief/README.md): what the folder holds and which file wins if they disagree.
- [CLIENT_BRIEF.md](project-brief/CLIENT_BRIEF.md), [HARNESS_CHECKLIST.md](project-brief/HARNESS_CHECKLIST.md), [CHECKPOINTS.md](project-brief/CHECKPOINTS.md): see Start here.
- [Evaluation_Matrix.md](project-brief/Evaluation_Matrix.md): ship-readiness evaluation matrix.
- [presentation_deck.md](project-brief/presentation_deck.md): demo day pitch.
- [source/](project-brief/source/README.md): the two course PDFs, unchanged.

## Reviews (`review/`)

- [DATA_ENGINEERING_REVIEW.md](review/DATA_ENGINEERING_REVIEW.md), [FOLDER_STRUCTURE_REVIEW.md](review/FOLDER_STRUCTURE_REVIEW.md), [PDR_DELIVERY_REVIEW.md](review/PDR_DELIVERY_REVIEW.md): audit and review reports.
- [checkpoint2/](review/checkpoint2/README.md): Checkpoint 2 evidence.
- [harness-evidence/eval-2026-11-20.md](review/harness-evidence/eval-2026-11-20.md): the eval run on final main (116 of 116 golden cases, 555 tests), with a per-case CSV.

## Specs (`specs/`)

- Feature specifications for code changes: [specs/README.md](specs/README.md).

## Archive (`archive/`)

- `chats/`: exported chat transcripts.
- `superseded/`: reports about an earlier docs layout.
