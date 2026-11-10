# Aadhaar → Google Sheet bot

Send a photo or PDF of an Aadhaar card to a Telegram bot. It reads the card,
shows you what it found, and writes one row into your hiring Google Sheet when
you tap **Save**.

```
Telegram photo ──▶ Gemini reads the card ──▶ preview + Save/Fix ──▶ Google Sheet row
```

Only these columns are filled automatically:

| Aadhaar | Sheet column |
|---|---|
| Name | `Candidate Name` |
| Father's name | `Father Name` |
| Date of birth | `DOB` |
| Gender | `Gender` |
| Address | `Permanent address` |
| Pincode | `Pincode` |
| City | `City Name` |
| State | `State Name` |
| Aadhaar number | `Aadhar No` |

Everything else (department, salary, bank, managers, references…) is left blank
for HR to fill in.

---

## The files

| File | What it is |
|---|---|
| `bot.py` | The Telegram bot. Start here. |
| `extract.py` | Talks to Gemini, turns an image into fields. |
| `sheets.py` | Reads and writes the Google Sheet. |
| `fields.py` | Column names, cleaning rules, duplicate matching. |
| `config.py` | Reads the settings. |
| `check.py` | Pre-flight check: tells you exactly what is not set up. |
| `selftest.py` | Offline tests of the logic. No internet needed. |
| `selftest_sheets.py` | Offline tests of the row-writing, using a fake sheet. |
| `sheet_template.csv` | Clean 1-row header, if you want a fresh sheet. |
| `start.bat` | Windows: create environment, check, run. |

---

## Part 1 — Telegram bot token (2 minutes)

1. In Telegram, search for **@BotFather** and open it.
2. Send `/newbot`.
3. It asks for a **name** — anything, e.g. `Aadhaar Entry`.
4. It asks for a **username** — must end in `bot`, e.g. `mysheet_entry_bot`.
5. It replies with a line like
   `1234567890:AAH4x...` — that is your **token**. Copy it.

You do **not** need to create a group. You message the bot directly.

---

## Part 2 — Gemini key (3 minutes)

1. Open <https://aistudio.google.com/apikey> and sign in with Google.
2. Click **Create API key** → pick a project (it can create one).
3. Copy the key (starts with `AIza...`).

> ⚠️ The **free** tier may use your inputs to improve Google's products. If you
> later want a stricter guarantee, switch to a paid billing key — nothing in the
> code changes, you only replace `GEMINI_API_KEY`.

---

## Part 3 — Google Sheet (10 minutes, the fiddly one)

### 3a. Get the sheet ready

Use your existing hiring file, or make a fresh one:

- **New sheet:** Google Sheets → File → Import → upload `sheet_template.csv` →
  *Replace spreadsheet*. Rename the tab at the bottom to `Sheet1`.
- **Existing sheet:** nothing to do. The bot finds columns **by their name in
  row 1**, in any order. It needs these exact names to exist somewhere in row 1:
  `Candidate Name`, `Father Name`, `Gender`, `DOB`, `Permanent address`,
  `Pincode`, `City Name`, `State Name`, `Aadhar No`.

### 3b. Get the sheet id

Look at the URL while the sheet is open:

```
https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz1234567890/edit#gid=0
                                       └──────────── this is SHEET_ID ────────────┘
```

### 3c. Create a service account (a robot Google account)

1. Go to <https://console.cloud.google.com> with the **same Google account that
   owns the sheet**.
2. Top bar → project dropdown → **New project** → name `aadhaar-bot` → **Create**,
   then make sure it is selected.
3. ☰ menu → **APIs & Services** → **Library** → search `Google Sheets API` →
   open it → **Enable**.
4. ☰ menu → **IAM & Admin** → **Service accounts** → **+ Create service account**
   - Name: `aadhaar-bot`
   - Click **Create and continue**, then **Continue**, then **Done**.
5. In the list, click the account you just made → tab **Keys** →
   **Add key** → **Create new key** → **JSON** → **Create**.
   A `.json` file downloads.
6. Open that file in Notepad. Find the line `"client_email": "..."`. That email
   looks like `aadhaar-bot@aadhaar-bot-123456.iam.gserviceaccount.com`. Copy it.

### 3d. Share the sheet with the robot

Open your Google Sheet → **Share** → paste that `client_email` → role
**Editor** → uncheck "Notify people" → **Share**.

This is the step people forget. Without it you get *"permission denied"*.

### 3e. Put the key where the bot can see it

