@echo off
rem Pornește aplicația din cod (pentru dezvoltare). Prima dată creează mediul virtual.
cd /d "%~dp0\.."
if not exist .venv (
    python -m venv .venv
    .venv\Scripts\pip install -r requirements-dev.txt
)
.venv\Scripts\python -m solar_evidenta
