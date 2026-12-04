"""Spouštěcí soubor pro PyInstaller (WinStore.exe)."""
import sys
from linuxstore.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
