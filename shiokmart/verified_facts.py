"""Module: shiokmart/verified_facts.py

Read-only access to the stage 4 label facts published in MySQL database `verified_facts`.

A fact is one value for one (sku, batch, category), taken from a human decision on the label photo
(or a stage 2 pass where no check was needed). A gap is a field with no usable value, with the reason.
Nothing here writes to the database. The chatbot connects with the reader account only.

This module defines:
- VerifiedFactsReader: runs the two lookups (facts and gaps) for one SKU and category
- LabelLookup, LabelFact, LabelGap: what the lookups return
- render_lookup(): turns a lookup into the answer text, outcome and citations (no database)

Imports:
- shiokmart.config: connection settings (FACTS_MYSQL_READER_* and FACTS_MYSQL_DATABASE)
- shiokmart.data: SourceError, raised with a safe message when the database cannot be reached

Example:
    >>> lookup = LabelLookup(facts=[LabelFact("A3579", "CERTIFIED", "label_SM-1001.jpg", 4, "2026-11-12T10:54", "2026-11-11.8")])
    >>> outcome, answer, sources = render_lookup("Laksa (SM-1001)", "Halal", lookup)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

import pymysql

from shiokmart.config import settings
from shiokmart.data import SourceError

# Stage 4 writes these codes. Each one is spelled out so the chatbot never turns a code into a guess.
# NONE means the label has no halal mark or statement; it is not the same as "non-halal".
HALAL_TEXT = {
    "CERTIFIED": "Halal certified (MUIS mark on the label)",
    "NOT_CERTIFIED": "The label says not certified",
    "NON_HALAL": "The label says non-halal",
    "NONE": "No halal mark or statement on the label",
}

# Gap reasons written by stage 4 (distil.py), in plain words for the customer.
GAP_TEXT = {
    "ambiguous": "the date could be read two ways",
    "no_decision": "the label has not been checked yet",
    "unclear": "staff marked it unclear on the photo",
    "conflict": "the readings disagree",
    "batch_unknown": "the batch is not known",
    "no_photo": "no label photo for this batch",
}


MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def day_first_date(seen: str) -> str:
    """Read a dd/mm/yy label date day first, as the client ruled: 12/01/27 is 12 Jan 2027.
    Returns "" when the text is not a valid dd/mm/yy or dd/mm/yyyy date."""
    found = re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})\s*", seen)
    if not found:
        return ""
    day, month, year_text = int(found[1]), int(found[2]), found[3]
    year = int(year_text) if len(year_text) == 4 else 2000 + int(year_text)
    try:
        date(year, month, day)
    except ValueError:
        return ""
    return f"{day} {MONTHS[month - 1]} {year}"


def gap_text(gap: "LabelGap") -> str:
    """The plain-words reason for a gap."""
    return GAP_TEXT.get(gap.reason, gap.reason)


def is_day_first_date(gap: "LabelGap") -> bool:
    """A date the stage 4 build left as a gap because day and month could swap. The client ruled
    that dates on our labels are day first, so these are answered, not handed to staff."""
    return gap.reason == "ambiguous" and bool(day_first_date(gap.value_seen))


@dataclass(frozen=True)
class LabelFact:
    batch: str
    value: str
    photo_file: str
    decision_id: int | None
    decided_at: str
    rule_version: str
    raw: str = ""  # the text as printed on the label; `value` is the normalised form used for matching


@dataclass(frozen=True)
class LabelGap:
    batch: str
    reason: str
    photo_file: str
    value_seen: str = ""  # the text read from the label, e.g. a date that could be read two ways


@dataclass
class LabelLookup:
    facts: list[LabelFact] = field(default_factory=list)
    gaps: list[LabelGap] = field(default_factory=list)


class VerifiedFactsReader:
    """Reads facts and gaps for one SKU and category. Opens a connection per call; no writes."""

    def __init__(self, cfg=settings):
        self.cfg = cfg

    def skus_for_batch(self, batch: str) -> list[str]:
        """Which products have a verified fact for this batch. Raises SourceError if MySQL fails."""
        try:
            with pymysql.connect(
                host=self.cfg.mysql_host, port=self.cfg.mysql_port,
                user=self.cfg.facts_reader_user, password=self.cfg.facts_reader_password,
                database=self.cfg.facts_database, charset="utf8mb4",
                connect_timeout=self.cfg.mysql_timeout, read_timeout=self.cfg.mysql_timeout,
                ssl_ca=self.cfg.mysql_ssl_ca or None,
            ) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT DISTINCT sku FROM fact WHERE batch = %s ORDER BY sku", (batch.upper(),))
                    return [r[0] for r in cur.fetchall()]
        except pymysql.MySQLError as exc:
            raise SourceError("I'm unable to check the verified label facts right now.") from exc

    def lookup(self, sku: str, category: str) -> LabelLookup:
        """Return the facts and gaps for this SKU and category. Raises SourceError if MySQL fails."""
        try:
            with pymysql.connect(
                host=self.cfg.mysql_host, port=self.cfg.mysql_port,
                user=self.cfg.facts_reader_user, password=self.cfg.facts_reader_password,
                database=self.cfg.facts_database, charset="utf8mb4",
                connect_timeout=self.cfg.mysql_timeout, read_timeout=self.cfg.mysql_timeout,
                ssl_ca=self.cfg.mysql_ssl_ca or None,
            ) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT batch, value_norm, photo_file, decision_id, decided_at, rule_version, value_raw "
                        "FROM fact WHERE sku = %s AND category = %s ORDER BY batch",
                        (sku, category))
                    fact_rows = cur.fetchall()
                    cur.execute(
                        "SELECT batch, reason, photo_file, value_seen FROM gap "
                        "WHERE sku = %s AND category = %s ORDER BY batch",
                        (sku, category))
                    gap_rows = cur.fetchall()
        except pymysql.MySQLError as exc:
            raise SourceError("I'm unable to check the verified label facts right now.") from exc
        return LabelLookup(
            facts=[LabelFact(r[0], r[1], r[2], r[3], str(r[4] or ""), str(r[5] or ""), str(r[6] or ""))
                   for r in fact_rows],
            gaps=[LabelGap(r[0], r[1], r[2] or "", str(r[3] or "")) for r in gap_rows],
        )


def filter_lookup(lookup: LabelLookup, batch: str) -> LabelLookup:
    """Keep only the rows for one batch (batch-level questions)."""
    return LabelLookup(
        facts=[f for f in lookup.facts if f.batch.upper() == batch.upper()],
        gaps=[g for g in lookup.gaps if g.batch.upper() == batch.upper()],
    )


def _shown_value(category: str, value: str) -> str:
    if category == "halal":
        return HALAL_TEXT.get(value, value)
    return value if value else "not stated on the label"


def _citation(fact: LabelFact) -> str:
    """Cite the photo and the decision. The reviewer's name is left out on purpose."""
    if fact.decision_id is None:
        return f"{fact.photo_file} · stage 2 check, rules {fact.rule_version}"
    return f"{fact.photo_file} · decision {fact.decision_id} · {fact.decided_at[:10]}"


