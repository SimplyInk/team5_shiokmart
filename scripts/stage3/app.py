"""Stage 3 review page: photo list on the left, one photo at a time, five columns (Field, OCR, VLM, AI analysis, Human).

Run from the repository root (binds to this machine only):
    streamlit run scripts/stage3/app.py --server.address 127.0.0.1

Spec: docs/data/etl/stage3-spec.md. Reads the label store; writes only manual_checks (append-only).
Client photos and OCR text stay on this screen: nothing is logged, published or committed.
"""

from __future__ import annotations

import html
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "stage1"))
sys.path.insert(0, str(HERE.parent / "stage2"))
import label_store  # noqa: E402
import decide as D  # noqa: E402
import rules as R  # noqa: E402
from photo_dirs import photo_dirs  # noqa: E402

REPO = HERE.parent.parent
PHOTOS = photo_dirs()

LABELS = {"halal": "Halal", "allergens_contains": "Allergens: contains",
          "allergens_may_contain": "Allergens: may contain", "ingredients": "Ingredients",
          "best_before": "Best before", "storage": "Storage", "product_name": "Product name",
          "net_weight": "Net weight", "batch": "Batch", "sku": "SKU"}
# What to type in the Human cell, shown under each field name.
HINTS = {"halal": "What the label says about halal: MUIS mark, NON HALAL, NOT CERTIFIED HALAL, or nothing",
         "allergens_contains": "Allergens under 'Contains', comma-separated; 'none' if the label says none. "
                               "Answer with the 'May contain' row below, always together",
         "allergens_may_contain": "Allergens under 'May contain', comma-separated; blank if there is no such line. "
                                  "Answer with the 'Contains' row above, always together",
         "ingredients": "The ingredients list as printed",
         "best_before": "The date as printed (for example 04 Jul 2027 or 08/2026)",
         "storage": "Ambient, chilled or frozen, from the storage line",
         "product_name": "The product name as printed",
         "net_weight": "The net weight as printed (for example 100g)",
         "batch": "The batch code as printed",
         "sku": "The SKU as printed on the label (SM-NNNN)"}
# Plain words for the AI status (no colour or emoji: the status is read, not scanned).
STATUS_LABEL = {"pass": "Passed", "ai_read": "Machine read", "conflict": "Conflict", "expired": "Expired",
                "ambiguous": "Ambiguous", "missing": "Missing", "low_conf": "Low confidence"}
STATE_WORD = {"pass": "no decision needed", "decided": "decided", "open": "open"}
COLUMNS = [1.5, 2.2, 1.8, 2.3, 3.0]  # Field, OCR, VLM, AI analysis, Human
HEADERS = ["Field", "OCR", "VLM", "AI analysis", "Human"]
CONF_MIN = 60  # words under this are marked in the OCR column (the stage 2 threshold)
# Statuses that need a person's attention while the field is open (added 11 Nov 2026).
ATTENTION_STATUSES = {"conflict", "ambiguous", "expired", "low_conf", "missing", "ai_read"}


def needs_attention(fd: dict) -> bool:
    """True when the field is open and the readings or the word checks say a person must look."""
    if fd["state"] != "open":
        return False
    info = fd.get("suggestion_info") or {}
    return fd["status"] in ATTENTION_STATUSES or bool(info.get("missing"))


def mark_diff(text: str | None, words) -> str:
    """The text, escaped, with each word in 'words' highlighted (whole words only, any case)."""
    out = html.escape(text or "—")
    for w in sorted({w for w in words if w}, key=len, reverse=True):
        pattern = r"(?i)(?<![A-Za-z0-9])" + re.escape(html.escape(w)) + r"(?![A-Za-z0-9])"
        out = re.sub(pattern, lambda m: f"<mark class='diff'>{m.group(0)}</mark>", out)
    return out


def human_placeholder(fd: dict) -> str:
    """What the Human cell holds and what an empty cell will record (11 Nov 2026: empty = unclear)."""
    if fd["state"] == "pass":
        return "passed: nothing to decide"
    info = fd.get("suggestion_info") or {}
    if fd.get("suggestion") and info.get("note"):
        return f"{info['note']}. Pre-filled: keep, edit, or clear"
    if fd.get("suggestion") and info.get("missing"):
        return f"readings differ on: {', '.join(info['missing'])}. Check the photo before saving"
    if fd.get("suggestion"):
        return "pre-filled from the readings. Keep, edit, or clear (clear = unclear)"
    return "type the value. Empty = unclear"


