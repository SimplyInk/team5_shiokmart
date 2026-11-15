"""Local configuration; secrets never enter graph state."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)


def local_path(value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else ROOT / path


@dataclass(frozen=True)
class Settings:
    mysql_host: str = os.getenv("MYSQL_HOST", "127.0.0.1")
    mysql_port: int = int(os.getenv("MYSQL_PORT", "3307"))
    mysql_database: str = os.getenv("MYSQL_DATABASE", "shiokmart")
    mysql_user: str = os.getenv("MYSQL_USER", "shiokmart_reader")
    mysql_password: str = os.getenv("MYSQL_PASSWORD", "")
    mysql_ssl_ca: str = os.getenv("MYSQL_SSL_CA", "")
    mysql_timeout: int = int(os.getenv("MYSQL_TIMEOUT_SECONDS", "5"))
    facts_reader_user: str = os.getenv("FACTS_MYSQL_READER_USER", "verified_facts_reader")
    facts_reader_password: str = os.getenv("FACTS_MYSQL_READER_PASSWORD", "")
    facts_database: str = os.getenv("FACTS_MYSQL_DATABASE", "verified_facts")
    image_dir: Path = local_path(os.getenv("PRODUCT_LABEL_DIR", "data/images/product_labels"))
    label_db: Path = local_path(os.getenv("LABEL_DB", "db/product_labels.db"))
    courier_file: Path = local_path(
        os.getenv("COURIER_CSV", "data/tabular/courier_manifest_jun2026.csv")
    )
    stock_file: Path = local_path(
        os.getenv("STOCK_XLSX", "data/tabular/3pl_stock_on_hand.xlsx")
    )
    reviews_file: Path = local_path(
        os.getenv("REVIEWS_JSONL", "data/docs/reviews/product_reviews.jsonl")
    )
    policy_file: Path = local_path(
        os.getenv("REFUND_POLICY_FILE", "data/docs/policies/returns_policy_v3_draft.txt")
    )
    checkpoint_file: Path = local_path(os.getenv("CHECKPOINT_DB", "outputs/chatbot.sqlite"))
    trace_file: Path = local_path(os.getenv("TRACE_DB", "outputs/traces.sqlite"))
    tesseract_cmd: str = os.getenv("TESSERACT_CMD", "")


settings = Settings()