def render_lookup(title: str, name: str, lookup: LabelLookup,
                  category: str = "") -> tuple[str, str, list[str]]:
    """Return (outcome, answer, sources) for a lookup. Pure: no database, no model.

    - No facts and no gaps: the product has no verified facts for this field.
    - Gaps only: say why it could not be determined, cite the photo, never guess.
    - Facts: one line per batch. Other batches with gaps are named, so nothing is hidden.
    """
    if not lookup.facts and not lookup.gaps:
        return ("undetermined",
                f"{title}\n{name}: no verified label facts for this product yet. Please ask our staff.",
                [])
    dated = [g for g in lookup.gaps if is_day_first_date(g)]
    gaps = [g for g in lookup.gaps if not is_day_first_date(g)]
    if not lookup.facts and not dated:
        reasons = "; ".join(f"batch {g.batch}: {gap_text(g)}" for g in gaps)
        sources = [g.photo_file for g in gaps if g.photo_file]
        return ("undetermined",
                f"{title}\n{name}: I couldn't determine this from the label photo ({reasons}). "
                "Please ask our staff.",
                sources)
    # Show the text as printed on the label; halal still uses the code for HALAL_TEXT.
    lines = [f"- batch {f.batch}: {_shown_value(category, f.value if category == 'halal' else (f.raw or f.value))}"
             for f in lookup.facts]
    lines += [f"- batch {g.batch}: {day_first_date(g.value_seen)} (the label reads {g.value_seen.strip()}, "
              "read day first)" for g in dated]
    answer = f"{title}\n{name}:\n" + "\n".join(lines)
    if gaps:
        missing = "; ".join(f"batch {g.batch} ({gap_text(g)})" for g in gaps)
        answer += f"\nNo verified value for {missing}. Please ask our staff."
    sources = [_citation(f) for f in lookup.facts] + [g.photo_file for g in dated if g.photo_file]
    return "found", answer, sources
