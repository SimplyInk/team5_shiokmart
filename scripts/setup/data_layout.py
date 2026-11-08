"""Copy the supplied local images/courier CSV to the requested docs layout.

Existing different files are never overwritten. Client data remains git-ignored.
"""

import hashlib
import shutil
from pathlib import Path

# ROOT = Path(__file__).resolve().parent.parent
ROOT = Path(__file__).resolve().parent.parent.parent


def copy_sources(root: Path = ROOT) -> int:
    images = sorted((root / "data/images/product_labels").glob("label_*"))
    images = [path for path in images if path.suffix.lower() in {".jpg", ".jpeg", ".png"}]
    courier = root / "data/tabular/courier_manifest_jun2026.csv"
    if not images or not courier.is_file():
        raise FileNotFoundError("Download the original product label images and courier CSV first.")
    copies = [(image, root / "data/docs/images" / image.name) for image in images]
    copies.append((courier, root / "data/docs/tabular" / courier.name))
    # Validate the entire batch before changing any destination.
    for source, target in copies:
        if target.exists() and hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(target.read_bytes()).digest():
            raise FileExistsError(f"Destination differs; refusing overwrite: {target}")
    for source, target in copies:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copy2(source, target)
    return len(copies)


if __name__ == "__main__":
    print(f"Prepared {copy_sources()} local source files; originals preserved.")
