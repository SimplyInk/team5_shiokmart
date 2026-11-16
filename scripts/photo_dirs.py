"""Where the label photos are read from. One place for every stage.

Set LABEL_PHOTO_DIRS in .env to a comma-separated list of folders (relative paths are taken from the
repository root). Unset, the folder is data/images/product_labels. Extra folders, such as synthetic test
labels, can be added this way. A file name may appear in only one folder, because the store keys each
photo by its file name.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_DIR = REPO / "data" / "images" / "product_labels"


def photo_dirs() -> list[Path]:
    try:
        from dotenv import load_dotenv
        load_dotenv(REPO / ".env")
    except ImportError:
        pass
    raw = os.getenv("LABEL_PHOTO_DIRS", "").strip()
    if not raw:
        return [DEFAULT_DIR]
    out = []
    for part in raw.split(","):
        part = part.strip()
        if part:
            p = Path(part)
            out.append(p if p.is_absolute() else REPO / p)
    return out or [DEFAULT_DIR]


# One pattern for a label photo's file name. Its named group 'sku' is the SKU. Change it in .env
# (LABEL_FILE_PATTERN); the default is label_<SKU>.jpg. A change alters which photos are read and which SKU
# is taken from the name, so re-run stage 2 afterwards.
DEFAULT_FILE_PATTERN = r"^label_(?P<sku>SMX?-\d{3,4})\.jpg$"


def _file_re() -> re.Pattern:
    try:
        from dotenv import load_dotenv
        load_dotenv(REPO / ".env")
    except ImportError:
        pass
    return re.compile(os.getenv("LABEL_FILE_PATTERN", "").strip() or DEFAULT_FILE_PATTERN, re.I)


FILE_RE = _file_re()


def is_label_photo(name: str) -> bool:
    return FILE_RE.match(name) is not None


def sku_from_name(name: str) -> str | None:
    """The SKU in a label photo's file name (the 'sku' group of LABEL_FILE_PATTERN), or None."""
    m = FILE_RE.match(name)
    if not m or "sku" not in m.groupdict() or not m.group("sku"):
        return None
    return m.group("sku").upper()


def photo_files(folders) -> list[Path]:
    """Every label photo (name matches LABEL_FILE_PATTERN) in the folder(s), sorted by file name.
    Raises if a name appears in two folders."""
    if isinstance(folders, (str, Path)):
        folders = [folders]
    seen: dict[str, Path] = {}
    files = []
    for folder in folders:
        for p in Path(folder).glob("*.jpg"):
            if not is_label_photo(p.name):
                continue
            if p.name in seen:
                raise ValueError(f"{p.name} is in two photo folders: {seen[p.name].parent} and {p.parent}")
            seen[p.name] = p
            files.append(p)
    return sorted(files, key=lambda p: p.name)
