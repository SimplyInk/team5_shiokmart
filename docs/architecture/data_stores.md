# Data stores: one database per stage

Status: DRAFT for team review. Target layout. **As built on `feat/label-facts-chatbot`:** stage 4 writes `db/stage4_build.db`, and `scripts/stage4/publish.py` publishes it to MySQL `verified_facts` (`fact` and `gap`). The chatbot reads only those two tables, through the reader account. The store names below are the target layout. The current code still keeps stages 1 to 3 in one SQLite file (`db/product_labels.db`); moving them apart is part of the pipeline spec (`docs/data/etl/pipeline-spec.md`).

Why separate stores: each stage has one writer, and a later stage can be rebuilt from earlier ones without touching them. A bad rule run in stage 2 cannot overwrite a human decision in stage 3.

## Overview

```mermaid
flowchart LR
    subgraph S0["Source (read only)"]
        MY[(MySQL shiokmart<br/>dump: catalog, orders,<br/>order_items, refunds)]
        FILES[/"data/: 3PL xlsx, courier CSV,<br/>reviews JSONL, policy TXT,<br/>email TXT, label photos/"/]
    end
    subgraph S1["Stage 1: raw extract"]
        R1[(s1_raw.db<br/>OCR, VLM, manifest)]
    end
    subgraph S2["Stage 2: AI analysis"]
        R2[(s2_analysis.db<br/>verification)]
    end
    subgraph S3["Stage 3: human verification"]
        R3[(s3_review.db<br/>manual_checks, append-only)]
    end
    subgraph S4["Stage 4: distil for the chatbot"]
        R4[(s4_chatbot.db<br/>fact, gap, sku_alias,<br/>halal_map, storage_map)]
    end
    subgraph S5["Stage 5: serve"]
        V5[(s5_vectors<br/>free-text index)]
        CB[[RAG chatbot]]
    end
    QA[(q_quality.db<br/>quality_findings)]

    FILES --> R1 --> R2 --> R3 --> R4
    R3 -. decisions only .-> R4
    MY --> R4
    R4 --> CB
    V5 --> CB
    MY --> CB
    FILES -. free text .-> V5
    MY -. checks .-> QA
    FILES -. checks .-> QA
    R1 -. counts .-> QA
    R2 -. counts .-> QA
    R3 -. counts .-> QA
```

