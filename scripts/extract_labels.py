"""Read label photos with gpt-4o-mini and save the fields to a JSON file.

The output is a DRAFT. Check each row against its photo before using it,
especially allergens.
"""
import base64
import json
import re
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()  # loads OPENAI_API_KEY from .env
client = OpenAI()

# "Exactly as printed" and "null" stop the model from tidying or guessing.
# Dates stay as printed (some are month-only, like 04/2027), so we can audit them later.
PROMPT = (
    "Read this product label. Return JSON with these keys: product_name, net_weight, "
    "ingredients, allergens_contains, allergens_may_contain, halal_status, best_before, "
    "batch, sku, storage. Copy the text exactly as printed. Use null if a field is missing."
)

LIMIT = 3  # how many labels to read; raise it once the output looks right

results = []
total_in = 0  # tokens sent
total_out = 0  # tokens received
for path in sorted(Path("data/images/product_labels").glob("*.jpg"))[:LIMIT]:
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
    # Known label date formats: 06/2027, 04/07/2027, 04 Jul 2027
    date_formats = r"(\d{2}/)?\d{2}/\d{4}|\d{1,2} [A-Z][a-z]{2} \d{4}"
    if not re.fullmatch(date_formats, str(row.get("best_before"))):
        problems.append("best_before is missing or in an unknown format")
    if not row.get("allergens_contains"):
        problems.append("allergens_contains is empty")
    row["problems"] = problems
    results.append(row)
    print("done:", path.name, problems or "")

Path("outputs").mkdir(exist_ok=True)  # outputs/ is gitignored
Path("outputs/label_extract.json").write_text(json.dumps(results, indent=2))

# gpt-4o-mini list price: $0.15 per 1M input tokens, $0.60 per 1M output tokens
cost = total_in * 0.15 / 1_000_000 + total_out * 0.60 / 1_000_000
print(f"tokens: {total_in} in, {total_out} out, about US${cost:.4f}")
