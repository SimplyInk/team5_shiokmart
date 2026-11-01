"""One tiny gpt-4o-mini call to confirm the endpoint and key work."""
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

ssl_cert_file = os.getenv("SSL_CERT_FILE")
if ssl_cert_file and not Path(ssl_cert_file).is_file():
    print(f"Warning: ignoring missing SSL_CERT_FILE: {ssl_cert_file}")
    os.environ.pop("SSL_CERT_FILE")

if not OPENAI_API_KEY:
    raise SystemExit("OPENAI_API_KEY is missing. Check your .env file.")

client = OpenAI(api_key=OPENAI_API_KEY)  # reads OPENAI_API_KEY from the environment

resp = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Reply with the single word: pong"}],
    max_tokens=5,
)
print("reply:", resp.choices[0].message.content)
print(f"tokens: {resp.usage.prompt_tokens} in, {resp.usage.completion_tokens} out")
