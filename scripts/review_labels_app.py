"""Stage 2: human review of label photos, on top of the label store.

Run from the repo root with the shiokmart environment active:
    streamlit run scripts/review_labels_app.py --server.address 127.0.0.1 --server.port 8502

Album layout: a list of photos on the left (click one to jump), < and > to step
through them, and for the open photo one card per field (halal, expiry, ingredients,
storage, allergens). Each card shows the team's value, the OCR lines that support
it with the lowest word confidence, and three actions: Confirm, Correct, Unclear.
Each action appends one row to manual_checks. Nothing is edited or deleted.

Client data: photos and OCR text stay on this machine. Do not screenshot or share.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import streamlit as st

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(REPO))

import label_store  # noqa: E402
from shiokmart.config import settings  # noqa: E402

DEFAULT_THRESHOLD = 60
# Fields in card order, with the label-file keys behind them and the words that
# point at each field on the OCR text (evidence only, never the value itself).
FIELDS = {
    "halal": {"name": "Halal", "keys": ["halal_status"],
              "evidence": re.compile(r"halal|muis|jakim|certif", re.I)},
    "expiry": {"name": "Best before", "keys": ["best_before"],
               "evidence": re.compile(r"best before|expir|use by|\bexp\b", re.I)},
    "ingredients": {"name": "Ingredients", "keys": ["ingredients"],
                    "evidence": re.compile(r"ingredient", re.I)},
    "storage": {"name": "Storage", "keys": ["storage"],
                "evidence": re.compile(r"storage|store (in|at|below)|keep (in|cool|dry)|refrigerat|frozen", re.I)},
    "allergens": {"name": "Allergens", "keys": ["allergens_contains", "allergens_may_contain"],
                  "evidence": re.compile(r"allergen|contains|may contain", re.I)},
}
# A line that starts a new label section ends an ingredients block.
SECTION_START = re.compile(
    r"^\s*(allergen|may contain|contains|best before|batch|net weight|storage|store|"
    r"manufactured|distributed|barcode|country|halal|expir)", re.I)


def support_lines(field: str, lines: list[tuple[int, str, float | None]]) -> list[tuple[int, str, float | None]]:
    """OCR lines that back up a field's value. Ingredients run until the next section."""
    if field == "ingredients":
        out, inside = [], False
        for line in lines:
            if not inside and FIELDS["ingredients"]["evidence"].search(line[1]):
                inside = True
                out.append(line)
            elif inside:
                if SECTION_START.search(line[1]):
                    break
                out.append(line)
        return out
    return [line for line in lines if FIELDS[field]["evidence"].search(line[1])]


def lowest_conf(lines: list[tuple[int, str, float | None]]) -> float | None:
    values = [c for _, _, c in lines if c is not None]
    return min(values) if values else None


def evidence_text(support: list[tuple[int, str, float | None]], threshold: int) -> str:
    """The OCR lines behind a field, with their confidence, for the reviewer to read beside the check.
    A line below the threshold is marked, since a person should look at the photo for it."""
    if not support:
        return "_No OCR line supports this field. Look at the photo before confirming._"
    parts = []
    for number, text, conf in support[:3]:
        flag = " ⚠️" if conf is not None and conf < threshold else ""
        shown = f"{conf:.0f}" if conf is not None else "n/a"
        parts.append(f"line {number} `{text[:60]}` (conf {shown}){flag}")
    more = f" (+{len(support) - 3} more)" if len(support) > 3 else ""
    return "OCR: " + " · ".join(parts) + more


