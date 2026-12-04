#!/usr/bin/env bash
# Sestaví .deb (Debian / Ubuntu / Kubuntu / KDE Neon)
set -e
cd "$(dirname "$(readlink -f "$0")")"
VER=$(python3 -c "from linuxstore.core import VERSION; print(VERSION)")
R="$PWD/build/deb/linuxstore_${VER}_all"
rm -rf "$R"; mkdir -p "$R/DEBIAN" "$R/opt/linuxstore" "$R/usr/bin"
cp -r linuxstore "$R/opt/linuxstore/"
find "$R" -name __pycache__ -prune -exec rm -rf {} +
printf '#!/bin/sh\nPYTHONPATH=/opt/linuxstore exec python3 -m linuxstore "$@"\n' > "$R/usr/bin/linuxstore"
chmod 755 "$R/usr/bin/linuxstore"
install -Dm644 data/linuxstore.desktop "$R/usr/share/applications/linuxstore.desktop"
install -Dm644 data/linuxstore.svg "$R/usr/share/icons/hicolor/scalable/apps/linuxstore.svg"
cat > "$R/DEBIAN/control" <<C
Package: linuxstore
Version: $VER
Section: admin
Priority: optional
Architecture: all
Depends: python3, python3-pyqt6, policykit-1 | polkitd, xdg-utils
Recommends: flatpak, appstream, python3-yaml, zstd
Suggests: alien
Maintainer: Marek Chromy <marekchromy@seznam.cz>
Description: Linux Store - obchod s aplikacemi
 Flatpak, Snap, AppImage, systemove balicky a webove aplikace v jednom GUI.
C
printf '#!/bin/sh\nupdate-desktop-database -q /usr/share/applications 2>/dev/null || true\n' > "$R/DEBIAN/postinst"
chmod 755 "$R/DEBIAN/postinst"
mkdir -p dist
dpkg-deb --build --root-owner-group "$R" dist/
echo "Hotovo: $(ls dist/*.deb)"
