"""Read label photos with gpt-4o-mini and save the fields to a JSON file.

The output is a DRAFT. Check each row against its photo before using it,
especially allergens.
"""
import argparse
import base64
import json
import re
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

parser = argparse.ArgumentParser(description="Read product label photos with gpt-4o-mini.")
parser.add_argument(
    "--limit", type=int, default=3,
    help="how many labels to read, in SKU order; 0 means all (default: 3)",
)
args = parser.parse_args()

load_dotenv()  # loads OPENAI_API_KEY from .env
client = OpenAI()

# "Exactly as printed" and "null" stop the model from tidying or guessing.
# Dates stay as printed (some are month-only, like 04/2027), so we can audit them later.
PROMPT = (
    "Read this product label. Return JSON with these keys: product_name, net_weight, "
    "ingredients, allergens_contains, allergens_may_contain, halal_status, best_before, "
    "batch, sku, storage. Copy the text exactly as printed. Use null if a field is missing."
)

# Relative path: run this from the repository root, or the script finds no images
files = sorted(Path("data/images/product_labels").glob("*.jpg"))
if args.limit > 0:
    files = files[:args.limit]  # 0 (or negative) means all labels

results = []
total_in = 0  # tokens sent
total_out = 0  # tokens received
for path in files:
    # The API takes images as text inside the request, so encode the file as base64.
    image = base64.b64encode(path.read_bytes()).decode()
    reply = client.chat.completions.create(
        model="gpt-4o-mini",
        response_format={"type": "json_object"},  # forces valid JSON back
        messages=[{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image}"}},
        ]}],
    )
    total_in += reply.usage.prompt_tokens
    total_out += reply.usage.completion_tokens
    row = json.loads(reply.choices[0].message.content)
    row["source_file"] = path.name  # every answer must cite its source image
    row["verified"] = False  # a human sets this to True after checking the photo

    # Automatic checks: collect problems so a human looks at these rows first
    problems = []
    if row.get("sku") not in path.name:
        problems.append("sku does not match file name")
    # Known label date formats: 06/2027, 04/07/2027, 04 Jul 2027, and DD/MM/YY (e.g. 12/01/27)
    date_formats = r"(\d{2}/)?\d{2}/\d{4}|\d{1,2} [A-Z][a-z]{2} \d{4}|\d{2}/\d{2}/\d{2}"
    if not re.fullmatch(date_formats, str(row.get("best_before"))):
        problems.append("best_before is missing or in an unknown format")
    if not row.get("allergens_contains"):
        problems.append("allergens_contains is empty")
    row["problems"] = problems
    results.append(row)
    print("done:", path.name, problems or "")

Path("outputs").mkdir(exist_ok=True)  # outputs/ is gitignored
Path("outputs/label_extract.json").write_text(json.dumps(results, indent=2))

# gpt-4o-mini list price (check current OpenAI pricing): $0.15 per 1M input tokens, $0.60 per 1M output tokens
cost = total_in * 0.15 / 1_000_000 + total_out * 0.60 / 1_000_000
print(f"tokens: {total_in} in, {total_out} out, about US${cost:.4f}")
