@echo off
REM Windows: създава виртуална среда, инсталира зависимостите и стартира приложението.
cd /d "%~dp0"
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt
if not exist .env copy .env.example .env
streamlit run app.py
