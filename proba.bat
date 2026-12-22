@echo off
rem The trial: start from Psychological Review 2020 and follow journals up to today, in data-proba\
cd /d "%~dp0"
.venv\Scripts\python.exe -m trial
pause
