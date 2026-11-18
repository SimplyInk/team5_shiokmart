# PDPA note: personal data in the ShiokMart assistant

Short answer to "what do you do with customer data?". Brief: *"Handle the data-protection issues you find. You may be asked about PDPA on demo day."* Everything below is what the code does today; where it falls short, the last section says so.

## What personal data exists

| Where | Personal data |
|---|---|
| Client database (`orders`) | `customer_name`, `customer_phone` |
| Client database (`refunds`) | `reason`, free text that can hold anything the customer wrote |
| Reviews (2,200 rows) | Free text; a review can carry a name or contact detail |
| What a customer types in the chat | Anything: a phone number, an email, "my name is …" |

## What the app does

| Principle | What we built | Where |
|---|---|---|
| **Never read it** | The app's MySQL account has column-level `SELECT` only. It cannot read `customer_name`, `customer_phone` or `refunds.reason`, so no tool can return them. | `scripts/setup/mysql_schema.sql` |
| **Refuse it** | Requests for customer names, phones, details, all customers or orders, SQL or a database dump are refused by code, before any tool runs. | `guardrails.py`, `input_guard()` |
| **Mask what is typed** | Every message is redacted before it enters the graph, the saved conversation or the LLM: Singapore phone numbers become `****1234`, NRIC and FIN numbers become `*****567A` (last three digits and the check letter, the partial form the PDPC guidance describes), emails become `[email redacted]` (our own support address is kept), "my name is X" becomes `[name redacted]`. | `guardrails.py`, `redact()`; `backend.py`, `safe_message()` |
| **Mask what is shown** | Answers are redacted again on the way out, and review text is redacted before it is shown. | `output_guard()`; `data.py`, `all_reviews()` |
| **Keep little** | The saved conversation holds the redacted text only. The request log holds the tool, outcome, latency, tokens, order ID and sources, with name, phone and email fields masked. | `backend.py`, `record_trace()` |
| **Keep it local** | Client data (`data/`) and our stores (`outputs/`, `db/`, `*.sqlite`) are git-ignored and never committed. | `.gitignore`, `AGENTS.md` |
| **Limit what leaves** | In Rules Mode nothing is sent to an LLM. In LLM Mode only the redacted customer message goes to the course OpenAI endpoint (`gpt-4o-mini`); facts come from our own tools afterwards. In the agent loop (off by default) tool results also go to the model; they hold no names or phones because of the column grants, and review text is redacted first. | `intent.py`, `agent_loop.py` |

## Known limits (be honest if asked)

- **Card numbers are not detected.** A card number typed into the chat is not recognised (the phone rule may mask part of one by accident). Phones, NRIC and FIN numbers, emails and self-introduced names are masked. The client's data holds no NRIC, FIN or card numbers (we scanned every file), so the exposure is only what a customer types.
- **Names are masked only when introduced as "my name is …".** A name typed another way is not detected.
- **No customer verification.** Anyone who has an order ID can see that order's status. The app says so: "Private, single-operator demo only." A production version needs sign-in.
- **No retention schedule.** The local conversation and request stores have no deletion rule. A production version would need one, and a consent notice.
- **Third-party processing.** LLM Mode sends the redacted message to an external model provider, which a production version would have to cover in its data-protection terms.
