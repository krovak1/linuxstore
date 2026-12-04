#!/usr/bin/env bash
if [ "$(id -u)" -ne 0 ]; then exec sudo "$0" "$@"; fi
rm -rf /opt/linuxstore /usr/bin/linuxstore /usr/share/applications/linuxstore.desktop \
       /usr/share/icons/hicolor/scalable/apps/linuxstore.svg
echo "Linux Store odinstalován (uživatelská data: ~/.config/linuxstore, ~/.local/share/linuxstore)."
