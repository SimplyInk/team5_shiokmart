"""Module: scripts/monitoring/export_client_lists.py

Generate the four founder/CFO reconciliation lists requested by Jason Ho (F10 & B12):
1. Order-vs-refund status mismatches (REFUNDED / PARTIAL_REFUND with REJECTED / PENDING refunds).
2. Refunds exceeding the order total (applying the shipping-fee rule: shipping allowed only on fault).
3. SMX- / SM- duplicate twin SKUs with both prices.
4. Label-vs-review allergen conflicts (e.g. reviews claiming prawn/shellfish not on verified labels).

Usage:
    python -m scripts.monitoring.export_client_lists
"""

from __future__ import annotations

import argparse
from decimal import Decimal
import json
from pathlib import Path
import re
from typing import Any


from shiokmart.config import settings
from shiokmart.verified_facts import SHELLFISH_TERMS


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SQL = ROOT / "data" / "sql" / "shiokmart_commerce.sql"
DEFAULT_REVIEWS = settings.reviews_file
DEFAULT_LABELS = ROOT / "outputs" / "label_checked.json"
DEFAULT_OUT_DIR = ROOT / "outputs"


def _split_sql_tuples(values_block: str) -> list[tuple[Any, ...]]:
    """Parse MySQL VALUES (...), (...); rows safely, respecting single-quoted strings."""
    rows: list[tuple[Any, ...]] = []
    i, n = 0, len(values_block)
    while i < n:
        if values_block[i] != "(":
            i += 1
            continue
        i += 1
        fields: list[Any] = []
        while i < n:
            while i < n and values_block[i] in " \t\r\n,":
                i += 1
            if i >= n or values_block[i] == ")":
                i += 1
                break
            if values_block[i] == "'":
                i += 1
                chars: list[str] = []
                while i < n:
                    ch = values_block[i]
                    if ch == "\\" and i + 1 < n:
                        chars.append(values_block[i + 1])
                        i += 2
                    elif ch == "'" and i + 1 < n and values_block[i + 1] == "'":
                        chars.append("'")
                        i += 2
                    elif ch == "'":
                        i += 1
                        break
                    else:
                        chars.append(ch)
                        i += 1
                fields.append("".join(chars))
            else:
                start = i
                while i < n and values_block[i] not in ",)":
                    i += 1
                raw = values_block[start:i].strip()
                if raw.upper() == "NULL":
                    fields.append(None)
                elif re.fullmatch(r"-?\d+", raw):
                    fields.append(int(raw))
                else:
                    try:
                        fields.append(Decimal(raw))
                    except Exception:
                        fields.append(raw)
            while i < n and values_block[i] in " \t\r\n":
                i += 1
            if i < n and values_block[i] == ",":
                i += 1
            elif i < n and values_block[i] == ")":
                i += 1
                break
        rows.append(tuple(fields))
    return rows


def parse_commerce_sql(sql_path: Path) -> dict[str, list[tuple[Any, ...]]]:
    """Extract catalog, orders, and refunds rows from the SQL dump."""
    text = sql_path.read_text(encoding="utf-8")
    tables: dict[str, list[tuple[Any, ...]]] = {"catalog": [], "orders": [], "refunds": []}
    pattern = re.compile(
        r"INSERT INTO `(catalog|orders|refunds)` \([^)]+\) VALUES\s*(.*?);",
        re.S,
    )
    for match in pattern.finditer(text):
        table_name, block = match.group(1), match.group(2)
        tables[table_name].extend(_split_sql_tuples(block))
    return tables


def _money(val: Any) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"))


def _norm_name(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())


