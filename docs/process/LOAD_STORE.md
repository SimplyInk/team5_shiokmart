# Load the reviewed label store on your machine

This gives you the reviewed label data (64 photos, the rule analysis and the human decisions) without
repeating the review. Use it for the chatbot and integration work. To check the stages yourself instead,
see "Reproduce the stages" at the end.

Client data is inside this process. Keep the dump and the photos on your machine, out of git, and share
them only through the team's approved channel.

## What you need

1. The repository, on the branch the team agreed (ask before you start, the branch is not yet merged).
2. The label photos, 64 `label_SM-NNNN.jpg` files, copied from the team zip into `data/images/product_labels/`.
   Do not rename them.
3. The store dump file, `product_labels_<date>.sql`, from the team channel, with its SHA-256.
4. The shiokmart conda environment (`conda env create -f conda-env.yml`, see `docs/process/SETUP.md`).
   You don't need an API key for loading or reviewing. You need one only to run the paid VLM step on new photos.

## Steps

Run every command from the repository root, with the environment active or prefixed by `conda run -n shiokmart`.

1. **Check the dump.** Its SHA-256 must match the value sent with it:
   ```
   shasum -a 256 product_labels_<date>.sql        # macOS
   sha256sum product_labels_<date>.sql            # Linux
   ```
   If the value differs, stop and ask for the file again.

2. **Copy the dump** into the repository, e.g. `.ai/` (git-ignored) or any folder outside git.

3. **Check the photos.** Every photo must match the hash the dump holds for its name:
   ```
   python scripts/store_io.py photos --db NEW.db
   ```
   Use the database you will load in step 4, or any database with the same photos. The command must print
   `all photos match`. If it lists missing or differing photos, fix the folder before going on.

4. **Load the dump into a new store.** The command refuses to overwrite an existing file:
   ```
   python scripts/store_io.py load product_labels_<date>.sql --db db/product_labels.db
   ```

5. **Check the counts.** These are the expected values for the team dump:
   ```
   python scripts/store_io.py check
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
   Open `http://127.0.0.1:8501/`. Enter your name before you press Save. Saving adds decisions to your copy only.

## Reproduce the stages (optional)

Use this to check that the code gives the same results as the team's run:

1. Create an empty store with a new file name (`LABEL_DB` in `.env`, or `--db`).
2. Stage 1, OCR (free): `python scripts/stage1/run.py --ocr`.
3. Stage 1, VLM (paid, about US$0.25 for 64 photos): `python scripts/stage1/run.py --vlm --confirm-spend`.
   Use the team key only, and only with the team's agreement.
4. Stage 2: `python scripts/stage2/verify.py --check-date 2026-11-10`. Each run prints `rows written`.
5. Compare the counts with step 5 above. They should match, but the VLM text can differ slightly from run to
   run, so compare the statuses rather than the exact wording.

## Things that will break

- **The page shows no photos:** the store has no rows at the current rule version. Run stage 2 (after a backup),
  then restart the page.
- **The page shows old screens:** the server predates the code. Stop it and start it again.
- **Photos listed as missing:** the photo folder or file names differ from the team zip.
- **Hash differs:** the file was re-saved or edited. Get the original from the zip.
- **`refusing to overwrite`:** the target file already exists. Choose a new name. Never overwrite the store you are
  using.

## Settings you may change

In `.env` (see `.env.example`): `LABEL_DB`, `LABEL_PHOTO_DIRS`, `LABEL_FILE_PATTERN`, `SKU_PREFIXES`, `SKU_DIGITS`.
A change to any of these changes what stage 2 reads. Re-run stage 2 with a new rule version to pick it up, after
a backup.
