"""Start one of the two Streamlit pages on the port set in .env.

Usage (from the repo root, with the shiokmart env active):

    python scripts/run_ui.py chatbot      # shiokmart/app.py
    python scripts/run_ui.py review       # scripts/stage3/app.py

Ports come from .env:
    CHATBOT_UI_PORT (default 8501)
    REVIEW_UI_PORT  (default 8502)

Streamlit reads its port before Python runs, so the port has to be passed on the
command line; this launcher reads .env and does that. Secrets in .env are not printed.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPS = {
    "chatbot": ("shiokmart/app.py", "CHATBOT_UI_PORT", "8501"),
    "review": ("scripts/stage3/app.py", "REVIEW_UI_PORT", "8502"),
}


def read_env(path: Path) -> dict:
    """Read KEY=VALUE lines from .env. Comments and blank lines are skipped."""
    values = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in APPS:
        print(f"usage: python {sys.argv[0]} {{chatbot|review}}", file=sys.stderr)
        return 2
    app, port_key, default_port = APPS[sys.argv[1]]
    env = read_env(ROOT / ".env")
    port = os.environ.get(port_key) or env.get(port_key) or default_port
    if not port.isdigit() or not (1024 <= int(port) <= 65535):
        print(f"{port_key} must be a port number between 1024 and 65535", file=sys.stderr)
        return 2
    cmd = [
        sys.executable, "-m", "streamlit", "run", app,
        "--server.address", "127.0.0.1",
        "--server.port", port,
        "--server.headless", "true",
    ]
    print(f"starting {sys.argv[1]} ({app}) on http://127.0.0.1:{port}", flush=True)
    return subprocess.call(cmd, cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
