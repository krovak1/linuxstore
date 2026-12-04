#!/usr/bin/env bash
# Spuštění Linux Store přímo ze zdrojových kódů (cesty k souborům mohou být relativní)
DIR="$(dirname "$(readlink -f "$0")")"
if ! python3 -c "import PyQt6.QtWidgets" 2>/dev/null; then
    echo "Chybí PyQt6. Instalace:"
    echo "  Fedora:  sudo dnf install python3-pyqt6"
    echo "  openSUSE: sudo zypper install python3-PyQt6"
    echo "  Debian/Ubuntu: sudo apt install python3-pyqt6"
    echo "  Arch/Manjaro:  sudo pacman -S python-pyqt6"
    exit 1
fi
PYTHONPATH="$DIR" exec python3 -m linuxstore "$@"