def build_client_lists(
    catalog_rows: list[dict[str, Any]],
    order_rows: list[dict[str, Any]],
    refund_rows: list[dict[str, Any]],
    review_rows: list[dict[str, Any]],
    label_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build the 4 reconciliation lists for Jason Ho & the CFO."""
    orders_by_id = {int(o["order_id"]): o for o in order_rows}
    refunds_by_order: dict[int, list[dict[str, Any]]] = {}
    for r in refund_rows:
        refunds_by_order.setdefault(int(r["order_id"]), []).append(r)

    # 1. Order-vs-refund mismatches (REFUNDED / PARTIAL_REFUND with REJECTED / PENDING refund)
    mismatches: list[dict[str, Any]] = []
    for order_id, order in sorted(orders_by_id.items()):
        if order["status"] not in {"REFUND", "REFUNDED", "PARTIAL_REFUND"}:
            continue
        for r in refunds_by_order.get(order_id, []):
            if r["status"] in {"REJECTED", "PENDING"}:
                mismatches.append({
                    "order_id": order_id,
                    "order_status": order["status"],
                    "order_total_sgd": f"{_money(order['order_total']):.2f}",
                    "refund_id": int(r["refund_id"]),
                    "refund_status": r["status"],
                    "refund_amount_sgd": f"{_money(r['refund_amount']):.2f}",
                    "refund_date": str(r["refund_date"]),
                })

    # 2. Refunds exceeding order total (B12 shipping rule)
    over_refunds: list[dict[str, Any]] = []
    for order_id, rlist in sorted(refunds_by_order.items()):
        order = orders_by_id.get(order_id)
        if not order:
            continue
        order_total = _money(order["order_total"])
        shipping_fee = _money(order.get("shipping_fee") or 0)
        recorded_total = sum((_money(r["refund_amount"]) for r in rlist), Decimal("0.00"))
        if recorded_total > order_total:
            exceeds_with_shipping = recorded_total > (order_total + shipping_fee)
            over_refunds.append({
                "order_id": order_id,
                "order_total_sgd": f"{order_total:.2f}",
                "shipping_fee_sgd": f"{shipping_fee:.2f}",
                "max_with_shipping_sgd": f"{(order_total + shipping_fee):.2f}",
                "recorded_refund_total_sgd": f"{recorded_total:.2f}",
                "exceeds_even_with_shipping": exceeds_with_shipping,
                "refunds": [
                    {
                        "refund_id": int(r["refund_id"]),
                        "status": r["status"],
                        "amount_sgd": f"{_money(r['refund_amount']):.2f}",
                        "reason": r.get("reason", ""),
                    }
                    for r in rlist
                ],
            })

    # 3. SMX- / SM- twin SKUs with both prices
    sm_by_name: dict[str, dict[str, Any]] = {}
    for row in catalog_rows:
        if str(row["sku"]).upper().startswith("SM-"):
            sm_by_name[_norm_name(row["product_name"])] = row
    twins: list[dict[str, Any]] = []
    for row in sorted(catalog_rows, key=lambda x: str(x["sku"])):
        sku = str(row["sku"]).upper()
        if not sku.startswith("SMX-"):
            continue
        twin = sm_by_name.get(_norm_name(row["product_name"]))
        if twin:
            sm_price = _money(twin["unit_price"])
            smx_price = _money(row["unit_price"])
            twins.append({
                "smx_sku": sku,
                "smx_price_sgd": f"{smx_price:.2f}",
                "sm_sku": str(twin["sku"]).upper(),
                "sm_price_sgd": f"{sm_price:.2f}",
                "price_diff_sgd": f"{(sm_price - smx_price):.2f}",
                "product_name": twin["product_name"],
            })

    # 4. Label-vs-review conflicts (shellfish/prawn review claims not on verified label)
    labels_by_sku = {str(r["sku"]).upper(): r for r in label_rows if r.get("sku")}
    smx_to_sm = {t["smx_sku"]: t["sm_sku"] for t in twins}
    label_conflicts: list[dict[str, Any]] = []
    for rev in review_rows:
        sku = str(rev.get("sku", "")).upper()
        text = str(rev.get("review") or rev.get("text") or rev.get("review_text") or "")
        if not sku or not SHELLFISH_TERMS.search(text):
            continue
        canonical_sku = smx_to_sm.get(sku, sku)
        lbl = labels_by_sku.get(canonical_sku)
        if not lbl:
            continue
        label_text = " ".join([
            str(lbl.get("ingredients") or ""),
            str(lbl.get("allergens_contains") or lbl.get("allergens") or ""),
            str(lbl.get("allergens_may_contain") or ""),
        ])
        if not SHELLFISH_TERMS.search(label_text):
            label_conflicts.append({
                "sku": sku,
                "canonical_sku": canonical_sku,
                "review_id": rev.get("review_id"),
                "stars": rev.get("stars") if rev.get("stars") is not None else rev.get("rating"),
                "review_excerpt": text[:200],
                "label_photo": lbl.get("source_file") or lbl.get("photo_file") or f"label_{canonical_sku}.jpg",
            })

    return {
        "order_vs_refund_mismatches": mismatches,
        "refunds_exceeding_order_total": over_refunds,
        "smx_twin_prices": twins,
        "label_vs_review_conflicts": label_conflicts,
    }


def _load_inputs(sql_path: Path, reviews_path: Path, labels_path: Path) -> dict[str, Any]:
    for required in (sql_path, reviews_path, labels_path):
        if not required.exists():
            raise FileNotFoundError(f"Required source file not found: {required}")
    raw_sql = parse_commerce_sql(sql_path)
    catalog_rows = [
        {"sku": r[0], "product_name": r[1], "brand": r[2], "unit_price": r[3], "storage_type": r[5]}
        for r in raw_sql["catalog"]
    ]
    order_rows = [
        {"order_id": r[0], "order_date": r[1], "order_total": r[4], "shipping_fee": r[5], "channel": r[6], "status": r[7]}
        for r in raw_sql["orders"]
    ]
    refund_rows = [
        {"refund_id": r[0], "order_id": r[1], "refund_date": r[2], "refund_amount": r[3], "reason": r[4], "status": r[5]}
        for r in raw_sql["refunds"]
    ]
    review_rows = [
        json.loads(line)
        for line in reviews_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    loaded = json.loads(labels_path.read_text(encoding="utf-8"))
    label_rows = loaded if isinstance(loaded, list) else loaded.get("labels", [])
    return build_client_lists(catalog_rows, order_rows, refund_rows, review_rows, label_rows)


def render_markdown(data: dict[str, Any]) -> str:
    """Format the 4 lists as a concise Markdown summary for Jason Ho & the CFO."""
    lines = [
        "# ShiokMart Founder & CFO Reconciliation Lists (F10 / B12)",
        "",
        f"1. **Order-vs-Refund Mismatches:** {len(data['order_vs_refund_mismatches'])} rows",
        f"2. **Refunds Exceeding Order Total:** {len(data['refunds_exceeding_order_total'])} orders",
        f"3. **SMX- / SM- Twin Prices:** {len(data['smx_twin_prices'])} pairs",
        f"4. **Label-vs-Review Conflicts:** {len(data['label_vs_review_conflicts'])} reviews",
        "",
        "## 2. Refunds Exceeding Order Total (with B12 Shipping Rule)",
    ]
    for item in data["refunds_exceeding_order_total"]:
        lines.append(
            f"- Order `{item['order_id']}`: order SGD {item['order_total_sgd']}, "
            f"shipping SGD {item['shipping_fee_sgd']}, recorded refunds SGD {item['recorded_refund_total_sgd']} "
            f"(exceeds_even_with_shipping={item['exceeds_even_with_shipping']})"
        )
    lines.append("")
    lines.append("## 3. SMX- / SM- Twin Prices")
    for t in data["smx_twin_prices"]:
        lines.append(
            f"- `{t['smx_sku']}` (SGD {t['smx_price_sgd']}) -> `{t['sm_sku']}` "
            f"(SGD {t['sm_price_sgd']}, diff SGD {t['price_diff_sgd']}) — {t['product_name']}"
        )
    lines.append("")
    lines.append("## 4. Label-vs-Review Conflicts")
    for c in data["label_vs_review_conflicts"]:
        lines.append(
            f"- `{c['sku']}` review `{c['review_id']}` vs `{c['label_photo']}`: {c['review_excerpt']}"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Export founder & CFO reconciliation lists (F10).")
    parser.add_argument("--sql", type=Path, default=DEFAULT_SQL)
    parser.add_argument("--reviews", type=Path, default=DEFAULT_REVIEWS)
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    data = _load_inputs(args.sql, args.reviews, args.labels)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "client_lists.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    (args.out_dir / "client_lists.md").write_text(render_markdown(data), encoding="utf-8")
    print(
        f"Exported F10 lists: mismatches={len(data['order_vs_refund_mismatches'])}, "
        f"over_refunds={len(data['refunds_exceeding_order_total'])}, "
        f"twins={len(data['smx_twin_prices'])}, "
        f"label_conflicts={len(data['label_vs_review_conflicts'])}"
    )


if __name__ == "__main__":
    main()
