@echo off
REM Sestaveni WinStore.exe (PyInstaller) + instalatoru WinStore-Setup.exe (NSIS) + portable zip
setlocal
cd /d "%~dp0"
python -m pip install --upgrade PyQt6 pyinstaller pillow || goto :err
python packaging\windows\make_ico.py || goto :err
for /f %%v in ('python -c "from linuxstore.core import VERSION; print(VERSION)"') do set VER=%%v
python -m PyInstaller --noconfirm --clean --windowed --name WinStore --icon data\linuxstore.ico ^
  --add-data "data;data" --hidden-import PyQt6.QtSvg --hidden-import PyQt6.QtNetwork winstore.py || goto :err
powershell -NoProfile -Command "Compress-Archive -Force -Path dist\WinStore\* -DestinationPath dist\WinStore-portable-%VER%.zip"
set NSIS=%ProgramFiles(x86)%\NSIS\makensis.exe
if not exist "%NSIS%" (
  echo NSIS nenalezen - instaluji pres winget...
  winget install -e --id NSIS.NSIS --accept-package-agreements --accept-source-agreements
)
if exist "%NSIS%" ("%NSIS%" /DVERSION=%VER% packaging\windows\installer.nsi || goto :err) else (echo NSIS chybi - instalator nevytvoren)
echo.
echo Hotovo: dist\WinStore\WinStore.exe, dist\WinStore-portable-%VER%.zip, dist\WinStore-Setup-%VER%.exe
pause
exit /b 0
:err
echo CHYBA pri sestaveni.
pause
exit /b 1
