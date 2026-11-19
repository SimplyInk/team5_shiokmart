"""Bounded, parameterized retrieval from approved local sources."""

import csv
import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import pymysql
from pymysql.cursors import DictCursor

from shiokmart.config import ROOT, Settings, settings
from shiokmart.guardrails import redact


# Words customers use (client, 17 Nov) for words in the catalog names (D5).
NAME_SYNONYMS = {"chips": "crisps", "sweets": "candy", "powder": "seasoning"}


class SourceError(RuntimeError):
    """Safe source failure message, without credentials or raw records."""


class CommerceRepository:
    def __init__(self, config: Settings = settings):
        self.config = config

    def _query(self, sql: str, parameters: tuple[object, ...]) -> list[dict[str, Any]]:
        """Run one read-only, parameterised query. Every MySQL call goes through here."""
        cfg = self.config
        if not cfg.mysql_password:
            raise SourceError("MySQL is not configured: enter MYSQL_PASSWORD in the local .env.")
        if cfg.mysql_database != "shiokmart":
            raise SourceError("Only the shiokmart schema is approved.")
        if cfg.mysql_host not in {"127.0.0.1", "localhost", "::1"} and not cfg.mysql_ssl_ca:
            raise SourceError("Remote MySQL requires MYSQL_SSL_CA for verified TLS.")
        for attempt in range(2):
            try:
                with pymysql.connect(
                    host=cfg.mysql_host, port=cfg.mysql_port,
                    user=cfg.mysql_user, password=cfg.mysql_password,
                    database=cfg.mysql_database, cursorclass=DictCursor,
                    connect_timeout=cfg.mysql_timeout, read_timeout=cfg.mysql_timeout,
                    write_timeout=cfg.mysql_timeout,
                    ssl_ca=cfg.mysql_ssl_ca or None,
                    ssl_verify_cert=bool(cfg.mysql_ssl_ca),
                    ssl_verify_identity=bool(cfg.mysql_ssl_ca),
                ) as connection:
                    with connection.cursor() as cursor:
                        cursor.execute("START TRANSACTION READ ONLY")  # cannot change data
                        cursor.execute(sql, parameters)
                        rows = cursor.fetchmany(101)  # cap results at 100 rows
                        if len(rows) > 100:
                            raise SourceError("Too many matching records; manual review is required.")
                        return list(rows)
            except pymysql.err.OperationalError as exc:
                # Retry once on a dropped connection, then give an honest "can't check".
                if attempt == 0 and exc.args[0] in {2003, 2006, 2013}:
                    time.sleep(0.2)
                    continue
                raise SourceError(
                    "I'm currently unable to access our customer database. "
                    "Please connect with our support team for immediate assistance. "
                    "They'll be happy to help with your enquiry."
                ) from exc
            except pymysql.MySQLError as exc:
                raise SourceError(
                    "I'm experiencing a technical issue retrieving your information. "
                    "Our support team is available to assist you right away."
                ) from exc
        raise SourceError(
            "I'm having trouble accessing our systems at the moment. "
            "Please reach out to our support team—they're ready to help."
        )

    def products(self, query: str) -> list[dict[str, Any]]:
        """Find products by SKU, or by name (every word must appear in the name).

        An exact SMX- SKU is an alias of its SM- twin (client ruling, 17 Nov): if exactly one
        SM- row has the same name, that row is returned with ``alias_of`` set to the SMX- SKU, so
        the answer uses the SM- price and label. With no twin, or several, the SMX- row itself is
        returned rather than a guess.
        """
        columns = "sku, product_name, brand, unit_price, net_weight_g, storage_type, status"
        if re.fullmatch(r"SMX?-\d{3,6}", query, re.I):
            rows = self._query(f"SELECT {columns} FROM catalog WHERE sku = %s", (query.upper(),))
            if rows and query.upper().startswith("SMX-"):
                same_name = self._query(
                    f"SELECT {columns} FROM catalog WHERE product_name = %s", (rows[0]["product_name"],)
                )
                twins = [row for row in same_name if row["sku"].startswith("SM-")]
                if len(twins) == 1:  # zero or several: no twin, rather than guess
                    twins[0]["alias_of"] = query.upper()
                    return twins
            return rows
        else:
            # "the pineapple one": "one" is not part of a name (the LLM may pass it through).
            terms = [term for term in re.findall(r"[\w'-]+(?:\.[\w'-]+)*", query)
                     if term.lower() not in {"one", "ones"}]
            if not terms:
                return []
            # Customers' words for catalog words (client's nickname list, 17 Nov), and plurals:
            # "tarts" searches for "tart", which the LIKE match still finds inside "Tart Balls".
            terms = [NAME_SYNONYMS.get(term.lower(), term) for term in terms]
            terms = [term[:-1] if len(term) > 3 and term.lower().endswith("s") else term for term in terms]
            conditions = " AND ".join("product_name LIKE %s" for _ in terms[:12])
            rows = self._query(
                f"SELECT {columns} FROM catalog WHERE {conditions} ORDER BY sku",
                tuple("%" + term.replace("\\", "\\\\").replace("_", "\\_") + "%" for term in terms[:12]),
            )
        current_names = {row["product_name"] for row in rows if row["sku"].startswith("SM-")}
        # An SMX- entry with the same name as an SM- entry is treated as an old twin
        # and hidden from the customer's list.
        hidden = {row["sku"]: row for row in rows
                  if row["sku"].startswith("SMX-") and row["product_name"] in current_names}
        unique = {row["sku"]: row for row in rows if row["sku"] not in hidden}
        # But remember its storage on the visible product, so a storage question can
        # say "the sources disagree" if the twin and the label differ.
        for twin in hidden.values():
            for row in unique.values():
                if row["product_name"] == twin["product_name"]:
                    row.setdefault("twins", []).append(
                        {"sku": twin["sku"], "storage_type": twin["storage_type"]})
        return list(unique.values())

    def order(self, order_id: int) -> dict[str, Any] | None:
        # Customer name/phone are deliberately not selected or persisted.
        rows = self._query(
            "SELECT order_id, order_date, order_total, shipping_fee, channel, status "
            "FROM orders WHERE order_id = %s", (order_id,),
        )
        return rows[0] if rows else None

    def items(self, order_id: int) -> list[dict[str, Any]]:
        return self._query(
            "SELECT line_id, sku, qty, unit_price FROM order_items "
            "WHERE order_id = %s ORDER BY line_id", (order_id,),
        )

    def refunds(self, order_id: int) -> list[dict[str, Any]]:
        return self._query(
            "SELECT refund_id, refund_date, refund_amount, status FROM refunds "
            "WHERE order_id = %s ORDER BY refund_date, refund_id", (order_id,),
        )

    def refund_by_id(self, refund_id: int) -> dict[str, Any] | None:
        rows = self._query(
            "SELECT refund_id, order_id, refund_date, refund_amount, status FROM refunds "
            "WHERE refund_id = %s", (refund_id,),
        )
        return rows[0] if rows else None


