@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Sanal ortam kuruluyor, Python 3.12 gerekir...
  py -3.12 -m venv .venv
  if errorlevel 1 (
    echo Python 3.12 bulunamadi. https://www.python.org/downloads/ adresinden kurun, "Add to PATH" kutusunu isaretleyin.
    pause
    exit /b 1
  )
)
call .venv\Scripts\activate
python -m pip install -q -r requirements.txt
python -m jarvis
if errorlevel 1 pause
