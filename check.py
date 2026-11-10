"""Pre-flight check. Run this before starting the bot.

    python check.py           # check settings, Gemini, Sheet, Telegram
    python selftest.py        # check the code logic offline (no internet)
"""

from __future__ import annotations

import sys

RESET = "\033[0m"
GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"

problems = 0


def good(label: str, detail: str = "") -> None:
    print(f"{GREEN}[ OK ]{RESET} {label}" + (f" — {detail}" if detail else ""))


def bad(label: str, fix: str) -> None:
    global problems
    problems += 1
    print(f"{RED}[FAIL]{RESET} {label}")
    for line in fix.strip().splitlines():
        print(f"       {line}")


def warn(label: str, detail: str) -> None:
    print(f"{YELLOW}[WARN]{RESET} {label} — {detail}")


def main() -> int:
    try:
        import config, extract, fields, sheets
    except ImportError as exc:
        bad(
            "Python packages are missing",
            f"Run: pip install -r requirements.txt\n({exc})",
        )
        return summarize()

    print("\n1. Settings")
    if config.TELEGRAM_BOT_TOKEN:
        good("TELEGRAM_BOT_TOKEN", "set")
    else:
        bad(
            "TELEGRAM_BOT_TOKEN is missing",
            "Talk to @BotFather in Telegram, /newbot, copy the token into .env",
        )

    if config.ALLOWED_USER_IDS:
        good("TELEGRAM_ALLOWED_USER_IDS", ", ".join(str(i) for i in config.ALLOWED_USER_IDS))
    else:
        warn(
            "TELEGRAM_ALLOWED_USER_IDS is empty",
            "the bot will only reply with your user ID until you set it",
        )

    if config.GEMINI_API_KEY:
        good("GEMINI_API_KEY", f"set (model {config.GEMINI_MODEL})")
    else:
        bad(
            "GEMINI_API_KEY is missing",
            "Get a free key at https://aistudio.google.com/apikey",
        )

    if config.SHEET_ID:
        good("SHEET_ID", config.SHEET_ID[:12] + "…")
    else:
        bad(
            "SHEET_ID is missing",
            "From your sheet URL: docs.google.com/spreadsheets/d/<SHEET_ID>/edit",
        )

    # --- Telegram ---------------------------------------------------------
    print("\n2. Telegram")
    if config.TELEGRAM_BOT_TOKEN:
        import requests

        try:
            r = requests.get(
                f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/getMe",
                timeout=20,
            )
            data = r.json()
            if data.get("ok"):
                good("Bot token works", "@" + data["result"].get("username", "?"))
            else:
                bad("Bot token rejected", str(data))
        except Exception as exc:
            bad("Could not reach Telegram", str(exc))

    # --- Gemini -----------------------------------------------------------
    print("\n3. Gemini")
    if config.GEMINI_API_KEY:
        try:
            models = extract.list_models()
            vision = [m for m in models if "flash" in m or "pro" in m]
            good("Gemini key works", f"{len(models)} models visible")
            if config.GEMINI_MODEL in models:
                good("Model available", config.GEMINI_MODEL)
            else:
                warn(
                    config.GEMINI_MODEL,
                    "not in the list for this key. Some choices: "
                    + ", ".join(vision[:8]),
                )
        except Exception as exc:
            bad("Gemini call failed", str(exc))

    # --- Sheet ------------------------------------------------------------
    print("\n4. Google Sheet")
    if config.SHEET_ID:
        try:
            headers = sheets.headers()
            cmap = sheets.column_map()
            good("Sheet opened", f"{len(headers)} columns in row 1")
            for key, (canonical, _) in fields.FIELDS.items():
                print(f"       {canonical:<18} -> column {cmap[key]}")
            good("All 9 columns found", "")
        except sheets.SheetError as exc:
            bad("Sheet problem", str(exc))
        except Exception as exc:
            bad("Sheet problem", str(exc))

    return summarize()


def summarize() -> int:
    print()
    if problems:
        print(f"{RED}{problems} problem(s) to fix.{RESET}")
        return 1
    print(f"{GREEN}Everything looks good. Start the bot with: python bot.py{RESET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
