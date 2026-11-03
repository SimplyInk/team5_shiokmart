# ShiokMart — AI Engineering Capstone (team5_shiokmart)

Your team is the forward-deployed engineering unit for **ShiokMart**. Your job: build the
product Q&A and returns agent described in [CLIENT_BRIEF.md](CLIENT_BRIEF.md) and survive a live demo with the
customer on **Sat 21 Nov 2026**.

## Quick start

```bash
git clone https://github.com/fde-sctp-aieng-PT-Cohort1/team5_shiokmart.git
cd team5_shiokmart
conda env create -f conda-env.yml   # first time only; needs Miniconda or Anaconda
conda activate shiokmart
cp .env.example .env                # paste in your team API key (handed out at the briefing)
# download your team zip from NTULearn and unzip into data/  (see data/README.md)
docker compose up -d                # local MySQL — or use MySQL Workbench directly
docker compose exec -T mysql mysql -uroot -pcapstone < data/sql/shiokmart_commerce.sql
```

### Python environment

All Python dependencies live in [conda-env.yml](conda-env.yml). Do not install packages by hand; add them to the file so everyone gets them.

- **First setup:** `conda env create -f conda-env.yml`
- **After pulling changes to the file:** `conda env update -f conda-env.yml --prune`
- **When you add a new dependency:** add it to `conda-env.yml` in the right section, commit the file, then run `conda env update -f conda-env.yml --prune` locally so your environment matches. Tell the team in the commit message so they run the update too.
- **Activate:** `conda activate shiokmart`

If you set up earlier with `pip install`, a `.venv`, or a `shiokmartenv`, see [setup-dev.md](setup-dev.md) (section 3, "Upgrading from an earlier setup") to move over. The same file has the dependency tests and troubleshooting.

Tesseract (the OCR engine) is installed by conda as part of this env. You don't install it separately on Windows, macOS, or Ubuntu.

To check the install, run this from the repo root:

```bash
python -c "import langgraph, langchain, langchain_openai, openai, dotenv, pandas, openpyxl, pytesseract, PIL, streamlit; print('imports ok')"
tesseract --version
```

The full set of checks (imports, OCR, API key) is in [setup-dev.md](setup-dev.md).

To check OCR on a product label:

```bash
python -c "from PIL import Image; import pytesseract; print(pytesseract.image_to_string(Image.open('data/images/product_labels/label_SM-1001.jpg')))"
```

## Rules of engagement

1. **No client data in git.** `data/` is git-ignored; keep it that way. Same for `.env` and your API key.
2. **Five-way contribution.** Team-process marks are graded from commit history — every member commits real work. Pair-programming is fine; say so in commit messages (`Co-authored-by:`).
3. **Budget.** Your API key has a hard budget. Watch your spend; a burned key is not replaced.
4. **Cite everything.** Answers your app gives must say where the fact came from. See [HARNESS_CHECKLIST.md](HARNESS_CHECKLIST.md) — it is the grading rubric in checklist form.

## Deliverables

- Working application (live demo; a judging panel plays your customer and asks unscripted questions)
- Architecture documentation with **at least two Mermaid diagrams** (in `docs/`)
- Data quality report: every trap you found and how you handled it
- 5-minute pitch
- Honest post-mortem (what you'd do differently)

## Timeline

Briefing Sat 31 Oct · Week-1 checkpoint Thu 5 Nov · Week-2 checkpoint Sat 14 Nov · Final sprint Fri 20 Nov · **Demo Sat 21 Nov** (per-team slots to be scheduled). Details: [CHECKPOINTS.md](CHECKPOINTS.md).
