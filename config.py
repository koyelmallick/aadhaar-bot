"""Configuration, loaded from environment variables (or a local .env file)."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

HERE = Path(__file__).resolve().parent


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _ids(value: str) -> set[int]:
    out: set[int] = set()
    for part in value.replace(";", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            out.add(int(part))
    return out


TELEGRAM_BOT_TOKEN = _env("TELEGRAM_BOT_TOKEN")
ALLOWED_USER_IDS = _ids(_env("TELEGRAM_ALLOWED_USER_IDS"))

GEMINI_API_KEY = _env("GEMINI_API_KEY")
GEMINI_MODEL = _env("GEMINI_MODEL", "gemini-3.6-flash")
# Tried in order if the main model is retired or overloaded.
GEMINI_FALLBACKS = [
    m.strip()
    for m in _env("GEMINI_FALLBACKS", "gemini-3.5-flash,gemini-3.1-flash-lite").split(",")
    if m.strip()
]
GEMINI_TIMEOUT_MS = int(_env("GEMINI_TIMEOUT_MS", "40000"))

SHEET_ID = _env("SHEET_ID")
SHEET_TAB = _env("SHEET_TAB", "Sheet1")

# When true, a new candidate goes into the first row that starts with "Others"
# in column 1 and has no candidate name yet, keeping that row's pre-filled
# department/manager columns. When false, a brand new row is added at the bottom.
FILL_TEMPLATE_ROWS = _env("FILL_TEMPLATE_ROWS", "true").lower() in {"1", "true", "yes", "on"}

# Service account credentials: either a path to the JSON file, or the JSON
# itself, or the JSON base64-encoded (Render env vars are easier base64).
_creds_json = _env("GOOGLE_CREDENTIALS_JSON")
_creds_file = _env("GOOGLE_CREDENTIALS_FILE")
if _creds_file and not Path(_creds_file).is_absolute():
    _creds_file = str(HERE / _creds_file)


def google_credentials() -> dict:
    """Return the service account info as a dict."""
    if _creds_json.startswith("{"):
        return json.loads(_creds_json)
    if _creds_json:
        return json.loads(base64.b64decode(_creds_json).decode("utf-8"))
    if _creds_file:
        return json.loads(Path(_creds_file).read_text(encoding="utf-8"))
    raise RuntimeError(
        "No Google credentials. Set GOOGLE_CREDENTIALS_FILE (path) or "
        "GOOGLE_CREDENTIALS_JSON (the JSON text, or its base64)."
    )


# Webhook mode is used on Render. Leave empty to use polling (local testing).
WEBHOOK_BASE_URL = _env("WEBHOOK_BASE_URL").rstrip("/")
WEBHOOK_SECRET = _env("WEBHOOK_SECRET")
PORT = int(_env("PORT", "8080"))

LOG_LEVEL = _env("LOG_LEVEL", "INFO")
