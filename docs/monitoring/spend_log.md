# API spend log

Team key: course endpoint, gpt-4o-mini and embeddings only. Hard cap **US$50** for the project (README, rule 3).

Record every call that uses the team key. Local tools (Tesseract, the verification scripts) cost nothing and are not logged.

| Date | Script or purpose | Labels | Input tokens | Output tokens | Est. cost (US$) | Running total (US$) | Run by |
|---|---|---|---|---|---|---|---|
| 1 Nov 2026 | `scripts/extract_labels.py`, full run of all labels plus a few test runs (estimate) | 64+ | not saved | not saved | ~0.30 (est.) | ~0.30 | Wee Kar |
| 8-9 Nov 2026 | Chatbot model routing (`ENABLE_LLM_ROUTING=true`), manual and local tests, 34 calls from `llm_calls` in `outputs/traces.sqlite` | n/a | 5,403 | 738 | 0.0013 | ~0.30 | Wee Kar |
| 12 Nov 2026 | Vector index test on PR #28 (2 builds of 2,269 documents, `text-embedding-3-small`), estimated from the build script's token count | n/a | 290,208 | 0 | 0.0058 | ~0.31 | Wee Kar |
| 13 Nov 2026 | E1 routing check: golden run and hand tests with `ENABLE_LLM_ROUTING=true`, 8 completed calls from `llm_calls` (2 reserved calls from a wrong-key test are not counted: no call was billed) | n/a | 1,577 | 178 | 0.0003 | ~0.31 | Wee Kar |

## How to add a row

1. Run the script and copy the `tokens: ... in, ... out, about US$...` line it prints.
2. Add a row with the date, the exact command, and the labels count.
3. Update the running total: previous total plus this run's cost.
4. Stop and check with the team before a run that would take the total past US$25 (half the cap).

## Estimates

- Costs in this table come from the script's list-price formula, not from the provider's bill. Rows marked "est." were not saved from the terminal.
- A label costs about US$0.004 per run. Images count as many input tokens: a 5-label run used 127,815 input and 670 output tokens (about US$0.0196), so about 25,000 input and about 130 output tokens per label.
- A full run of 64 labels (`--limit 0`) should cost about US$0.25. If the real cost is far higher, stop and check the script.
