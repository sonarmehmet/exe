@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3.12 -m venv .venv
  if errorlevel 1 (
    echo Python 3.12 bulunamadi. https://www.python.org/downloads/ adresinden kurun.
    pause
    exit /b 1
  )
)
call .venv\Scripts\activate
python -m pip install -q -r requirements.txt pyinstaller
python scripts\build_win.py %*
echo.
echo Bitti. Cikti: dist\JARVIS\JARVIS.exe
pause
