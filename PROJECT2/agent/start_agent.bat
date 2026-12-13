@echo off
rem One-time setup of the Project 2 agent: Telegram sign-in, private repo, Actions secrets, first run.
cd /d "%~dp0"
python -m uv run setup.py
pause
