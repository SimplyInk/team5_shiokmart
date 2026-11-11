"""Bounded, parameterized retrieval from approved local sources."""

import csv
import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pymysql
from pymysql.cursors import DictCursor

from shiokmart.config import ROOT, Settings, settings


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
        """Find products by SKU, or by name (every word must appear in the name)."""
        columns = "sku, product_name, brand, unit_price, net_weight_g, storage_type, status"
        if re.fullmatch(r"SMX?-\d{3,6}", query, re.I):
            rows = self._query(f"SELECT {columns} FROM catalog WHERE sku = %s", (query.upper(),))
            if rows and query.upper().startswith("SMX-"):
                rows += self._query(
                    f"SELECT {columns} FROM catalog WHERE product_name = %s", (rows[0]["product_name"],)
                )
        else:
            terms = re.findall(r"[\w'-]+", query)
            if not terms:
                return []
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

    def label(self, sku: str) -> dict[str, object]:
        """Return the team-verified label facts for a SKU (never raw OCR)."""
        try:
            rows = json.loads(self.config.label_checked_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SourceError("Verified label data is not available; manual review is needed.") from exc
        row = next((r for r in rows if isinstance(r, dict) and r.get("sku") == sku), None)
        if row is None or row.get("verified") is not True:
            raise SourceError("No verified label is available for this SKU.")
        fields = [
            ("Ingredients", "ingredients"), ("Contains", "allergens_contains"),
            ("May contain", "allergens_may_contain"), ("Halal", "halal_status"),
            ("Best before", "best_before"), ("Batch", "batch"),
            ("Storage", "storage"), ("Net weight", "net_weight"),
        ]
        text = "; ".join(f"{name}: {row[key]}" for name, key in fields if row.get(key))
        return {"text": text, "facts": row,
                "source": row.get("source_file") or f"label_{sku}.jpg",
                "warning": "Read from the team-verified label record, not a safety or "
                           "batch-expiry guarantee."}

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