Rename the downloaded file to `service-account.json` and put it in
`D:\Data\aadhaar-bot\`.

---

## Part 4 — Try it on your PC first

Do not skip this. If it works here, Render will work.

1. In `D:\Data\aadhaar-bot`, copy `.env.example` to `.env`.
2. Open `.env` in Notepad and fill in:

```ini
TELEGRAM_BOT_TOKEN=1234567890:AAH4x...
GEMINI_API_KEY=AIza...
SHEET_ID=1AbCdEf...
SHEET_TAB=Sheet1
GOOGLE_CREDENTIALS_FILE=service-account.json
```

3. Double-click `start.bat`.

   The first run creates a Python environment and installs packages (a few
   minutes). Then `check.py` runs and prints a list. You want every line green:

```
[ OK ] TELEGRAM_BOT_TOKEN — set
[ OK ] Bot token works — @mysheet_entry_bot
[ OK ] Gemini key works — 48 models visible
[ OK ] Sheet opened — 49 columns in row 1
[ OK ] All 9 columns found
```

4. The bot starts. Message it in Telegram. Send a photo of a card.

> First message from a new bot may show **Setup mode** with your user ID. Put
> that number into `TELEGRAM_ALLOWED_USER_IDS` in `.env` and start again. That is
> the whitelist — without it, anyone who finds your bot could use it.

You can also run the checks on their own:

```powershell
.venv\Scripts\python check.py
.venv\Scripts\python selftest.py
.venv\Scripts\python selftest_sheets.py
```

---

## Part 5 — Put it on Render (free)

### 5a. Push the folder to GitHub

Create a **private** repository on GitHub called `aadhaar-bot`, then in
PowerShell:

```powershell
cd D:\Data\aadhaar-bot
git init
git add .
git commit -m "Aadhaar to Google Sheet bot"
git branch -M main
git remote add origin https://github.com/<your-username>/aadhaar-bot.git
git push -u origin main
```

`.gitignore` already keeps `.env` and `service-account.json` out of git. **Check
that they are not in your repo** before pushing — those are your secrets.

### 5b. Create the Render service

1. Sign up at <https://render.com> with GitHub.
2. **New +** → **Web Service** → connect the `aadhaar-bot` repo.
3. Settings:
   - Name: `aadhaar-bot`
   - Language: **Python 3**
   - Build command: `pip install -r requirements.txt`
   - Start command: `python bot.py`
   - Instance type: **Free**
4. **Environment variables** (Add each one):

| Key | Value |
|---|---|
| `TELEGRAM_BOT_TOKEN` | your token |
| `GEMINI_API_KEY` | your key |
| `GEMINI_MODEL` | `gemini-2.5-flash` |
| `SHEET_ID` | your sheet id |
| `SHEET_TAB` | `Sheet1` |
| `GOOGLE_CREDENTIALS_JSON` | base64 of the JSON (below) |
| `TELEGRAM_ALLOWED_USER_IDS` | your Telegram user ID |
| `WEBHOOK_BASE_URL` | leave blank for now |

   For the credentials, run this in PowerShell in the folder holding the JSON —
   it copies the base64 to your clipboard, then paste it as the value:

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("service-account.json")) | Set-Clipboard
```

5. **Create Web Service**. Wait for **Live**. Copy the URL at the top, like
   `https://aadhaar-bot-xxxx.onrender.com`.
6. Go to **Environment** → set `WEBHOOK_BASE_URL` to that URL (no trailing
   slash) → **Save**. Render redeploys.
7. In Telegram, send `/check` to the bot. All green = done.

### 5c. The free-plan catch

Render's free web service **goes to sleep after 15 minutes of no traffic**. The
next message wakes it, and the first reply takes **30–60 seconds**. After that
everything is instant. Nothing is lost — the photo is delivered once it wakes.
Sending `/start` occasionally keeps it warm. (A $7/month instance never sleeps.)

---

## Using it day to day

1. Send the front and the back of the card **in one send** (select both photos
   before hitting send). One side alone works too — you just get fewer fields.
2. The bot shows what it read, with a confidence score.
3. Tap **✅ Save to sheet**, or **✏️ Fix something** → pick the field → type the
   correct value → Save.
4. If the Aadhaar number is already in the sheet, the row is **updated** instead
   of duplicated. Only empty cells are filled, so hand-typed data is never
   overwritten.
5. After a new row is added you get an **↩️ Undo** button.

---

## Troubleshooting

| What you see | What it means |
|---|---|
| Bot replies with **Setup mode** and an ID | Put that number in `TELEGRAM_ALLOWED_USER_IDS` and restart. |
| **Not authorised** | That Telegram account is not on the whitelist. |
| Bot never replies at all | `WEBHOOK_BASE_URL` is wrong or the service is asleep. Wait 60s, then `/start`. Check Render logs for `Webhook set to …`. |
| **permission denied** | Share the sheet with the `client_email` from the JSON, as Editor. |
| **no tab named "Sheet1"** | Bottom tab has a different name. Set `SHEET_TAB` to it. |
| **columns were not found** | A header name is misspelled or on row 2 instead of row 1. |
| **Gemini's free quota is used up** | Wait for the daily reset, or make a key in a second project. |
| Name or DOB wrong | Tap ✏️ Fix. That is what it is for. |
| Two rows for one person | The old row's Aadhaar was stored as a number, not text. New rows are stored as text automatically. |
| 500 MB RAM / crashes | Send one photo at a time, not 10. |

---

## Honest limits

- **Father's name** is not always printed on an Aadhaar card. Older cards show
  it only as `S/O <name>` inside the address. If it is not there, the field
  stays blank — the bot will not invent it.
- **Accuracy** on a crisp photo is very high; on a blurry, angled or glare-hit
  photo it drops. The preview exists because of this. Check the Aadhaar number
  digit by digit.
- **Hindi-only cards** are read far less reliably than English ones.
- **Privacy.** Photos go to Google's Gemini API, and the extracted data goes to
  your Google Sheet. The free Gemini tier may use inputs to improve Google's
  products. Keep the spreadsheet private, and delete the Telegram chat
  occasionally — Telegram stores that history on its servers.
- **Drafts live in memory.** If Render restarts between the preview and tapping
  Save, the preview expires. Send the photo again.
