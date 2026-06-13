#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env. Open it and paste your Discord bot token, then run ./start.sh again."
  exit 1
fi
python3 bot.py
