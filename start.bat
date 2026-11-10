@echo off
cd /d "%~dp0"

if not exist .venv (
  echo First run: creating the Python environment...
  python -m venv .venv
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r requirements.txt
)

if not exist .env (
  echo No .env file found. Copying .env.example - fill it in and run again.
  copy .env.example .env
  notepad .env
  pause
  exit /b
)

.venv\Scripts\python check.py
echo.
echo Starting the bot. Press Ctrl+C to stop.
.venv\Scripts\python bot.py
pause
