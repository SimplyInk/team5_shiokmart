"""Optional minimal-message intent parsing; business sources stay local."""

import os
import sqlite3
from contextlib import closing
from decimal import Decimal
from typing import Literal

from langchain_core.exceptions import OutputParserException
from langchain_openai import ChatOpenAI
from openai import OpenAIError
from pydantic import BaseModel, Field, ValidationError

from shiokmart.config import settings
from shiokmart.data import SourceError
from shiokmart.guardrails import redact


class ParsedIntent(BaseModel):
    intent: Literal["product", "order", "refund", "unsupported"]
    product_query: str = Field(default="", max_length=160)
    order_id: int | None = Field(default=None, ge=1, le=2147483647)
    consignment: str | None = Field(default=None, pattern=r"^SG\d{10}$")


def enabled() -> bool:
    return os.getenv("ENABLE_LLM_ROUTING", "true").lower() == "true"


def prices() -> tuple[Decimal, Decimal, Decimal]:
    try:
        values = tuple(Decimal(os.environ[key]) for key in (
            "MODEL_INPUT_USD_PER_MILLION", "MODEL_OUTPUT_USD_PER_MILLION", "API_BUDGET_USD"
        ))
    except (KeyError, ArithmeticError) as exc:
        raise SourceError("LLM routing requires explicit model prices and API_BUDGET_USD in .env.") from exc
    if any(not value.is_finite() or value <= 0 for value in values):
        raise SourceError("LLM prices and API budget must be positive finite amounts.")
    return values[0], values[1], values[2]


def reserve(input_price: Decimal, output_price: Decimal, budget: Decimal, call_id: str) -> Decimal:
    # Message is bounded to 2,000 characters; this deliberately over-reserves input.
    ceiling = (8192 * input_price + 256 * output_price) / Decimal(1_000_000)
    settings.trace_file.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(settings.trace_file, timeout=5)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS llm_calls (id TEXT PRIMARY KEY, model TEXT, "
            "status TEXT, input_tokens INTEGER, output_tokens INTEGER, cost_usd TEXT)"
        )
        connection.execute("BEGIN IMMEDIATE")
        spent = sum((Decimal(row[0]) for row in connection.execute(
            "SELECT cost_usd FROM llm_calls"
        )), Decimal(0))
        if spent + ceiling > budget:
            raise SourceError("The configured API budget is exhausted; LLM routing was not called.")
        connection.execute(
            "INSERT INTO llm_calls VALUES (?, ?, 'reserved', 0, 0, ?)",
            (call_id, os.getenv("OPENAI_MODEL", "gpt-4o-mini"), str(ceiling)),
        )
    return ceiling


def parse_intent(message: str, call_id: str) -> tuple[ParsedIntent, str]:
    if not os.getenv("OPENAI_API_KEY"):
        raise SourceError("LLM routing is enabled but OPENAI_API_KEY is missing.")
    input_price, output_price, budget = prices()
    try:
        reserve(input_price, output_price, budget, call_id)
    except sqlite3.Error as exc:
        raise SourceError("API budget monitoring is unavailable; no LLM call was made.") from exc
    llm = ChatOpenAI(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        base_url=os.getenv("OPENAI_BASE_URL") or None,
        temperature=0, max_tokens=256, timeout=15, max_retries=0,
    )
    # The model only labels the question (intent + identifiers). It never writes the answer.
    classifier = llm.with_structured_output(ParsedIntent, include_raw=True)
    try:
        response = classifier.invoke([
            ("system", "Extract only intent and an explicitly supplied identifier or product name. "
             "Intents: product, order, refund, unsupported. Never invent an identifier. "
             # Without this line the model refused label questions as "unsupported".
             # Symptom reports and nutrition questions never get here: code guardrails stop them first.
             "Questions about a product's price, weight, storage, expiry, best-before, halal status, "
             "stock, reviews, vegetarian or vegan suitability, ingredients, "
             "allergens (including whether it contains a given ingredient) or label are product questions. "
             "Pre-purchase questions like 'thinking to order <product>' asking about a product attribute "
             "(expiry, halal, allergens, price, etc.) are product questions, not order enquiries. "
             "Return only the product name in product_query, stripping conversational filler. "
             "Never answer the question or make business decisions."),
            ("human", redact(message)),
        ])
    except (OpenAIError, OutputParserException, ValidationError) as exc:
        # The reservation remains charged conservatively: a timeout may still bill.
        raise SourceError("LLM intent parsing failed. Local routing was used; reserved API cost remains tracked.") from exc
    raw = response.get("raw")
    usage = getattr(raw, "usage_metadata", None)
    warning = ""
    if usage and isinstance(usage.get("input_tokens"), int) and isinstance(usage.get("output_tokens"), int):
        cost = (usage["input_tokens"] * input_price + usage["output_tokens"] * output_price) / Decimal(1_000_000)
        try:
            with closing(sqlite3.connect(settings.trace_file, timeout=5)) as connection, connection:
                connection.execute(
                    "UPDATE llm_calls SET status='completed', input_tokens=?, output_tokens=?, "
                    "cost_usd=? WHERE id=?",
                    (usage["input_tokens"], usage["output_tokens"], str(cost), call_id),
                )
        except sqlite3.Error:
            warning = "Actual usage could not be saved; the conservative API cost reservation remains."
    else:
        warning = "The endpoint did not report tokens; a conservative API cost reservation remains."
    parsed = response.get("parsed")
    if not isinstance(parsed, ParsedIntent):
        raise SourceError("The LLM returned an invalid intent; local routing was used.")
    return parsed, warning