def to_local(iso: str | None) -> str:
    """A stored UTC timestamp shown in local time (DISPLAY_TZ, default Asia/Singapore), without seconds.
    Decisions are stored in UTC (scripts/label_store.py _now), so every page conversion goes through here."""
    if not iso:
        return "—"
    from zoneinfo import ZoneInfo
    name = os.getenv("DISPLAY_TZ", "Asia/Singapore")
    labels = {"Asia/Singapore": "SGT"}  # short labels; other zones show their IANA name
    try:
        local = datetime.fromisoformat(iso).astimezone(ZoneInfo(name))
    except ValueError:
        return iso[:16].replace("T", " ")
    return f"{local:%Y-%m-%d %H:%M} {labels.get(name, name)}"


def _past_text(h: dict) -> str:
    """One earlier decision: the value (or 'unclear'), who, and when."""
    value = "unclear" if h["verdict"] == "unclear" else (h["corrected_value"] or "—")
    when = to_local(h["decided_at"])
    return f"“{value}” ({h['reviewer']}, {when})"


def status_label(fd: dict) -> str:
    """'Agrees' for a clean reading that still needs a person; otherwise the plain status word."""
    if fd["status"] == "unchecked":
        return "Agrees, needs check" if fd.get("clean") else "Needs check"
    return STATUS_LABEL.get(fd["status"], fd["status"])


def _block_rows(fd: dict, view: dict) -> list[dict]:
    """The evidence line, and for ingredients the lines that follow it up to the next label. The list
    often sits on the line after its 'INGREDIENTS:' header."""
    rows = view.get("line_rows", {})
    lid = fd.get("evidence_line_id")
    if lid is None or lid not in rows:
        return []
    keys = list(rows)
    out = [rows[lid]]
    if fd["field"] == "ingredients":
        for k in keys[keys.index(lid) + 1:]:
            if R.SECTION_RE.search(rows[k]["text"]):
                break
            out.append(rows[k])
    return out


def _line_html(row: dict) -> tuple[str, int]:
    parts, below = [], 0
    for word, conf in row["words"]:
        if conf is not None and conf < CONF_MIN:
            below += 1
            parts.append(f"<span class='lowword' title='confidence {conf:.0f}'>{html.escape(word)}</span>")
        else:
            parts.append(html.escape(word))
    text = " ".join(parts) if row["words"] else html.escape(row["text"])
    return text, below


def ocr_cell(fd: dict, view: dict) -> str:
    """The OCR column: the evidence line (and, for ingredients, the list lines under it). Words under
    CONF_MIN are highlighted and show their exact confidence on hover. Statistics sit underneath."""
    blocks = _block_rows(fd, view)
    if not blocks:
        return f"<span class='tbl-cell'>{html.escape(fd['ocr_value'] or '—')}</span>"
    html_lines, below, total = [], 0, 0
    for row in blocks:
        text, b = _line_html(row)
        html_lines.append(text)
        below += b
        total += len(row["words"])
    lowest = min((r["min"] for r in blocks if r["min"] is not None), default=None)
    means = [r["mean"] for r in blocks if r["mean"] is not None]
    mean = sum(means) / len(means) if means else None
    stats = f"lowest {_fmt(lowest)} · mean {_fmt(mean)} · {below} of {total} words under {CONF_MIN}"
    words = [(w, c) for r in blocks for w, c in r["words"] if c is not None]
    under60 = [f"{w} ({c:.0f})" for w, c in words if c < 60]
    under80 = [f"{w} ({c:.0f})" for w, c in words if 60 <= c < 80]
    lines = [f"<span class='tbl-small'>{html.escape(stats)}</span>"]
    if under60:
        lines.append(f"<span class='tbl-small'><b>under 60:</b> {html.escape(', '.join(under60))}</span>")
    if under80:
        lines.append(f"<span class='tbl-small'><b>60 to 79:</b> {html.escape(', '.join(under80))}</span>")
    if not under60 and not under80:
        lines.append("<span class='tbl-small'>every word is 80 or more</span>")
    return (f"<span class='tbl-cell'>{'<br>'.join(html_lines)}</span><br>" + "<br>".join(lines))


