# API spend log

Team key: course endpoint, gpt-4o-mini and embeddings only. Hard cap **US$50** for the project (README, rule 3).

Record every call that uses the team key. Local tools (Tesseract, the verification scripts) cost nothing and are not logged.

| Date | Script or purpose | Labels | Input tokens | Output tokens | Est. cost (US$) | Running total (US$) | Run by |
|---|---|---|---|---|---|---|---|
| dd MMM yyyy | `scripts/extract_labels.py --limit 3` (test) | 3 | _fill from terminal_ | _fill_ | _fill_ | _fill_ | |

## How to add a row

1. Run the script and copy the `tokens: ... in, ... out, about US$...` line it prints.
2. Add a row with the date, the exact command, and the labels count.
3. Update the running total: previous total plus this run's cost.
4. Stop and check with the team before a run that would take the total past US$25 (half the cap).

## Estimates

- A label costs about US$0.001 per run at list price (about 1,000–2,000 input tokens and about 400 output tokens).
- A full run of 64 labels (`--limit 0`) should cost about US$0.05. If the real cost is far higher, stop and check the script.
