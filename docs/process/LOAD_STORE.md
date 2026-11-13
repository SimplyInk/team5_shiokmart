# Load the reviewed label store on your machine

This gives you the reviewed label data (64 photos, the rule analysis and the human decisions) without
repeating the review. Use it for the chatbot and integration work. To produce the store yourself instead,
see [LABEL_RUNBOOK.md](LABEL_RUNBOOK.md), section 3.

Setup must be complete first ([SETUP.md](SETUP.md), section 10).

Client data is inside this process. Keep the dump and the photos on your machine, out of git, and share
them only through the team's approved channel.

## What you need

1. The repository, on the branch the team agreed (ask before you start, the branch is not yet merged).
2. The label photos, 64 `label_SM-NNNN.jpg` files, copied from the team zip into `data/images/product_labels/`.
   Do not rename them.
3. The store dump file, `product_labels_<date>.sql`, from the team channel, with its SHA-256.
4. The shiokmart conda environment (`conda env create -f conda-env.yml`, see [SETUP.md](SETUP.md)).
   You don't need an API key for loading or reviewing. You need one only to run the paid VLM step on new photos.

## Steps

Run every command from the repository root, with the environment active or prefixed by `conda run -n shiokmart`.

1. **Check the dump.** Its SHA-256 must match the value sent with it:
   ```
   shasum -a 256 product_labels_<date>.sql        # macOS
   sha256sum product_labels_<date>.sql            # Linux
   ```
   If the value differs, stop and ask for the file again.

2. **Copy the dump** into the repository, e.g. `outputs/` (git-ignored).

3. **Check the photos.** Every photo must match the hash the dump holds for its name:
   ```
   conda run -n shiokmart python scripts/store_io.py photos --db NEW.db
   ```
   Use the database you will load in step 4, or any database with the same photos. The command must print
   `all photos match`. If it lists missing or differing photos, fix the folder before going on.

4. **Load the dump into a new store.** The command refuses to overwrite an existing file:
   ```
   conda run -n shiokmart python scripts/store_io.py load product_labels_<date>.sql --db db/product_labels.db
   ```

5. **Check the counts.** These are the expected values for the team dump:
   ```
   conda run -n shiokmart python scripts/store_io.py check
   ```
   - photos (manifest): 64
   - OCR scans ok: 64
   - VLM scans ok: 64
   - manual checks: the number in the dump's notes (it grows with each save)
   - verification: 640 rows for each rule version listed

6. **Run the tests**, to confirm the code and the store agree:
   ```
   conda run -n shiokmart python -m unittest scripts.test_store_io scripts.test_stage3 scripts.test_stage2
   ```

7. **Open the review page** (optional, read-only unless you press Save):
   ```
   conda run --no-capture-output -n shiokmart streamlit run scripts/stage3/app.py --server.address 127.0.0.1
   ```
   Open `http://127.0.0.1:8502/` (start with `python scripts/run_ui.py review`). Enter your name before you press Save. Saving adds decisions to your copy only.

## Reproducing the store instead

To check that the code gives the same results as the team's run, build a store from the photos as in
[LABEL_RUNBOOK.md](LABEL_RUNBOOK.md), section 3, using a new `LABEL_DB` name so the team store is not touched.
Then compare the counts with step 5. The VLM text can differ slightly from run to run, so compare the statuses
rather than the exact wording.

## Settings and problems

The settings you may change, and the troubleshooting for the review page and the photos, are in
[LABEL_RUNBOOK.md](LABEL_RUNBOOK.md), section 9. Changing a setting changes what stage 2 reads, so re-run stage 2 after a
backup, as described there.
