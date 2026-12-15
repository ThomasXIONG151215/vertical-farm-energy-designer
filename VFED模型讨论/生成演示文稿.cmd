@echo off
cd /d "%~dp0"
echo Building VFED deck from point copy file...
py build\build_deck.py
if errorlevel 1 (
  echo.
  echo Build failed. Check the point id or LaTeX error above and try again.
  pause
  exit /b 1
)
echo.
echo Done.
pause
