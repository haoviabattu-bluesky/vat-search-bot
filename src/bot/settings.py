"""Cấu hình riêng của từng máy — đọc từ .env (KHÔNG ghi giá trị thật vào code)."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

SHEET_ID = os.getenv("SHEET_ID", "").strip()
SHEET_TABS = os.getenv("SHEET_TABS", "").strip()
MAIL_DOMAIN = os.getenv("MAIL_DOMAIN", "").strip()
