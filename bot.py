"""Telegram bot: photo/PDF in, Aadhaar fields out, row written to Google Sheets."""

from __future__ import annotations

import asyncio
import html
import logging
import re
import secrets
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from functools import wraps

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import NetworkError, TimedOut
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import config
import extract
import fields
import sheets

logging.basicConfig(
    format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
    level=getattr(logging, config.LOG_LEVEL.upper(), logging.INFO),
)
log = logging.getLogger("aadhaar-bot")


class MaskAadhaar(logging.Filter):
    """Never let a full Aadhaar number reach a log file."""

    PATTERN = re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b")

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self.PATTERN.sub("XXXX XXXX XXXX", record.msg)
        return True


for handler in logging.getLogger().handlers:
    handler.addFilter(MaskAadhaar())


# --------------------------------------------------------------------------- #
# State                                                                        #
# --------------------------------------------------------------------------- #


@dataclass
class Draft:
    values: dict[str, str]
    source: str
    confidence: int = 0
    notes: str = ""
    awaiting: str | None = None
    saved_row: int | None = None
    created: bool = False


DRAFTS: dict[int, Draft] = {}
AWAITING_PASSWORD: dict[int, list[tuple[bytes, str]]] = {}


@dataclass
class GroupBucket:
    chat_id: int
    files: list[tuple[bytes, str]] = field(default_factory=list)
    task: asyncio.Task | None = None


MEDIA_GROUPS: dict[str, GroupBucket] = {}

MAX_FILE_BYTES = 19 * 1024 * 1024

# Set by build_api() when running in webhook mode.
WEBHOOK_PATH = ""


# --------------------------------------------------------------------------- #
# Presentation                                                                 #
# --------------------------------------------------------------------------- #


def preview_text(draft: Draft) -> str:
    lines = ["<b>Read from the card</b>", ""]
    blank: list[str] = []
    for key in fields.PREVIEW_ORDER:
        value = html.escape(draft.values.get(key) or "")
        if not value:
            blank.append(fields.LABELS[key])
            value = "—"
        lines.append(f"<b>{fields.LABELS[key]}:</b> {value}")

    lines.append("")
    lines.append(f"Confidence: <b>{draft.confidence}%</b>")
    if draft.notes:
        lines.append(f"⚠️ {html.escape(draft.notes)}")
    if blank:
        lines.append("⚠️ Not found on the card: " + ", ".join(blank))
    if draft.confidence and draft.confidence < 70:
        lines.append("⚠️ Low confidence — please check every line.")
    lines.append("")
    lines.append("Check each line, then choose an option.")
    return "\n".join(lines)


def preview_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[
            InlineKeyboardButton("✅ Save to sheet", callback_data="save"),
            InlineKeyboardButton("✏️ Fix something", callback_data="fix"),
        ]]
    )


def fix_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(fields.LABELS[key], callback_data=f"f:{key}")
        for key in fields.FIX_ORDER
    ]
    rows = [buttons[i : i + 3] for i in range(0, len(buttons), 3)]
    rows.append([InlineKeyboardButton("✖ Cancel", callback_data="cancel")])
    return InlineKeyboardMarkup(rows)


def saved_text(row: int, created: bool) -> str:
    if row:
        what = "Added as a new candidate" if created else "Updated — this Aadhaar was already in the sheet"
        return f"✅ <b>{what}</b>\nRow {row}\n{sheets.row_link()}"
    return f"✅ Saved.\n{sheets.row_link()}"


# --------------------------------------------------------------------------- #
# Guards                                                                       #
# --------------------------------------------------------------------------- #


def guard(func):
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        chat = update.effective_message
        if user is None:
            return

        whitelist_set = bool(config.ALLOWED_USER_IDS)
        if whitelist_set and user.id in config.ALLOWED_USER_IDS:
            return await func(update, context)

        # Not allowed. Stop the button spinner first, or Telegram keeps it
        # spinning on the user's tap.
        if update.callback_query:
            try:
                await update.callback_query.answer("Not allowed")
            except Exception:
                pass

        if not chat:
            return

        if not whitelist_set:
            log.info("Setup mode ping from user id %s (@%s)", user.id, user.username)
            await chat.reply_text(
                "🔒 <b>Setup mode</b>\n\n"
                "Nobody is allowed to use this bot yet.\n\n"
                f"Your Telegram user ID is:\n<code>{user.id}</code>\n\n"
                "Put that number in TELEGRAM_ALLOWED_USER_IDS and restart the bot.",
                parse_mode=ParseMode.HTML,
            )
            return

        log.warning("Blocked user %s (@%s)", user.id, user.username)
        await chat.reply_text("Not authorised.")

    return wrapper