# Table look: thin borders, a header band, and a row that changes colour on mouse-over.
# Streamlit gives each keyed container the class st-key-<key>, so rows are keyed row-<field>.
# Colours are translucent, so one set works on Streamlit's light and dark themes (which follow the OS
# setting or the app's own theme). Text colour is left to the theme; nothing here sets a text colour
# except a dimmer opacity for secondary lines.
CSS = """
<style>
/* Streamlit's top bar is fixed and about 3.75rem tall; keep the navigation row below it. */
.block-container { padding-top: 4.25rem; }
[class*="st-key-tbl-"] {
  border: 1px solid rgba(127, 127, 127, 0.35); border-top: none; padding: 6px 10px;
  align-items: center; transition: background-color 0.12s ease;
}
[class*="st-key-tbl-hdr"] {
  border: 1px solid rgba(127, 127, 127, 0.35); background: rgba(127, 127, 127, 0.18);
  font-weight: 600; font-size: 0.9rem; border-radius: 6px 6px 0 0;
}
[class*="st-key-tbl-row-"]:hover { background-color: rgba(47, 129, 247, 0.22); }
[class*="st-key-tbl-row-"]:last-of-type { border-radius: 0 0 6px 6px; }
.fileban { border-left: 6px solid #2f81f7; background: rgba(47, 129, 247, 0.16);
  border-radius: 6px; padding: 4px 12px; }
.fileban-name { font-size: 1.25rem; font-weight: 700; font-family: monospace; }
.fileban-meta { font-size: 0.9rem; opacity: 0.8; }
.tbl-small { font-size: 0.85rem; opacity: 0.75; }
.tbl-cell  { font-size: 0.92rem; overflow-wrap: anywhere; }
.lowword { background: rgba(245, 158, 11, 0.35); border-radius: 3px; padding: 0 2px; cursor: help; }
/* Rows that need a person: a left bar and a tint, so they stand out from the rest. */
[class*="st-key-tbl-attn-"] { border-left: 5px solid #d97706 !important; background: rgba(245, 158, 11, 0.10); }
mark.diff { background: rgba(245, 158, 11, 0.45); border-radius: 3px; padding: 0 2px; }
.attn-tag { font-size: 0.8rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.03em; }
</style>
"""


def store():
    """A fresh connection for each page run. SQLite connections must not be cached across
    Streamlit's worker threads, so the run opens one and closes it at the end."""
    return label_store.connect(label_store.default_db_path())


def photo_list(conn, only_open: bool) -> list[dict]:
    """Every photo on disk that has analysis; with only_open, those with an open field."""
    return D.photo_views(conn, PHOTOS, only_open=only_open)


def sidebar(views_all: list[dict], views_shown: list[dict]) -> str | None:
    with st.sidebar:
        st.header("Label review")
        st.text_input("Reviewer (required before saving)", key="reviewer")
        st.radio("Show", SHOW_OPTIONS, key="show", horizontal=True,
                 on_change=lambda: st.session_state.pop("sel", None))  # a new filter starts from the top
        total = len(views_all)
        open_n = sum(1 for v in views_all if v["open_count"] > 0)
        st.caption(f"{open_n} of {total} photos still have open fields")
        if not views_shown:
            st.success("Nothing to show with this filter.")
            return None
        labels = {}
        for v in views_shown:
            mark = "●" if v["open_count"] else "✓"
            labels[v["filename"]] = f"{mark} {v['filename']}  ·  {v['open_count']} open"
        names = list(labels)
        sel = st.session_state.get("sel")
        pos = st.session_state.pop("after_save_pos", None)  # where the saved photo sat in the list
        if sel == DONE:
            return None  # every photo in this filter is reviewed; stays blank until the filter changes
        if sel not in names:
            if pos is not None:
                if pos >= len(names):  # nothing after the saved photo: the list is finished
                    st.session_state["sel"] = DONE
                    return None
                st.session_state["sel"] = names[pos]  # the next open photo takes its place
            else:
                st.session_state["sel"] = names[0]
        return st.radio("Photos", names, format_func=lambda n: labels[n],
                        key="sel", label_visibility="collapsed")


SHOW_OPTIONS = ["Open fields", "Decided", "All photos"]
DONE = "__done__"  # selection value once the list has been worked through


def shown_views(views_all: list[dict], choice: str) -> list[dict]:
    """Open: photos with at least one field still to decide (this includes partly decided photos).
    Decided: photos with every field decided (or passed), so an earlier review can be looked at again.
    All: every photo."""
    if choice == "Open fields":
        return [v for v in views_all if v["open_count"] > 0]
    if choice == "Decided":
        return [v for v in views_all if v["open_count"] == 0
                and any(f["state"] == "decided" for f in v["fields"].values())]
    return views_all


