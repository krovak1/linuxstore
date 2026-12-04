#!/usr/bin/env bash
# Sestaví balíček pro Arch / Manjaro (makepkg)
set -e
cd "$(dirname "$(readlink -f "$0")")/packaging"
makepkg -f --nodeps --noconfirm   # závislosti řeší až pacman -U při instalaci
mkdir -p ../dist && mv -f ./*.pkg.tar.* ../dist/
echo "Hotovo: $(ls ../dist/*.pkg.tar.*)"
