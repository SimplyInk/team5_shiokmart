### Installation

1. Clone the repository:

```bash
# Clone or navigate to the project
git clone https://github.com/fde-sctp-aieng-PT-Cohort1/team5_shiokmart.git team5_shiokmart
cd team5_shiokmart

2A. Create and activate conda environment (recommended):

```bash
conda init bash # (first-time only)
conda activate shiokmartenv
conda create --name shiokmartenv python=3.11 # only setup once
```

2B. Create and activate a virtual environment (use python 3.11):

```bash
python -m venv .venv
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Windows (Git Bash)
source .venv/Scripts/activate
# On MacOS and Linux: source .venv/bin/activate
```

3A. Install dependencies (using conda):

```bash
conda install openai
conda install python-dotenv
```

3B. Install dependencies (using pip):

```bash
pip install -r requirements.txt
```

### Running the pipeline

```bash
# Console logging (default)
python scripts/check_api.py
```


### Sample Outputs

```bash
(.venv) (shiokmartenv) 
ERIC NG@LAPTOP-MT5ND6S9 UCRT64 /d/team5_shiokmart-feature-api-smoke-test
$ python scripts/check_api.py
Warning: ignoring missing SSL_CERT_FILE: C:\ProgramData\anaconda3\envs\shiokmartenv/ssl/cacert.pem
reply: Pong
tokens: 14 in, 2 out
(.venv) (shiokmartenv) 
ERIC NG@LAPTOP-MT5ND6S9 UCRT64 /d/team5_shiokmart-feature-api-smoke-test
$ 
```