def advance_after_save(views_all: list[dict], views_shown: list[dict]) -> None:
    """After a save that finished a photo, select the next open photo below it (any filter). Stays on the
    photo while it still has an open field. Added 11 Nov 2026: the old move only ran when the photo left
    the 'Open fields' list, so in 'All photos' the page did not move."""
    saved = st.session_state.pop("advance_from", None)
    if not saved:
        return
    names_all = [v["filename"] for v in views_all]
    if saved not in names_all:
        return
    current = views_all[names_all.index(saved)]
    if current["open_count"]:
        return  # still open: the reviewer stays on this photo
    # In 'Decided' the next decided photo in the list; in the other views the next open one.
    if st.session_state.get("show", SHOW_OPTIONS[0]) == "Decided":
        pool = {v["filename"] for v in views_shown}
    else:
        pool = {v["filename"] for v in views_shown if v["open_count"] > 0}
    after = [n for n in names_all[names_all.index(saved) + 1:] if n in pool]
    if after:
        st.session_state["sel"] = after[0]


def select(name: str) -> None:
    """Button callback: runs before the sidebar radio is drawn, so the key may be set here."""
    st.session_state["sel"] = name


def table_header():
    with st.container(key="tbl-hdr"):
        cols = st.columns(COLUMNS)
        for col, title in zip(cols, HEADERS):
            col.markdown(f"**{title}**")


def _fmt(v) -> str:
    if v is None or v == "":
        return "—"
    if isinstance(v, float):
        return f"{v:.1f}"
    return str(v)


def render_metadata(view: dict) -> None:
    """What the OCR and VLM scans recorded about this photo. Shown to help the review; these are
    readings, not checks, and the verified flag is not a human check (see stage 3 spec)."""
    o, v = view.get("ocr_meta"), view.get("vlm_meta")
    if o:
        below = o.get("words_below_threshold")
        total = o.get("word_count")
        st.markdown(
            f"**OCR** · {o['engine']} psm {_fmt(o.get('psm'))} · lang {_fmt(o.get('lang'))}  \n"
            f"<span class='tbl-small'>mean conf {_fmt(o.get('mean_conf'))} · lowest word "
            f"{_fmt(o.get('min_word_conf'))} · words under {_fmt(o.get('low_conf_threshold'))}: "
            f"{_fmt(below)} of {_fmt(total)} · scanned {_fmt(o.get('scanned_at'))[:16].replace('T', ' ')}</span>",
            unsafe_allow_html=True)
    else:
        st.markdown("**OCR** · no scan on record")
    if v:
        st.markdown(
            f"**VLM** · {_fmt(v.get('model'))}  \n"
            f"<span class='tbl-small'>SKU read {_fmt(v.get('sku_vision'))} ({_fmt(v.get('sku_check'))}) · "
            f"batch {_fmt(v.get('batch'))} · verified flag {'set' if v.get('verified') else 'not set'} · "
            f"tokens in/out {_fmt(v.get('input_tokens'))}/{_fmt(v.get('output_tokens'))} · "
            f"est. ${_fmt(v.get('est_cost_usd'))}</span>",
            unsafe_allow_html=True)
        for p in v.get("problems") or []:
            st.caption(f"VLM problem: {p}")
    else:
        st.markdown("**VLM** · no scan on record")
    st.caption(f"File {view['filename']} · SHA-256 of the file's bytes: {view['digest']}")


def main():
    conn = store()
    try:
        page(conn)
    finally:
        conn.close()


