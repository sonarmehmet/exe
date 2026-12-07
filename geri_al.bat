@echo off
chcp 65001 >nul
rem JARVIS'in kendinde yaptığı değişiklikleri listeler / geri alır (JARVIS açılmasa da çalışır).
rem   geri_al.bat                 -> değişiklik listesi
rem   geri_al.bat geri-al         -> sonuncuyu geri al
rem   geri_al.bat geri-al 0003    -> 3 numaralıyı geri al
rem   geri_al.bat hepsini-geri-al -> hepsini geri al
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python.exe -m jarvis.selfdev %*
) else (
  python -m jarvis.selfdev %*
)
echo.
echo Kayıt klasörü: %APPDATA%\JARVIS V4\degisiklikler
pause
