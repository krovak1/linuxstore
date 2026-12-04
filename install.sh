#!/usr/bin/env bash
# Instalace Linux Store do systému (/opt/linuxstore) – spusťte se sudo
set -e
cd "$(dirname "$(readlink -f "$0")")"
if [ "$(id -u)" -ne 0 ]; then exec sudo "$0" "$@"; fi
PREFIX=/opt/linuxstore
rm -rf "$PREFIX"
mkdir -p "$PREFIX"
cp -r linuxstore "$PREFIX/"
install -Dm755 /dev/stdin /usr/bin/linuxstore <<'L'
#!/bin/sh
PYTHONPATH=/opt/linuxstore exec python3 -m linuxstore "$@"
L
install -Dm644 data/linuxstore.desktop /usr/share/applications/linuxstore.desktop
install -Dm644 data/linuxstore.svg /usr/share/icons/hicolor/scalable/apps/linuxstore.svg
gtk-update-icon-cache -q /usr/share/icons/hicolor 2>/dev/null || true
update-desktop-database -q /usr/share/applications 2>/dev/null || true
# otevírání balíčků dvojklikem (pro uživatele, který spustil sudo)
if [ -n "$SUDO_USER" ]; then
  sudo -u "$SUDO_USER" xdg-mime default linuxstore.desktop application/x-rpm application/x-redhat-package-manager \
    application/vnd.debian.binary-package application/x-deb application/vnd.flatpak.ref application/vnd.flatpak \
    application/vnd.snap 2>/dev/null || true
fi
# závislosti
if command -v dnf >/dev/null; then dnf install -y python3-pyqt6 python3-pyyaml appstream-data || true
elif command -v apt-get >/dev/null; then apt-get install -y python3-pyqt6 python3-yaml appstream || true
elif command -v pacman >/dev/null; then pacman -S --needed --noconfirm python-pyqt6 python-yaml archlinux-appstream-data || true
elif command -v zypper >/dev/null; then zypper -n install python3-PyQt6 python3-PyYAML xdg-utils || true
elif command -v rpm-ostree >/dev/null; then echo "Fedora Atomic: rpm-ostree install python3-pyqt6 (vyžaduje restart)"
fi
echo "Linux Store nainstalován – spusťte 'linuxstore' nebo z nabídky aplikací."
