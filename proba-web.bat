@echo off
rem The site over the trial database (data-proba\); the Trial page shows the result
cd /d "%~dp0"
set CHROMA_PATH=data-proba\chroma
set STATE_PATH=data-proba\state.json
.venv\Scripts\python.exe -m web
pause