class LocalSources:
    COURIER_STATUSES = {"DELIVERED", "LOST_CLAIM", "RTS", "IN_TRANSIT", "EXCEPTION",
                        "OUT_FOR_DELIVERY", "PENDING", "FAILED", "LOST"}

    def __init__(self, config: Settings = settings):
        self.config = config

    def courier_path(self) -> Path:
        return self.config.courier_file

    def image_path(self, sku: str) -> Path | None:
        if not re.fullmatch(r"SMX?-\d{3,6}", sku):
            raise SourceError("Invalid product label identifier.")
        folder = self.config.image_dir
        for extension in (".jpg", ".jpeg", ".png"):
            path = folder / f"label_{sku}{extension}"
            if path.is_file():
                return path
        return None

    def courier(self, order_id: int | None = None,
                consignment: str | None = None) -> tuple[list[dict[str, str]], str]:
        # Courier CSV: reject missing columns, duplicates and unknown statuses
        # rather than guess, so bad data becomes "I couldn't check" not a wrong answer.
        path = self.courier_path()
        required = {"consignment_no", "order_ref", "handover_date", "courier", "delivery_status"}
        try:
            with path.open(encoding="utf-8-sig", newline="") as file:
                reader = csv.DictReader(file)
                if not required.issubset(reader.fieldnames or []):
                    raise SourceError("Courier CSV has missing columns.")
                matches = []
                seen = set()
                for row in reader:
                    if any(row.get(key) is None for key in required):
                        raise SourceError("Courier CSV has a malformed row.")
                    record = {key: row[key].strip() for key in required}
                    if record["consignment_no"] in seen:
                        raise SourceError("Courier CSV has duplicate consignment numbers.")
                    seen.add(record["consignment_no"])
                    if not re.fullmatch(r"SM-\d+", record["order_ref"]):
                        raise SourceError("Courier CSV has an invalid order reference.")
                    if record["delivery_status"] not in self.COURIER_STATUSES:
                        raise SourceError("Courier CSV has an unknown or empty delivery status.")
                    if (consignment and record["consignment_no"] == consignment) or (
                        order_id is not None and record["order_ref"] == f"SM-{order_id}"
                    ):
                        matches.append(record)
                return matches, str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name
        except (OSError, UnicodeError, csv.Error) as exc:
            raise SourceError("I couldn't check the courier CSV; the source is unavailable or unreadable.") from exc

    def policy(self) -> dict[str, str]:
        """Read the refund policy text and a short hash so answers cite which version."""
        path = self.config.policy_file
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise SourceError("I couldn't check the refund policy document.") from exc
        if not text.strip():
            raise SourceError("The refund policy is empty.")
        return {"text": text, "version": hashlib.sha256(text.encode()).hexdigest()[:12],
                "source": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name}

    def _read_xlsx_rows(self, path: Path) -> list[dict[str, str]]:
        """Read worksheet 1 rows from an .xlsx file starting at header row 3."""
        ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        try:
            with zipfile.ZipFile(path) as archive:
                strings: list[str] = []
                if "xl/sharedStrings.xml" in archive.namelist():
                    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                    strings = ["".join(si.itertext()) for si in root.findall("s:si", ns)]
                sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError, ValueError) as exc:
            raise SourceError("I couldn't check the 3PL stock file; the source is unavailable or unreadable.") from exc

        headers: dict[str, str] = {}
        records: list[dict[str, str]] = []
        for row in sheet.findall(".//s:row", ns):
            row_num = int(row.attrib.get("r", "0") or 0)
            cells: dict[str, str] = {}
            for cell in row.findall("s:c", ns):
                col = "".join(ch for ch in cell.attrib.get("r", "") if ch.isalpha())
                cell_type = cell.attrib.get("t")
                val_node = cell.find("s:v", ns)
                inline_node = cell.find("s:is", ns)
                if val_node is not None and val_node.text is not None:
                    val = strings[int(val_node.text)] if cell_type == "s" else val_node.text
                elif inline_node is not None:
                    val = "".join(inline_node.itertext())
                else:
                    val = ""
                cells[col] = val.strip()
            if row_num == 3:
                headers = {col: name for col, name in cells.items() if name}
            elif row_num > 3 and headers and any(cells.values()):
                records.append({name: cells.get(col, "") for col, name in headers.items()})
        if not {"SKU", "QOH", "Unit Wt (kg)", "Loc", "Expiry (nearest batch)", "Remarks"}.issubset(set(headers.values())):
            raise SourceError("3PL stock file has missing columns.")
        return records

    def all_stock(self) -> tuple[list[dict[str, Any]], str]:
        """Read and normalize all rows from the 3PL warehouse stock snapshot."""
        path = self.config.stock_file
        raw_rows = self._read_xlsx_rows(path)
        source = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name
        cleaned: list[dict[str, Any]] = []
        seen_skus: set[str] = set()
        for row in raw_rows:
            sku = row.get("SKU", "").strip().upper()
            if not sku:
                continue
            if sku in seen_skus:
                raise SourceError("3PL stock file has duplicate SKUs.")
            seen_skus.add(sku)
            try:
                qoh = int(round(float(row["QOH"])))
            except (KeyError, ValueError) as exc:
                raise SourceError("3PL stock file has an invalid QOH quantity.") from exc
            wt_raw = row.get("Unit Wt (kg)", "").strip()
            unit_weight_kg: float | None = None
            unit_weight_g: int | None = None
            if wt_raw:
                try:
                    unit_weight_kg = float(wt_raw)
                    unit_weight_g = int(round(unit_weight_kg * 1000))
                except ValueError as exc:
                    raise SourceError("3PL stock file has an invalid unit weight.") from exc
            expiry_raw = row.get("Expiry (nearest batch)", "").strip()
            expiry_iso: str | None = None
            if expiry_raw:
                try:
                    expiry_iso = datetime.strptime(expiry_raw, "%d/%m/%Y").strftime("%Y-%m-%d")
                except ValueError:
                    expiry_iso = None
            remarks = row.get("Remarks", "").strip()
            low_remarks = remarks.lower()
            cleaned.append({
                "sku": sku,
                "desc_3pl": row.get("Desc (3PL)", "").strip(),
                "qoh": qoh,
                "unit_weight_kg": unit_weight_kg,
                "unit_weight_g": unit_weight_g,
                "location": row.get("Loc", "").strip(),
                "expiry_nearest_batch_raw": expiry_raw or None,
                "expiry_nearest_batch_iso": expiry_iso,
                "remarks": remarks or None,
                "has_qc_hold": "qc hold" in low_remarks,
                "has_damaged": "damaged" in low_remarks,
                "is_short_dated": "short-dated" in low_remarks,
                "is_bundle": sku.startswith("BND-"),
            })
        return cleaned, source

    def stock(self, sku: str) -> dict[str, Any]:
        """Return sanitized 3PL stock record for one SKU, with hold flags and unit conversion."""
        normalized = sku.strip().upper()
        if not re.fullmatch(r"(?:SMX?-\d{3,6}|BND-[A-Z0-9-]+)", normalized):
            raise SourceError("Invalid SKU for stock lookup.")
        rows, base_source = self.all_stock()
        source = f"{base_source} (SKU {normalized})"
        match = next((r for r in rows if r["sku"] == normalized), None)
        if match is None:
            return {
                "found": False,
                "sku": normalized,
                "record": None,
                "source": source,
                "text": f"No 3PL warehouse stock record was found for {normalized} in the 30/06/2026 snapshot.",
            }
        weight_str = f"{match['unit_weight_g']} g ({match['unit_weight_kg']} kg)" if match["unit_weight_g"] is not None else "not recorded"
        expiry_str = (
            f"{match['expiry_nearest_batch_raw']} (ISO {match['expiry_nearest_batch_iso']})"
            if match["expiry_nearest_batch_iso"]
            else (match["expiry_nearest_batch_raw"] or "not recorded")
        )
        flags = []
        if match["has_qc_hold"]:
            flags.append("QC hold noted")
        if match["has_damaged"]:
            flags.append("damaged units noted")
        if match["is_short_dated"]:
            flags.append("short-dated batch noted")
        remarks_str = match["remarks"] or "none"
        if flags:
            remarks_str += f" ({', '.join(flags)}; available sellable stock cannot be guaranteed without warehouse confirmation)"
        text = (
            f"3PL Stock Snapshot (30/06/2026) for {normalized}: "
            f"QOH {match['qoh']} units; Location: {match['location']}; "
            f"3PL unit weight: {weight_str}; Nearest batch expiry: {expiry_str}; "
            f"Remarks: {remarks_str}."
        )
        return {"found": True, "sku": normalized, "record": match, "source": source, "text": text}

    def all_reviews(self, label_allergen_text=None) -> tuple[list[dict[str, Any]], str]:
        """Read, deduplicate (4-key: review, channel, date, sku), and sanitize customer reviews.

        label_allergen_text(sku) returns the verified allergen and ingredient text for a product
        (from the stage 4 facts), or None when there are no verified facts or they cannot be read.
        It is only called for reviews that claim shellfish."""
        path = self.config.reviews_file
        source = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name
        required = {"review_id", "sku", "stars", "review", "date", "verified_purchase", "channel"}
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as exc:
            raise SourceError("I couldn't check the customer reviews file; the source is unavailable or unreadable.") from exc

        raw_rows: list[dict[str, Any]] = []
        text_counts: Counter[str] = Counter()
        seen_dedupe: set[tuple[str, str, str, str]] = set()

        for line in lines:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                raise SourceError("Customer reviews file contains invalid JSON.") from exc
            if not isinstance(row, dict) or not required.issubset(row.keys()):
                raise SourceError("Customer reviews file has missing fields.")
            text_clean = str(row["review"]).strip()
            channel = str(row["channel"]).strip().upper()
            date_str = str(row["date"]).strip()
            sku_str = str(row["sku"]).strip().upper()
            dedupe_key = (text_clean, channel, date_str, sku_str)
            if dedupe_key in seen_dedupe:
                continue
            seen_dedupe.add(dedupe_key)
            text_counts[text_clean] += 1
            raw_rows.append({
                "review_id": int(row["review_id"]),
                "sku": sku_str,
                "stars": int(row["stars"]),
                "review": redact(text_clean),
                "raw_text": text_clean,
                "date": date_str,
                "verified_purchase": bool(row["verified_purchase"]),
                "channel": channel,
            })

        label_text_cache: dict[str, str | None] = {}

        def verified_label_text(sku: str) -> str | None:
            if sku not in label_text_cache:
                label_text_cache[sku] = label_allergen_text(sku) if label_allergen_text else None
            return label_text_cache[sku]

        sanitized: list[dict[str, Any]] = []
        for item in raw_rows:
            low_text = item["raw_text"].lower()
            has_allergy_mention = bool(re.search(r"\b(prawn|shellfish|shrimp|allerg\w*|nut|peanut|gluten)\b", low_text))
            has_halal_mention = bool(re.search(r"\b(halal|muis|pork|lard)\b", low_text))
            has_weight_mention = bool(re.search(r"\b\d+\s*(?:g|grams?|kg)\b", low_text))
            is_generic_repeat = text_counts[item["raw_text"]] > 5

            # A review that claims prawn/shellfish is checked against the verified label facts.
            # No verified facts (or they cannot be read) means the claim is unchecked, not false.
            claims_shellfish = bool(re.search(r"\b(prawn|shellfish|shrimp|crustacean)\b", low_text))
            label_allergens = verified_label_text(item["sku"]) if claims_shellfish else None
            label_has_shellfish = bool(label_allergens) and bool(
                re.search(r"\b(prawn|shellfish|shrimp|crustacean)\b", label_allergens.lower()))
            has_safety_conflict = bool(claims_shellfish and label_allergens is not None and not label_has_shellfish)
            unchecked_shellfish_claim = bool(claims_shellfish and label_allergens is None)
            sanitized.append({
                "review_id": item["review_id"],
                "sku": item["sku"],
                "stars": item["stars"],
                "review": item["review"],
                "framed_review": (
                    "[CUSTOMER OPINION - NOT OFFICIAL CERTIFICATION OR ALLERGEN FACT] "
                    f"(review_id={item['review_id']}, {item['stars']}★, {item['channel']}, {item['date']}): "
                    f"{item['review']}"
                ),
                "date": item["date"],
                "verified_purchase": item["verified_purchase"],
                "channel": item["channel"],
                "is_generic_repeat": is_generic_repeat,
                "has_allergy_mention": has_allergy_mention,
                "has_halal_mention": has_halal_mention,
                "has_weight_mention": has_weight_mention,
                "has_safety_conflict": has_safety_conflict,
                "unchecked_shellfish_claim": unchecked_shellfish_claim,
                "citation": f"{source} (review_id={item['review_id']})",
            })
        return sanitized, source

    def reviews(self, sku: str, query: str = "", limit: int = 5, label_allergen_text=None) -> dict[str, Any]:
        """Return deduplicated, PII-redacted customer reviews for a SKU, prioritizing substantive matches.
        label_allergen_text(sku) supplies the verified label allergen text (see all_reviews)."""
        normalized = sku.strip().upper()
        if not re.fullmatch(r"SMX?-\d{3,6}", normalized):
            raise SourceError("Invalid SKU for review lookup.")
        all_rows, base_source = self.all_reviews(label_allergen_text)
        sku_rows = [r for r in all_rows if r["sku"] == normalized]
        if not sku_rows:
            return {
                "found": False,
                "sku": normalized,
                "count": 0,
                "average_stars": None,
                "reviews": [],
                "sources": [base_source],
                "text": f"No customer reviews were found for {normalized}.",
            }
        avg_stars = round(sum(r["stars"] for r in sku_rows) / len(sku_rows), 2)
        terms = [t.lower() for t in re.findall(r"[\w'-]+", query) if len(t) > 2]

        def score_review(r: dict[str, Any]) -> tuple[int, int, int, int]:
            term_hits = sum(1 for t in terms if t in r["review"].lower()) if terms else 0
            safety_boost = 1 if r["has_safety_conflict"] else 0
            substantive = 0 if r["is_generic_repeat"] else 1
            return (term_hits, safety_boost, substantive, -r["review_id"])

        ranked: list[dict[str, Any]] = []
        seen_texts: set[str] = set()
        for candidate in sorted(sku_rows, key=score_review, reverse=True):
            if candidate["review"] in seen_texts and len(ranked) < limit:
                continue
            seen_texts.add(candidate["review"])
            ranked.append(candidate)
            if len(ranked) >= max(1, limit):
                break
        citations = [r["citation"] for r in ranked]
        lines = [
            f"Customer Reviews for {normalized}: {len(sku_rows)} deduplicated reviews "
            f"(average {avg_stars:.2f}/5 stars). Reviews are customer opinions, never official halal, allergen or weight certification:"
        ]
        for r in ranked:
            lines.append(f"- {r['framed_review']}")
            if r["has_safety_conflict"]:
                # Client ruling, 17 Nov (C12): the label is right and a review is a claim, so the customer is
                # told the claim is not on the label, with no warning. Staff see it for the conflicts list.
                lines.append(
                    f"  NOTE: This review's prawn/shellfish claim is not on the verified label for {normalized}. "
                    "A review is a customer's claim, not label information."
                )
                lines.append(  # same prefix as tools.STAFF_NOTE, which hides the line from customers
                    f"[Staff note] Review {r['review_id']} reports prawn/shellfish, but the verified label for "
                    f"{normalized} lists none. The label is right; add this review to the conflicts list."
                )
            elif r["unchecked_shellfish_claim"]:
                lines.append(
                    "  NOTE: This review reports prawn/shellfish, but I couldn't check it against "
                    f"the verified label facts for {normalized}. Please ask our staff."
                )
        return {
            "found": True,
            "sku": normalized,
            "count": len(sku_rows),
            "average_stars": avg_stars,
            "reviews": ranked,
            "sources": citations,
            "text": "\n".join(lines),
        }