Reading the diagram:
- Solid arrows are data flow. Dotted arrows are reads that feed a check or a flag, never a change to the source.
- The chatbot reads three things: facts (stage 4), free-text vectors (stage 5), and orders and refunds straight from the source (the dump's read-only user). Orders and refunds are never copied.
- The quality store (Q) reads every source and every stage. It writes nothing back.

## Stage 1: raw extract (`s1_raw.db`)

One row per photo and content hash. OCR and VLM results are kept exactly as produced. Nothing here is interpreted.

```mermaid
erDiagram
    images ||--o{ ocr_scans : "one photo, many scans (one ok per hash)"
    images ||--o{ vlm_scans : "one photo, many scans (one ok per hash and config)"
    ocr_scans ||--|{ ocr_lines : "lines in photo order"
    vlm_scans ||--o{ vlm_problems : "problems the model reported"
    images ||--|| manifest : "current state of each photo"

    images {
        text filename PK
        text file_hash
        text status "current | missing"
        text relative_path
    }
    manifest {
        text filename PK
        text file_hash
        int present
        text ocr_state "pending | ok | failed"
        text vlm_state "pending | ok | failed"
        text flag
    }
    ocr_scans {
        int id PK
        text filename FK
        text file_hash
        text status "ok | failed | superseded"
        text engine "tesseract 5.5.3, psm 6"
        real mean_conf
        real min_word_conf
        int low_conf_threshold
    }
    ocr_lines {
        int id PK
        int scan_id FK
        int line_no
        text text "client data"
        real min_conf
        text words_json
    }
    vlm_scans {
        int id PK
        text filename FK
        text file_hash
        text model "gpt-4o-mini"
        text config_hash
        real temperature
        text status
        text halal_status
        text allergens_contains
        text allergens_may_contain
        text best_before
        text storage
        text product_name
        text net_weight
        text batch
        text sku_vision
        text sku_check
        int verified "as received from the team file; not a human check"
    }
    vlm_problems {
        int scan_id FK
        text problem
    }
```

## Stage 2: AI analysis (`s2_analysis.db`)

Rules compare the stage 1 readings and write one status per photo and field. Rebuildable: a new rule version adds rows and keeps the old ones. Reads `s1_raw.db` only.

```mermaid
erDiagram
    verification {
        int id PK
        text file_hash "photo content"
        text filename
        text field "halal | allergens_contains | ... | sku"
        text class "safety | standard"
        text status "pass | ai_read | unchecked | conflict | expired | ambiguous | missing | low_conf"
        text reason
        text ocr_value
        text vlm_value
        real lowest_conf
        int evidence_line_id "line in s1_raw.ocr_lines"
        int clean "readings agreed"
        text check_date "reference date for expiry"
        text rule_version
        text checked_at
    }
```

Unique key: photo hash, field, check date and rule version.

## Stage 3: human verification (`s3_review.db`)

Append-only. A decision is never edited or deleted. The latest row for a photo and field is the current decision.

```mermaid
erDiagram
    manual_checks {
        int id PK
        text sku
        text filename
        text file_hash "the photo the reviewer looked at"
        text field "rule field name (legacy: expiry, allergens)"
        text verdict "confirmed | corrected | unclear"
        text corrected_value
        text source "human_typed | ai_accepted | NULL for the 40 legacy checks"
        text ai_status "stage 2 status when decided"
        text reviewer
        text decided_at
        text note
    }
```

Triggers block UPDATE and DELETE on this table.

## Stage 4: distil for the chatbot (`s4_chatbot.db`)

Rebuilt from scratch each run from stage 3 decisions and the source data. The chatbot's fact store. No hand edits.

```mermaid
erDiagram
    fact ||--o| gap_reason : "a category with no fact has a gap instead"
    fact }o--|| sku_alias : "SKU looked up through the alias"
    fact }o--o| halal_map : "coded halal value"
    fact }o--o| storage_map : "coded storage category"

    fact {
        int fact_id PK
        text sku
        text batch "key with sku; NULL only for catalogue and policy facts"
        text category "allergens_contains | allergens_may_contain | halal | storage | best_before | ingredients | net_weight | batch"
        text value_norm "normalised for answers"
        text value_raw "as printed"
        text source_kind "human_typed | ai_accepted | policy | catalogue"
        int decision_id "s3_review.manual_checks.id"
        text photo_file
        text photo_hash
        int line_id "s1 evidence line"
        text rule_version
        text built_at
    }
    gap_reason {
        text sku
        text batch
        text category
        text reason "unclear | missing | unresolved | conflict | no_photo"
    }
    sku_alias {
        text sku_a "SM-"
        text sku_b "SMX-"
        text status "candidate | confirmed | rejected"
        text evidence
        text confirmed_by
    }
    halal_map {
        text raw_status "stage 3 decision wording"
        text coded_value "CERTIFIED | NOT_CERTIFIED | NON_HALAL | NONE"
    }
    storage_map {
        text raw_text "as printed"
        text category "ambient | chilled | frozen"
    }
```

## Stage 5: serve (`s5_vectors`, and the chatbot's reads)

Free text only: reviews, policy clauses and emails. Structured facts are never embedded (ETL principle 5). Each vector set records the model name and version (principle 8).

```mermaid
erDiagram
    vector_chunk {
        int chunk_id PK
        text source "review | policy | email"
        text source_id "review_id, clause_no or email date"
        text text_hash
        text embedding_model
        text embedding_version
        blob vector
        text built_at
    }
```

The chatbot's SQL reads are against `s4_chatbot.db` for label facts and against the source MySQL for catalogue, orders and refunds.

## Q: quality findings (`q_quality.db`)

Read-only with respect to the sources. Every trap in the data quality report comes from here, so the report's numbers can be rerun.

```mermaid
erDiagram
    quality_findings {
        int id PK
        text run_id
        text source "sql | reviews | 3pl | courier | policy | email | labels"
        text rule_id "for example SQL-03"
        text summary
        int count
        text example_ids "non-personal identifiers only"
        text handling "how the pipeline treats it"
        text status "open | handled | client_question"
        text checked_at
    }
    quality_runs {
        text run_id PK
        text source_hash "checksum of each input file"
        text rule_set_version
        text started_at
    }
    quality_runs ||--o{ quality_findings : "one run, many findings"
```

## Rules for the boundaries

1. **One writer per store.** Stage 1 scripts write `s1_raw.db`. Stage 2 writes `s2_analysis.db`. Only the review page writes `s3_review.db`. Only the stage 4 build writes `s4_chatbot.db`. The quality pipelines write `q_quality.db`.
2. **Read down, never up.** A later stage can read an earlier one, and never the reverse.
3. **Nothing under `data/` changes.** Every store is derived or appended, and the sources stay as received.
4. **Personal data stays out of every store except where a source needs it.** Customer names and phone numbers in the orders table are masked or excluded before any copy. The email's addresses are never stored.
5. **Each store records the rule or model version** it was built with.

## Open questions

- Whether `s1_raw.db` and `s2_analysis.db` should be separate files, or one file with separate schemas. Separate files give a clearer single-writer rule and are the default here.
- Whether `s5_vectors` is a file (FAISS) or a table (pgvector). Open, as in the stage 4 draft and ADR-007.
