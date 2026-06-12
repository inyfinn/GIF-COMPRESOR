@echo off
chcp 65001 >nul 2>&1
title GIF Compressor

echo.
echo  =========================================
echo   GIF Compressor - uruchamianie...
echo  =========================================
echo.

cd /d "%~dp0gif-app"

REM Sprawdz czy gifsicle jest dostepne
where gifsicle >nul 2>&1
if errorlevel 1 (
  echo  [!] gifsicle nie znaleziono w PATH.
  echo  [!] Upewnij sie ze gifsicle.exe jest w PATH lub w folderze gif-app.
  echo.
)

start "" http://localhost:5050

python app.py

pause