# --------------------------------------------------------------------------- #
# Commands                                                                     #
# --------------------------------------------------------------------------- #

HELP = (
    "<b>How to use</b>\n\n"
    "1. Send me a photo of the Aadhaar card.\n"
    "2. I read it and show you the fields.\n"
    "3. Tap ✅ Save, or ✏️ Fix if something is wrong.\n\n"
    "Tips:\n"
    "• Send both sides together (select front + back, one send).\n"
    "• PDFs are fine too — if it asks for a password, just send the password.\n"
    "• Flat, well-lit, not cropped. That is all it needs."
)


@guard
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(HELP, parse_mode=ParseMode.HTML)


@guard
async def cmd_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        f"Your Telegram user ID: <code>{update.effective_user.id}</code>",
        parse_mode=ParseMode.HTML,
    )


@guard
async def cmd_check(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = await update.effective_message.reply_text("Checking…")
    lines = ["<b>Self-check</b>", ""]

    lines.append(f"✅ Telegram bot: connected (model {config.GEMINI_MODEL})")
    lines.append(f"✅ Gemini key: {'set' if config.GEMINI_API_KEY else '❌ missing'}")

    try:
        cols = await asyncio.to_thread(sheets.column_map)
        await asyncio.to_thread(sheets.width)
        lines.append(f"✅ Google Sheet: reachable, {len(cols)} columns mapped")
    except sheets.SheetError as exc:
        lines.append(f"❌ Google Sheet: {html.escape(str(exc))}")

    await msg.edit_text("\n".join(lines), parse_mode=ParseMode.HTML)


# --------------------------------------------------------------------------- #
# Reading files                                                                #
# --------------------------------------------------------------------------- #


async def run_extraction(
    chat_id: int,
    files: list[tuple[bytes, str]],
    source: str,
    context: ContextTypes.DEFAULT_TYPE,
    status_id: int | None = None,
    password: str = "",
) -> None:
    bot = context.bot
    if status_id is None:
        status = await bot.send_message(chat_id, "🔍 Reading the card…")
    else:
        status = await bot.edit_message_text(
            chat_id=chat_id, message_id=status_id, text="🔍 Reading the card…"
        )

    try:
        values = await asyncio.to_thread(extract.read_card, files, password)
    except extract.PasswordRequired:
        AWAITING_PASSWORD[chat_id] = files
        await status.edit_text(
            "🔐 This PDF is password protected.\n"
            "Send me the password as a normal message."
        )
        return
    except extract.WrongPassword:
        AWAITING_PASSWORD[chat_id] = files
        await status.edit_text("❌ That password did not open the PDF. Send it again.")
        return
    except extract.ExtractionError as exc:
        await status.edit_text(f"❌ Could not read the card.\n\n{html.escape(str(exc))}",
                               parse_mode=ParseMode.HTML)
        return

    draft = Draft(
        values=values,
        source=source,
        confidence=values.get("confidence", 0),
        notes=values.get("notes", ""),
    )
    DRAFTS[chat_id] = draft

    if not draft.values.get("name") and not draft.values.get("aadhaar_number"):
        await status.edit_text(
            "😕 I could not read a name or an Aadhaar number from that file.\n\n"
            "Send a clearer photo (flat, good light, whole card in frame)."
        )
        return

    await status.edit_text(
        preview_text(draft),
        parse_mode=ParseMode.HTML,
        reply_markup=preview_keyboard(),
    )


async def _handle_files(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    files: list[tuple[bytes, str]],
    source: str,
) -> None:
    chat_id = update.effective_chat.id
    log.info("Reading %s file(s) from %s", len(files), source)
    await run_extraction(chat_id, files, source, context)


@guard
async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    photo = message.photo[-1]
    if photo.file_size and photo.file_size > MAX_FILE_BYTES:
        await message.reply_text("That photo is too large. Send it as a smaller photo.")
        return

    file = await context.bot.get_file(photo.file_id)
    data = bytes(await file.download_as_bytearray())

    group_id = message.media_group_id
    if not group_id:
        await _handle_files(update, context, [(data, "image/jpeg")], source="photo")
        return

    bucket = MEDIA_GROUPS.setdefault(group_id, GroupBucket(chat_id=update.effective_chat.id))
    bucket.files.append((data, "image/jpeg"))
    if bucket.task is None:
        bucket.task = asyncio.create_task(
            _settle_group(group_id, context, update.effective_chat.id)
        )


async def _settle_group(
    group_id: str, context: ContextTypes.DEFAULT_TYPE, chat_id: int
) -> None:
    """Wait for the rest of a photo album (front + back) to arrive."""
    await asyncio.sleep(1.5)
    bucket = MEDIA_GROUPS.pop(group_id, None)
    if not bucket or not bucket.files:
        return
    await run_extraction(chat_id, bucket.files, f"{len(bucket.files)} photos", context)


@guard
async def on_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    doc = update.effective_message.document
    name = doc.file_name or "file"
    mime = doc.mime_type or ""
    size = doc.file_size or 0

    if size > MAX_FILE_BYTES:
        await update.effective_message.reply_text(
            "That file is over 19 MB. Android/iPhone photos are usually 2–5 MB — "
            "send the picture as a photo instead of a file."
        )
        return

    if mime == "application/pdf" or name.lower().endswith(".pdf"):
        kind = "application/pdf"
    elif mime.startswith("image/"):
        kind = mime
    else:
        await update.effective_message.reply_text(
            "Send a photo (JPG/PNG) or a PDF of the Aadhaar card."
        )
        return

    file = await context.bot.get_file(doc.file_id)
    data = bytes(await file.download_as_bytearray())
    await _handle_files(update, context, [(data, kind)], source=name)


@guard
async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    chat_id = update.effective_chat.id
    text = (message.text or "").strip()

    # 1. Waiting for a PDF password.
    if chat_id in AWAITING_PASSWORD:
        files = AWAITING_PASSWORD.pop(chat_id)
        try:
            await message.delete()
        except Exception:
            pass
        await run_extraction(
            chat_id, files, "PDF", context, password=text
        )
        return

    draft = DRAFTS.get(chat_id)
    if not draft:
        await message.reply_text(HELP, parse_mode=ParseMode.HTML)
        return

    # 2. Waiting for a corrected value.
    if draft.awaiting:
        key = draft.awaiting
        if key == "aadhaar_number":
            value = fields.normalize_aadhaar(text)
            if not value:
                await message.reply_text(
                    "That is not 12 digits. Type the Aadhaar number again, "
                    "digits only."
                )
                return
        elif key == "dob":
            value = fields.normalize_dob(text)
            if not (re.fullmatch(r"\d{2}/\d{2}/\d{4}", value) or re.fullmatch(r"(19|20)\d{2}", value)):
                await message.reply_text("Use DD/MM/YYYY, for example 15/08/1990.")
                return
        else:
            value = fields.FIELD_NORMALISERS[key](text)

        draft.values[key] = value
        if key in ("name", "father_name"):
            # Keep the surname in sync when the name is corrected.
            previous_surname = draft.values.get("surname", "")
            name, father, surname = fields.split_name(
                draft.values["name"], draft.values["father_name"]
            )
            draft.values["name"] = name
            draft.values["father_name"] = father
            draft.values["surname"] = surname or previous_surname
        draft.awaiting = None
        await message.reply_text(
            preview_text(draft),
            parse_mode=ParseMode.HTML,
            reply_markup=preview_keyboard(),
        )
        return

    await message.reply_text(HELP, parse_mode=ParseMode.HTML)


# --------------------------------------------------------------------------- #
# Buttons                                                                      #
# --------------------------------------------------------------------------- #


@guard
async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    chat_id = update.effective_chat.id
    action = query.data or ""

    if action.startswith("undo:"):
        row = int(action.split(":", 1)[1])
        try:
            await asyncio.to_thread(sheets.delete_row, row)
        except sheets.SheetError as exc:
            await query.edit_message_text(f"❌ {exc}")
            return
        await query.edit_message_text(f"↩️ Removed row {row}.")
        return

    draft = DRAFTS.get(chat_id)

    if action == "cancel":
        DRAFTS.pop(chat_id, None)
        await query.edit_message_text("Cancelled. Nothing was written to the sheet.")
        return

    if not draft:
        await query.edit_message_text(
            "That preview has expired (the bot restarted). Send the photo again."
        )
        return

    if action == "fix":
        await query.edit_message_text(
            "Which field is wrong?",
            reply_markup=fix_keyboard(),
        )
        return

    if action.startswith("f:"):
        key = action.split(":", 1)[1]
        if key not in fields.FIELDS:
            return
        draft.awaiting = key
        await query.edit_message_text(
            f"Send me the correct <b>{fields.LABELS[key]}</b>.",
            parse_mode=ParseMode.HTML,
        )
        return

    if action == "save":
        if not draft.values.get("aadhaar_number"):
            await query.edit_message_text(
                "The Aadhaar number is missing, and that is the key I use to "
                "avoid duplicates.\n\nTap ✏️ Fix → Aadhaar number and type it.",
                reply_markup=fix_keyboard(),
            )
            return

        await query.edit_message_text("💾 Saving…")
        try:
            row, created = await asyncio.to_thread(sheets.save, draft.values)
        except sheets.SheetError as exc:
            await query.edit_message_text(f"❌ {html.escape(str(exc))}", parse_mode=ParseMode.HTML)
            return
        except Exception as exc:
            log.exception("Save failed")
            await query.edit_message_text(f"❌ Save failed: {exc}")
            return

        draft.saved_row = row
        draft.created = created
        DRAFTS.pop(chat_id, None)

        keyboard = None
        if created and row:
            keyboard = InlineKeyboardMarkup(
                [[InlineKeyboardButton("↩️ Undo", callback_data=f"undo:{row}")]]
            )
        await query.edit_message_text(
            saved_text(row, created),
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
        log.info("Saved row %s (new=%s)", row, created)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    # A flaky internet connection is not a bug: log it as a warning and let the
    # polling loop retry, instead of dumping a traceback every 10 seconds.
    if isinstance(context.error, (NetworkError, TimedOut)):
        log.warning("Network hiccup, will retry: %s", context.error)
        return

    log.exception("Unhandled error", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                f"Something broke: {context.error}\n\nCheck the Render logs."
            )
        except Exception:
            pass


# --------------------------------------------------------------------------- #
# Wiring                                                                       #
# --------------------------------------------------------------------------- #


def build_application() -> Application:
    if not config.TELEGRAM_BOT_TOKEN:
        sys.exit("TELEGRAM_BOT_TOKEN is not set. Copy .env.example to .env and fill it in.")

    builder = Application.builder().token(config.TELEGRAM_BOT_TOKEN)
    if config.WEBHOOK_BASE_URL:
        # Webhook mode serves updates through FastAPI, so no polling Updater.
        builder = builder.updater(None)
    app = builder.build()

    app.add_handler(CommandHandler(["start", "help"], cmd_start))
    app.add_handler(CommandHandler("id", cmd_id))
    app.add_handler(CommandHandler("check", cmd_check))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.Document.ALL, on_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_error_handler(on_error)
    return app


def build_api(app: Application):
    """Build the FastAPI app that receives Telegram's webhook calls."""
    from fastapi import FastAPI, Request, Response

    path = f"/tg/{config.WEBHOOK_SECRET or secrets.token_urlsafe(24)}"
    global WEBHOOK_PATH
    WEBHOOK_PATH = path

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await app.initialize()
        await app.start()
        await app.bot.set_webhook(
            f"{config.WEBHOOK_BASE_URL}{path}",
            allowed_updates=Update.ALL_TYPES,
            # drop_pending_updates must stay False: on Render's free plan a
            # message that wakes a sleeping service can still be in flight, and
            # dropping it would lose the photo the user just sent.
            drop_pending_updates=False,
        )
        log.info("Webhook set to %s%s", config.WEBHOOK_BASE_URL, path)
        yield
        await app.stop()
        await app.shutdown()

    # docs/openapi are disabled on purpose: they would publish the secret
    # webhook path.
    api = FastAPI(
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @api.get("/")
    async def health() -> dict:
        return {"ok": True, "service": "aadhaar-bot"}

    @api.post(path)
    async def hook(request: Request) -> Response:
        update = Update.de_json(await request.json(), app.bot)
        await app.update_queue.put(update)
        return Response(status_code=200)

    return api


def serve_webhook(app: Application) -> None:
    import uvicorn

    api = build_api(app)
    log.info("Listening on port %s", config.PORT)
    uvicorn.run(api, host="0.0.0.0", port=config.PORT, log_level="info")


def main() -> None:
    app = build_application()
    if not config.ALLOWED_USER_IDS:
        log.warning("ALLOWED_USER_IDS is empty - the bot will only reveal user IDs.")

    if config.WEBHOOK_BASE_URL:
        serve_webhook(app)
    else:
        log.info("Polling mode (no WEBHOOK_BASE_URL set)")
        app.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
