# PR 2 Specification: 3PL Warehouse Stock Reader & Enquiry Tool

**Branch:** `feature/stock-reader-tool`  
**Target Base:** `origin/main`  
**Scope:** `shiokmart/config.py`, `shiokmart/data.py`, `shiokmart/tools.py`, `shiokmart/backend.py`, `shiokmart/app.py`, `tests/test_sources_and_tools.py`, `tests/golden_cases.json`

---

## 1. Product Requirements Document (PRD)

### Problem Statement
Customers and staff ask about current warehouse inventory (`QOH`), storage locations, and nearest batch expiry dates from the 3PL snapshot (`data/tabular/3pl_stock_on_hand.xlsx`). The source spreadsheet uses row 3 for headers, records unit weights in **kg** (while `shiokmart.catalog` uses **grams**), uses `DD/MM/YYYY` expiry dates, and embeds critical quality-control remarks (`QC hold`, `damaged`, `short-dated`).

### User Stories & Acceptance Criteria
1. **As a Customer Support Staff member**, I want to query stock levels for a SKU with exact kg-to-g conversion and hold flags so I never promise inventory that is under QC hold.
   - **Given** `SM-1026` has `Unit Wt (kg) = 0.22` and `Remarks = "QC hold 12 units"`, **When** queried for stock, **Then** weight converts to `220 g`, outcome is `undetermined`, and `QC hold noted` is surfaced.
   - **Given** a product's 3PL unit weight differs from `catalog.net_weight_g`, **When** `stock_fact()` runs, **Then** an explicit weight conflict notice is included.
2. **As a Customer**, I want a clear message when no 3PL snapshot record exists for a SKU, citing `3pl_stock_on_hand.xlsx`, instead of guessing availability.

---

## 2. Technical Specification

- **`shiokmart/config.py`**: `stock_file` defaulting to `data/tabular/3pl_stock_on_hand.xlsx` via `STOCK_XLSX`.
- **`shiokmart/data.py`**:
  - `LocalSources._read_xlsx_rows(path)`: Zero-dependency OOXML reader (`zipfile` + `xml.etree.ElementTree`) starting at header row 3; validates required columns.
  - `LocalSources.all_stock()`: Normalizes SKUs, enforces uniqueness, converts `Unit Wt (kg)` $\rightarrow$ `unit_weight_g`, parses `%d/%m/%Y` expiry to ISO `YYYY-MM-DD`, sets `has_qc_hold`, `has_damaged`, `is_short_dated`, `is_bundle`.
  - `LocalSources.stock(sku)`: Validates SKU regex and formats structured audit snapshot with source citation.
- **`shiokmart/tools.py`**:
  - `EnquiryTools.stock_fact(row)`: Compares 3PL weight vs catalog `net_weight_g`, checks legacy `SMX-` twin stock, returns `undetermined` on QC hold/damage.
  - `product_enquiry_tool`: Dispatches `topic == "stock"` to `stock_fact(row)`.
- **`shiokmart/backend.py`**: Adds `"stock"` to `LABEL_TOPICS`, `product_query` stop words, and `followup` route regex.
- **`shiokmart/app.py`**: Updates `friendly_source_label()` to format `Warehouse stock record (SKU ...)`.

---

## 3. TDD Traceability Matrix

| Requirement | Test File & Case | Type |
| :--- | :--- | :--- |
| XLSX parsing, kg$\rightarrow$g, ISO expiry, QC hold | `tests/test_sources_and_tools.py::test_stock_lookup_unit_conversion_and_hold_flags` | Unit |
| Missing 3PL SKU graceful handling | `tests/test_sources_and_tools.py::test_stock_lookup_unit_conversion_and_hold_flags` | Unit |
| End-to-end QC hold trap | `tests/golden_cases.json` (`T024`) | Golden E2E |
| End-to-end missing stock record | `tests/golden_cases.json` (`T025`) | Golden E2E |

