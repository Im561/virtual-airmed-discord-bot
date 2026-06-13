@echo off
cd /d "%~dp0"
echo Installing/updating requirements...
py -m pip install -r requirements.txt
if not exist .env (
  copy .env.example .env
  echo.
  echo Created .env. Open it and paste your Discord bot token, then run this again.
  pause
  exit /b
)
echo Starting Virtual Air Med bot...
py bot.py
pause
