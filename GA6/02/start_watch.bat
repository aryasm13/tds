@echo off
rem Double-click to start the GA6 night chart watcher. Leave this window open overnight.
cd /d "%~dp0"
title GA6 night chart watcher
python watch.py %*
echo.
echo The watcher has stopped. Press any key to close this window.
pause >nul
