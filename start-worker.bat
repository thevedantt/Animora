@echo off
rem Runs the Animora worker on this laptop: it writes scripts and renders videos for the live site
rem (it takes jobs from the Neon database and uploads videos to the Google bucket). Keep this window open.
cd /d "%~dp0backend"
title Animora worker
.venv\Scripts\python.exe -m app.worker
pause
