"""Read an Aadhaar card with Gemini and return clean field values."""

from __future__ import annotations

import io
import json
import logging
import time
from typing import Optional

from pydantic import BaseModel
from google import genai
from google.genai import types
from pypdf import PdfReader, PdfWriter

import config
import fields

log = logging.getLogger(__name__)


class PasswordRequired(Exception):
    """The PDF is encrypted and we need the password."""


class WrongPassword(Exception):
    """The password we tried did not open the PDF."""


class ExtractionError(Exception):
    """Gemini could not read the file."""


class AadhaarRead(BaseModel):
    name: str
    father_name: str
    dob: str
    gender: str
    address: str
    pincode: str
    city: str
    state: str
    aadhaar_number: str
    confidence: int
    notes: str


PROMPT = """You are reading an Indian Aadhaar card. The image(s) or PDF may show
the front side, the back side, or both. Combine everything you can see.

Return the JSON object matching the schema. Rules:

1. name - the person's full name exactly as printed. If it is printed entirely
   in capital letters, convert it to Title Case. Do not include "S/O" etc.
2. father_name - the father's name. On older cards it appears inside the
   address block as "S/O <name>". It may also be printed on its own line.
   If it is not on the card anywhere, return "".
3. dob - date of birth as DD/MM/YYYY. If the card only prints a year of birth,
   return just that 4-digit year.
4. gender - "Male", "Female" or "Transgender".
5. aadhaar_number - exactly 12 digits, no spaces. If any digit is unreadable,
   return "" rather than guessing.
6. address - the full address as one single line, keeping the S/O part.
   Separate the parts with commas.
7. pincode - the 6-digit PIN code from the address, else "".
8. city / state - read them from the address. Return "" if you are not sure;
   never invent a city or state that is not written there.
9. confidence - 0 to 100, how sure you are of the overall read.
10. notes - short note about any problem (glare, cut edge, blur, two different
    people in the images, Hindi-only text). Otherwise "".

Never invent a value. If a field is missing or unreadable, return "". The number
of digits matters more than looking complete: a wrong digit is worse than blank.
"""

_client: Optional[genai.Client] = None


def client() -> genai.Client:
    global _client
    if _client is None:
        if not config.GEMINI_API_KEY:
            raise ExtractionError("GEMINI_API_KEY is not set.")
        _client = genai.Client(api_key=config.GEMINI_API_KEY)
    return _client


def decrypt_pdf(data: bytes, password: str) -> bytes:
    """Return unencrypted PDF bytes, or raise PasswordRequired / WrongPassword."""
    reader = PdfReader(io.BytesIO(data))
    if not reader.is_encrypted:
        return data

    if not password:
        raise PasswordRequired()

    try:
        result = reader.decrypt(password)
    except Exception as exc:  # pypdf raises a few different errors
        raise WrongPassword(str(exc)) from exc

    if not result:
        raise WrongPassword()

    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _parse(response) -> AadhaarRead:
    if getattr(response, "parsed", None) is not None:
        return response.parsed
    text = (getattr(response, "text", "") or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text.split("\n", 1)[-1] if "\n" in text else text
    try:
        return AadhaarRead(**json.loads(text))
    except Exception as exc:
        raise ExtractionError(f"Could not understand the model reply: {exc}") from exc


def read_card(
    files: list[tuple[bytes, str]],
    password: str = "",
    allow_retry: bool = True,
) -> dict:
    """Read one Aadhaar card from a list of (bytes, mime_type) files.

    Returns a dict of cleaned field values plus "confidence" and "notes".
    Raises PasswordRequired / WrongPassword for encrypted PDFs.
    """
    if not files:
        raise ExtractionError("No file to read.")

    parts: list[types.Part] = []
    for data, mime in files:
        if mime == "application/pdf":
            data = decrypt_pdf(data, password)
        parts.append(types.Part.from_bytes(data=data, mime_type=mime))
    parts.append(types.Part.from_text(text=PROMPT))

    try:
        response = client().models.generate_content(
            model=config.GEMINI_MODEL,
            contents=parts,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=AadhaarRead,
                temperature=0,
            ),
        )
    except Exception as exc:
        if allow_retry and _looks_transient(exc):
            log.warning("Gemini call failed (%s), retrying once", exc)
            time.sleep(3)
            return read_card(files, password=password, allow_retry=False)
        raise ExtractionError(_friendly(str(exc))) from exc

    parsed = _parse(response)
    values = fields.clean(parsed.model_dump())
    values["confidence"] = max(0, min(100, int(parsed.confidence or 0)))
    values["notes"] = (parsed.notes or "").strip()
    return values


def _looks_transient(message: object) -> bool:
    text = str(message).lower()
    return any(
        token in text
        for token in ("429", "503", "500", "deadline", "timeout", "unavailable", "overloaded")
    )


def _friendly(message: str) -> str:
    text = message.lower()
    if "quota" in text or "429" in text:
        return "Gemini's free quota is used up for now. Try again later today."
    if "api key" in text or "permission" in text or "401" in text or "403" in text:
        return "Gemini rejected the API key. Check GEMINI_API_KEY."
    if "not found" in text or "404" in text:
        return f"The model {config.GEMINI_MODEL} is not available for this key. Try GEMINI_MODEL=gemini-2.5-flash."
    return message


def list_models() -> list[str]:
    """Model names this key can actually use - used by check.py."""
    names = []
    for model in client().models.list():
        name = (getattr(model, "name", "") or "").replace("models/", "")
        if name:
            names.append(name)
    return sorted(names)
