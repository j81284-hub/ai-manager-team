@echo off
rem Double-click this file to start waiting for queued issues.
rem Leave the window open; close it (or press Ctrl+C) to stop.
cd /d "%~dp0.."
git switch main
git pull --ff-only
.venv\Scripts\python.exe scripts\watch.py
pause
