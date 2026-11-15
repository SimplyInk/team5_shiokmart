# ETL specs

Specs for the label and data pipeline, from raw source to the chatbot's facts. Each stage has its own store (see `docs/architecture/data_stores.md`).

| Doc | Stage | Status |
|---|---|---|
| [ETL-principles.md](ETL-principles.md) | All stages: the rules every stage follows | Agreed |
| [stage1-spec.md](stage1-spec.md) | 1: raw OCR and VLM readings | Mostly built |
| [stage2-spec.md](stage2-spec.md) | 2: AI analysis rules | Built |
| [stage3-spec.md](stage3-spec.md) | 3: human verification | Approved and built |
| [stage4-spec.md](stage4-spec.md) | 4: distil facts for the chatbot | Draft |
| [pipeline-spec.md](pipeline-spec.md) | Per-source checks and the quality findings | Draft |
| [label-to-chatbot-spec.md](label-to-chatbot-spec.md) | End to end: label photos to a cited chatbot answer (stages 1 to 5) | Draft |

Related: [ER diagram](../er_diagram.md), [data stores](../../architecture/data_stores.md), [operations runbook](../../process/LABEL_RUNBOOK.md).
