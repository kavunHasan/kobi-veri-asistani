"""Project-wide paths and constants."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "kobi.duckdb"
EVAL_DIR = ROOT / "eval"
REPORTS_DIR = ROOT / "reports"
SITE_DIR = ROOT / "site"

SEED = 42
START_DATE = dt.date(2024, 1, 1)
# The data ends here; questions like "this month" or "last year" are relative to it.
SNAPSHOT_DATE = dt.date(2026, 11, 30)

BUSINESS_NAME = "Karaçayır Tarım Bayii"  # fictional
