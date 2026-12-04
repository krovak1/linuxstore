@echo off
REM Spusteni WinStore ze zdrojovych kodu (Windows 10/11, Python 3.10+)
cd /d "%~dp0"
python -c "import PyQt6.QtWidgets" 2>nul || (
  echo Instaluji PyQt6...
  python -m pip install --user PyQt6 || (echo Nainstalujte Python 3 z https://python.org nebo: winget install Python.Python.3.12 & pause & exit /b 1)
)
set PYTHONPATH=%~dp0
start "" pythonw -m linuxstore %*