@st.cache_data(show_spinner=False)
def label_rows() -> dict[str, dict]:
    try:
        rows = json.loads(settings.label_checked_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {r["sku"]: r for r in rows if isinstance(r, dict) and r.get("sku")}


def load_photos(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT filename, file_hash, present, flag FROM manifest ORDER BY filename").fetchall()
    return [{"filename": f, "file_hash": h, "present": bool(p), "flag": fl,
             "sku": f.removeprefix("label_").removesuffix(".jpg")}
            for f, h, p, fl in rows]


def latest_ocr(conn, filename: str, digest: str):
    row = conn.execute(
        "SELECT id, low_conf_threshold, status FROM ocr_scans "
        "WHERE filename = ? AND file_hash = ? ORDER BY id DESC LIMIT 1",
        (filename, digest)).fetchone()
    if row is None:
        return None, DEFAULT_THRESHOLD, []
    scan_id, threshold, status = row
    lines = conn.execute(
        "SELECT line_no, text, min_conf FROM ocr_lines WHERE scan_id = ? ORDER BY line_no",
        (scan_id,)).fetchall()
    return status, threshold or DEFAULT_THRESHOLD, lines


def current_checks(conn, photo: dict) -> dict[str, dict]:
    """Latest check per field. A check made on an older photo is reported as 'stale'."""
    result = {}
    for field in label_store.CHECK_FIELDS:
        row = conn.execute(
            "SELECT verdict, corrected_value, reviewer, decided_at, file_hash FROM manual_checks "
            "WHERE sku = ? AND field = ? ORDER BY id DESC LIMIT 1",
            (photo["sku"], field)).fetchone()
        if row is None:
            continue
        if row[4] == photo["file_hash"]:
            result[field] = {"verdict": row[0], "corrected_value": row[1],
                             "reviewer": row[2], "decided_at": row[3]}
        else:
            result[field] = {"verdict": "stale", "reviewer": row[2], "decided_at": row[3]}
    return result


def photo_status(conn, photo: dict) -> str:
    """'done' when every field has a current confirm or correct; 'flag' when a person
    marked something unclear, the photo is flagged, or a check is stale; else 'todo'."""
    checks = current_checks(conn, photo)
    verdicts = [checks.get(f, {}).get("verdict") for f in label_store.CHECK_FIELDS]
    if photo["flag"] or any(v in ("unclear", "stale") for v in verdicts):
        return "flag"
    if all(v in ("confirmed", "corrected") for v in verdicts):
        return "done"
    return "todo"


MARKS = {"done": "✅", "flag": "⚠️", "todo": "⬜"}


def open_store():
    return label_store.connect(label_store.default_db_path())


def save_check(photo: dict, field: str, verdict: str, value: str | None, note: str = "") -> int:
    reviewer = st.session_state.get("reviewer", "").strip()
    if not reviewer:
        raise ValueError("Enter your name in the sidebar first.")
    conn = open_store()  # callbacks run after the page's own connection is closed
    try:
        label_store._touch_image(conn, photo["filename"], photo["file_hash"])
        conn.commit()
        return label_store.record_manual_check(
            conn, sku=photo["sku"], filename=photo["filename"], file_hash=photo["file_hash"],
            field=field, verdict=verdict, reviewer=reviewer, corrected_value=value or None, note=note)
    finally:
        conn.close()


def act(photo: dict, field: str, verdict: str, value: str | None = None) -> None:
    """Button handler: save one check and show the result on the next run."""
    try:
        check_id = save_check(photo, field, verdict, value)
        st.session_state["flash"] = (
            "success", f"Saved check {check_id}: {FIELDS[field]['name']} {verdict}.")
        st.session_state.pop(f"editing_{field}", None)
    except ValueError as exc:
        st.session_state["flash"] = ("error", f"Not saved: {exc}")


def move(step: int, shown_skus: list[str]) -> None:
    if not shown_skus:
        return
    current = st.session_state.get("sku")
    i = shown_skus.index(current) if current in shown_skus else 0
    st.session_state["sku"] = shown_skus[max(0, min(len(shown_skus) - 1, i + step))]


def next_to_check(photos: list[dict]) -> None:
    """Jump to the first photo after the current one that still needs a check."""
    conn = open_store()
    try:
        _next_to_check(conn, photos)
    finally:
        conn.close()


def _next_to_check(conn, photos: list[dict]) -> None:
    order = [p["sku"] for p in photos]
    current = st.session_state.get("sku")
    start = order.index(current) + 1 if current in order else 0
    for p in photos[start:] + photos[:start]:
        if photo_status(conn, p) != "done":
            st.session_state["sku"] = p["sku"]
            return


def render_field(photo: dict, field: str, record: dict, lines, threshold: int,
                 checks: dict) -> None:
    spec = FIELDS[field]
    value = " / ".join(str(record.get(k)) for k in spec["keys"] if record.get(k)) or "not stated"
    with st.container(border=True):
        head, badge = st.columns([3, 2])
        head.markdown(f"**{spec['name']}**: {value}")
        check = checks.get(field)
        if check is None:
            status = "⬜ no check yet"
        elif check["verdict"] == "stale":
            status = "⚠️ checked on an older photo"
        else:
            extra = f" → {check['corrected_value']}" if check["verdict"] == "corrected" else ""
            status = (f"{MARKS['done'] if check['verdict'] != 'unclear' else MARKS['flag']} "
                      f"{check['verdict']}{extra} by {check['reviewer']} ({check['decided_at'][:10]})")
        # The supporting OCR text sits on the same row as the check, so a reviewer sees both at once.
        support = support_lines(field, lines)
        badge.markdown(f"{status}  \n{evidence_text(support, threshold)}")

        cols = st.columns(3)
        cols[0].button("✅ Confirm", key=f"confirm-{field}", on_click=act,
                       args=(photo, field, "confirmed"), width="stretch")
        if cols[1].button("✏️ Correct", key=f"open-{field}", width="stretch"):
            st.session_state[f"editing_{field}"] = True
        cols[2].button("⚠️ Unclear", key=f"unclear-{field}", width="stretch",
                       on_click=act, args=(photo, field, "unclear"))
        if st.session_state.get(f"editing_{field}"):
            new_value = st.text_input("Corrected value", value=value if value != "not stated" else "",
                                      key=f"value-{field}")
            st.button("Save correction", key=f"save-{field}", on_click=act,
                      args=(photo, field, "corrected", new_value))


def main() -> None:
    st.set_page_config(page_title="Label review", layout="wide")
    st.title("Label review (stage 2)")
    st.caption("Local review tool. Client data: do not screenshot or share.")

    db_path = label_store.default_db_path()
    if not db_path.exists():
        st.error(f"Label store not found at {db_path}. Run scripts/stage1/run.py first.")
        return
    conn = label_store.connect(db_path)
    photos = load_photos(conn)
    labels = label_rows()
    statuses = {p["sku"]: photo_status(conn, p) for p in photos}

    if flash := st.session_state.pop("flash", None):
        getattr(st, flash[0])(flash[1])

    with st.sidebar:
        st.text_input("Reviewer name (required)", key="reviewer")
        view = st.radio("Show", ["All", "Needs a check", "Flagged"], horizontal=True)
        shown = [p for p in photos
                 if view == "All"
                 or (view == "Needs a check" and statuses[p["sku"]] != "done")
                 or (view == "Flagged" and statuses[p["sku"]] == "flag")]
        done = sum(1 for s in statuses.values() if s == "done")
        st.progress(done / max(1, len(photos)), text=f"{done} of {len(photos)} photos complete")
        st.caption(f"✅ complete  ⚠️ needs attention  ⬜ to do")
        with st.container(height=520):
            for p in shown:
                if st.button(f"{MARKS[statuses[p['sku']]]} {p['sku']}", key=f"jump-{p['sku']}",
                             width="stretch"):
                    st.session_state["sku"] = p["sku"]

    if not shown:
        st.success("Nothing in this view.")
        conn.close()
        return
    shown_skus = [p["sku"] for p in shown]
    if st.session_state.get("sku") not in shown_skus:
        st.session_state["sku"] = shown_skus[0]
    photo = next(p for p in shown if p["sku"] == st.session_state["sku"])
    position = shown_skus.index(photo["sku"])

    nav = st.columns([1, 1, 1, 3])
    nav[0].button("◀ Previous", disabled=position == 0, key="prev",
                  on_click=move, args=(-1, shown_skus), width="stretch")
    nav[1].button("Next ▶", disabled=position == len(shown_skus) - 1, key="next",
                  on_click=move, args=(1, shown_skus), width="stretch")
    nav[2].button("Next to check", key="next-todo", width="stretch",
                  on_click=next_to_check, args=(photos,))
    nav[3].write(f"**{photo['sku']}**  ({position + 1} of {len(shown_skus)} in this view)")

    if not photo["present"]:
        st.warning("This photo is no longer in data/. Checks on it cannot be made.")
        conn.close()
        return
    photo_path = settings.image_dir / photo["filename"]
    if hashlib.sha256(photo_path.read_bytes()).hexdigest() != photo["file_hash"]:
        st.error("The photo on disk has changed since the last stage 1 run. Rerun stage 1 before checking.")
        conn.close()
        return

    left, right = st.columns([1, 1])
    with left:
        st.image(str(photo_path), caption=photo["filename"], width="stretch")
        if photo["flag"]:
            st.warning(f"Flag from stage 1: {photo['flag']}")
    with right:
        status, threshold, lines = latest_ocr(conn, photo["filename"], photo["file_hash"])
        st.markdown(f"**OCR lines** (scan {status or 'missing'}; words under {threshold} confidence marked)")
        for line_no, text, min_conf in lines:
            low = min_conf is not None and min_conf < threshold
            st.markdown(f"{'⚠️ ' if low else ''}`{line_no:>2}` {text}")
        if not lines:
            st.write("No OCR lines stored for this photo.")

    st.subheader("Fields")
    checks = current_checks(conn, photo)
    record = labels.get(photo["sku"], {})
    for field in label_store.CHECK_FIELDS:
        render_field(photo, field, record, lines, threshold, checks)
    conn.close()


if __name__ == "__main__":
    main()
