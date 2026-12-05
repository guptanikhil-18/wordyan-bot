"""
config.py
---------
Loads environment variables for the WORDYAN bot.
Keep secrets (BOT_TOKEN, DATABASE_URL, ADMIN_IDS) in your .env file
or hosting provider's environment settings — never hardcode them here.
"""

import os
from typing import List
from dotenv import load_dotenv

# Load variables from .env file if present (safe no-op in production)
load_dotenv()

# --- Telegram Bot Token ---
BOT_TOKEN: str = os.environ.get("BOT_TOKEN", "").strip()

# --- PostgreSQL Database URL ---
DATABASE_URL: str = os.environ.get("DATABASE_URL", "").strip()

# --- Owner / Super Admin IDs ---
# Accepts comma-separated IDs in ADMIN_IDS, e.g. "12345678,87654321"
def _parse_admin_ids(raw: str) -> List[int]:
    ids: List[int] = []
    for part in raw.split(","):
        cleaned = part.strip()
        if cleaned.isdigit():
            ids.append(int(cleaned))
    return ids


ADMIN_IDS: List[int] = _parse_admin_ids(os.environ.get("ADMIN_IDS", ""))

# Primary owner receives startup, group join/leave, and crash notifications
PRIMARY_OWNER_ID: int | None = ADMIN_IDS[0] if ADMIN_IDS else None

# --- Render / Health Check Port ---
PORT: int = int(os.environ.get("PORT", "10000"))
