Good RAG and ETL data prep follows a few well-established practices. Most of them apply directly to ShiokMart.

1. Keep the raw data untouched, and derive everything from it. Source files stay as received. Each later stage is a new layer that can be rebuilt. For us, data/ is the raw layer, outputs/ holds the flat files, and the SQLite store is the curated layer.

2. Put provenance on every record. Each row should say where it came from: source file, content hash, extraction method, model, and timestamp. Without this, citations can't be checked. This is the reason for the hash-plus-name keying we just discussed.

3. Make loads idempotent and incremental. Running a job twice should give the same result as running it once. Key work by content, and skip what's already done. This is the rerun rule.

4. Validate, and quarantine rather than drop. Check schema, counts, and references. Bad rows go to a quarantine table with the reason, so nothing disappears silently. The problems list in extract_labels.py is the start of this.

5. Keep structured facts out of the vector index. Prices, stock, orders and refunds are answered with SQL tools, with exact citations. Retrieval is for free text: reviews, policies, emails. Chunking a price list and asking an embedding model for it is a common mistake.

6. Chunk text by meaning, and keep metadata on every chunk. Split by unit: one policy clause, one review, one label field. Each chunk carries its source, section, SKU and date, so an answer can cite it. Overlap should be small.

7. Deduplicate in two steps. First exact matches, by normalised text. Then near-duplicates, by similarity. Keep the group ID, so you can count the copies and still cite one representative. The 87 repeated review texts are an example.

8. Keep the embedding model's name and version with its vectors. If the model changes, re-embed everything. Mixing vectors from two models gives wrong results without any error.

9. Remove PII at ingest, not at answer time. Customer names, phones and emails should be dropped or masked when data enters the index. Redacting at prompt time is too late, since the data is already stored.

10. Mark which values are trusted. Keep extraction output, such as VLM values, as drafts with confidence, and keep the human verdict separate. The answer layer should only quote values that have a current check, as the gate does now.

11. Build an evaluation set before tuning. Write 20–30 questions with the expected source for each, before changing chunking or retrieval. Measure whether the right source is in the top results, and whether the answer cites it. Re-run the set after each data change. This is what the 10 TF-IDF questions in the team handoff log are for.

12. Log what was retrieved. For each answer, record the chunks and rows used, so a wrong answer can be traced to its source.

For ShiokMart, the most important points are 1, 2, 5 and 10: keep the raw files intact, tie every fact to its source and hash, answer prices and orders with SQL, and treat extracted label values as unverified until a person checks them.