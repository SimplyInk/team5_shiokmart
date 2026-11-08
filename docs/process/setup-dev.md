# setup-dev

This project uses `conda-env.yml` as the single definition of the development environment. Everyone who builds the environment from that file gets the same Python version, packages and tesseract, so code that works for one teammate works for everyone else. Setting up by hand with `pip` or `conda install` breaks that consistency, so use the file for every install and update.

Your code, `data/` and `.env` are never changed by the steps in this file.

Command blocks show each command with a `$` prompt. Type the command without the `$`.

### 1. Install on a new machine

1. Clone the repository:

   ```bash
   $ git clone https://github.com/fde-sctp-aieng-PT-Cohort1/team5_shiokmart.git team5_shiokmart
   $ cd team5_shiokmart
   ```

2. Install Miniconda or Anaconda, once per machine. On Windows, use Anaconda Prompt or a conda-initialised PowerShell for the commands below.

3. Create the environment from `conda-env.yml`, once per machine. This takes several minutes:

   ```bash
   $ conda env create -f conda-env.yml
   $ conda activate shiokmart
   ```

4. Add your API key. Copy the template and fill it in with the team key handed out at the briefing:

   ```bash
   $ cp .env.example .env
   ```

   Set `OPENAI_API_KEY=` inside `.env`. Type or paste the key as plain text (see Troubleshooting). Never commit `.env`.

5. Confirm the environment is active. The path should end in `envs/shiokmart` (Windows: `envs\shiokmart`):

   ```bash
   $ python -c "import sys; print(sys.executable)"
   /home/<you>/miniconda3/envs/shiokmart/bin/python
   ```

Then run the checks in section 2.

#### Windows notes

- Use **Anaconda Prompt** for the conda commands above. PowerShell works too once `conda init powershell` has been run.
- Copy the template with `copy .env.example .env` instead of `cp`.
- Confirm the Python path with `where.exe python`. The first result should be inside `envs\shiokmart`.
- To load the database with Docker, start Docker Desktop first, then run this in PowerShell from the repo root:

  ```powershell
  $ docker compose up -d
  $ Get-Content data\sql\shiokmart_commerce.sql | docker compose exec -T mysql mysql -uroot -pcapstone
  ```

  The `mysql: [Warning] Using a password...` line is expected. Check the load with `docker compose exec -T mysql mysql -uroot -pcapstone -e "SELECT COUNT(*) FROM shiokmart.orders;"`. It should return 10931.

- Run the API check in section 2 exactly as written there: `python scripts/check_api.py`. Forward slashes work in PowerShell too.

### 2. Test the dependencies

Run these from the repo root with `shiokmart` active. Run them after every `conda env create` or `conda env update`.

**Imports.** Checks that every active Python package loads:

```bash
$ python -c "import langgraph, langchain, langchain_openai, openai, dotenv, pandas, openpyxl, pytesseract, PIL, streamlit; print('imports ok')"
imports ok
```

**Tesseract (OCR).** Checks the binary, then reads a product label as a unit test:

```bash
$ tesseract --version | head -n 1
tesseract 5.5.3

$ python -c "from PIL import Image; import pytesseract; print(pytesseract.image_to_string(Image.open('data/images/product_labels/label_SM-1001.jpg')))"
SHIOK SNACKS
Laksa Instant Noodles (4-pack)

NET WEIGHT: 340g

INGREDIENTS:

Noodles (wheat), laksa paste (dried shrimp, coconut
milk, chilli), oil

ALLERGEN INFO: Contains gluten, crustacean

May contain traces of nuts, sesame and gluten.

‘S) Certified — MUIS

BEST BEFORE: 06/2027

BATCH: A3579 | SKU SM-1001

storage: Store in cool dry place
Manufactured for: ShiokMart Pte Ltd, 71 Ubi Rd 1, Singapore 408732

```

The second command prints the text from the label.

**API key.** Checks that your key and the network connection work. This needs the `.env` file from step 4 above:

```bash
$ python scripts/check_api.py
reply: Pong
tokens: 14 in, 2 out
```

If all three pass, the environment is ready.

### 3. Upgrading from an earlier setup

Use the option that matches how you set up before. Your code, `data/` and `.env` are not affected.

**Only used `conda-env.yml`** (you never ran `pip install` or `conda install` inside `shiokmart`): update in place.

```bash
$ conda activate shiokmart
$ conda env update -f conda-env.yml --prune
```

**Installed packages by hand** (`pip install` or `conda install` inside `shiokmart`): rebuild, so your packages match everyone else's. `--prune` does not remove pip-installed packages, so an update can leave extras behind. A rebuild downloads the packages again, but conda and pip cache them, so it is usually faster than the first install.

```bash
$ conda env list                    # the active environment has a *
$ conda deactivate
$ conda env remove -n shiokmart     # deletes the old environment only
$ conda env create -f conda-env.yml
$ conda activate shiokmart
```

**Used a `.venv`** (for example from the original README: `python3 -m venv .venv && source .venv/bin/activate`), or a `shiokmartenv` environment: nothing needs removing. Deactivate the old environment, then create `shiokmart`.

```bash
$ deactivate                        # leave the .venv (Windows: works in PowerShell too)
$ conda env create -f conda-env.yml
$ conda activate shiokmart
```

Once `shiokmart` works, you can remove the old environments yourself if you no longer need them. For `shiokmartenv`, run `conda env remove -n shiokmartenv`. Deleting the `.venv` folder is optional.

After any of these, run the checks in section 2.

### 4. Managing dependencies

All dependencies live in `conda-env.yml`:

- **Active** packages (the top of the `pip:` section) are installed now.
- **Commented-out** packages (`# - name`) are course dependencies that are not installed yet. Each has a comment explaining why it is there. Uncomment one when a lesson or your code first needs it.

To add a new dependency:

1. Add the line to `conda-env.yml` in the right section, with a comment saying what it is for.
2. Update your environment:

   ```bash
   $ conda env update -f conda-env.yml --prune
   ```

3. Check the installed versions against `conda-env.yml`:

   ```bash
   $ conda list | grep -iE "langgraph|langchain|openai|streamlit|pytesseract"
   ```

   Windows: `conda list | findstr /i "langgraph langchain openai streamlit pytesseract"`

4. Run the checks in section 2.
5. Commit `conda-env.yml` and say in the commit message that teammates need to run the update.

After you pull changes to `conda-env.yml`, run the update command in step 2.

### 5. Troubleshooting

- **`UnicodeEncodeError: 'ascii' codec can't encode character` when running `check_api.py`:** the API key in `.env` contains a character that isn't plain ASCII. This usually happens when the key is copied from a PDF, which can turn letters such as "fl" into a ligature. Retype the key in `.env` by hand, or paste it from a plain-text source, then run the check again. Don't paste the key into chat or commits.
- **`conda env list` shows no `*` next to `shiokmart`:** the environment isn't active. Run `$ conda activate shiokmart`.
- **`tesseract` not found on Windows:** check `$ tesseract --version` in the same terminal. If `pytesseract` still can't find it, set `pytesseract.pytesseract.tesseract_cmd` to the full path of `tesseract.exe` in the code.
- **Any command fails after pulling changes:** run `$ conda env update -f conda-env.yml --prune`, then the checks in section 2 again.
