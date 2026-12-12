@echo off
rem Double-click to start the GA6 night chart watcher. Leave this window open overnight.
cd /d "%~dp0"
title GA6 night chart watcher
if not exist "_private\config.json" (
  python setup.py
  if errorlevel 1 goto end
)
python watch.py %*
:end
echo.
echo The watcher has stopped. Press any key to close this window.
pause >nul