def page(conn):
    st.set_page_config(page_title="Label review", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)

    views_all = photo_list(conn, only_open=False)
    views_shown = shown_views(views_all, st.session_state.get("show", SHOW_OPTIONS[0]))
    advance_after_save(views_all, views_shown)
    chosen = sidebar(views_all, views_shown)
    last = st.session_state.get("last_save")
    if last:  # the saved line stays on screen while the page moves on
        if last["count"]:
            st.success(f"Saved {last['count']} decision(s) for {last['filename']} at {last['at']} "
                       f"({last['reviewer']}).")
        else:
            st.info(f"Saved: nothing new for {last['filename']} at {last['at']}.")
    if chosen is None:
        if views_shown:
            st.success("All photos in this list are reviewed. Change 'Show' in the sidebar to see the others.")
        else:
            st.info("Nothing to show. Change 'Show' in the sidebar.")
        return

    view = next(v for v in views_shown if v["filename"] == chosen)
    pos = [v["filename"] for v in views_shown].index(chosen)

    # One row: Previous | file under review | Next. The file banner sits between the buttons.
    top1, top2, top3 = st.columns([1.2, 3, 1.2], vertical_alignment="center")
    top1.button("◀ Previous", disabled=pos == 0, on_click=select,
                args=(views_shown[pos - 1]["filename"] if pos > 0 else chosen,), width="stretch")
    top2.markdown(f"<div class='fileban'><span class='fileban-name'>{view['filename']}</span><br>"
                  f"<span class='fileban-meta'>SKU {view['sku'] or '—'} · photo {pos + 1} of "
                  f"{len(views_shown)} in this list</span></div>", unsafe_allow_html=True)
    top3.button("Next ▶", disabled=pos >= len(views_shown) - 1, on_click=select,
                args=(views_shown[pos + 1]["filename"] if pos < len(views_shown) - 1 else chosen,), width="stretch")

    photo_col, table_col = st.columns([1, 3.2], gap="medium")
    with photo_col:
        st.image(view["path"], width="stretch")
        with st.expander("OCR text (whole photo)", expanded=True):
            for line in view["ocr_lines"]:
                st.text(line)
        with st.expander("Mined metadata", expanded=False):
            render_metadata(view)

    with table_col:
        with st.form(key=f"form_{view['digest']}", border=False):
            # Two Save buttons in one form: both belong to the same form, so either one saves the same cells.
            top_save = st.form_submit_button("Save decisions for this photo", type="primary", width="stretch",
                                             key=f"save_top_{view['digest']}")
            table_header()
            inputs = {}
            for f in D.FIELDS:
                fd = view["fields"][f]
                attn = needs_attention(fd)
                with st.container(key=f"tbl-attn-{f}" if attn else f"tbl-row-{f}"):
                    cells = st.columns(COLUMNS)
                    tag = "<br><span class='attn-tag'>Needs review</span>" if attn else ""
                    cells[0].markdown(f"**{LABELS[f]}**  \n<span class='tbl-small'>{fd['cls']}</span>{tag}",
                                      unsafe_allow_html=True)
                    cells[1].markdown(ocr_cell(fd, view), unsafe_allow_html=True)
                    info = fd.get("suggestion_info") or {}
                    cells[2].markdown(f"<span class='tbl-cell'>{mark_diff(fd['vlm_value'], info.get('missing') or [])}"
                                      "</span>", unsafe_allow_html=True)
                    cells[3].markdown(f"**{status_label(fd)}** · {STATE_WORD[fd['state']]}  \n"
                                      f"<span class='tbl-small'>rules {html.escape(str(fd.get('rule_version') or '—'))}</span>  \n"
                                      f"<span class='tbl-small'>{html.escape(fd['reason'])}</span>",
                                      unsafe_allow_html=True)
                    if fd["decided"]:
                        d = fd["decided"]
                        decided_text = (f"{d['verdict']}: {d['corrected_value'] or '—'}"
                                        if d["verdict"] != "unclear" else "unclear")
                        cells[3].markdown(f"<span class='tbl-small'>last decision: {d['reviewer']} "
                                          f"{to_local(d['decided_at'])} · {decided_text}</span>",
                                          unsafe_allow_html=True)
                    prior = fd["decided"]["corrected_value"] if fd["decided"] else None
                    start_value = prior or fd.get("suggestion") or ""
                    typed = cells[4].text_input(
                        f"Human {LABELS[f]}", value=start_value, key=f"h_{view['digest']}_{f}",
                        label_visibility="collapsed", placeholder=human_placeholder(fd), help=HINTS[f])
                    past = view.get("history", {}).get(f, [])[1:4]  # earlier rows, newest first
                    if past:
                        cells[4].markdown(
                            "<span class='tbl-small'>Earlier: " + " · ".join(
                                html.escape(_past_text(h)) for h in past) + "</span>", unsafe_allow_html=True)
                    inputs[f] = typed
            bottom_save = st.form_submit_button("Save decisions for this photo", type="primary",
                                                width="stretch", key=f"save_bottom_{view['digest']}")
            submitted = top_save or bottom_save

        if submitted:
            reviewer = st.session_state.get("reviewer", "").strip()
            if not reviewer:
                st.error("Not saved: enter your name in the sidebar first.")
            else:
                try:
                    ids = D.save_photo(conn, view, reviewer, inputs, PHOTOS)
                    st.session_state["last_save"] = {
                        "filename": view["filename"], "count": len(ids), "reviewer": reviewer,
                        "at": to_local(datetime.now(timezone.utc).isoformat())}
                    st.session_state["after_save_pos"] = pos
                    st.session_state["advance_from"] = view["filename"]
                    st.rerun()
                except ValueError as exc:
                    st.error(f"Not saved: {exc}")


main()
