@echo off
if not exist .venv (
  py -3.11 -m venv .venv
)
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
if not exist .env copy .env.example .env
echo.
echo Edit .env and add your GEMINI_API_KEY and SECRET_KEY, then run this file again.
echo When configured, start with: uvicorn app.main:app --reload --port 8000
pause
