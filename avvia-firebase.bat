@echo off
rem Prova in locale della versione online: login Firebase e dati su Firestore (vedi README)
cd /d "%~dp0"
start "" http://localhost:8765
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8765 --env-file .env.firebase
