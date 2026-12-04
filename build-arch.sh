#!/usr/bin/env bash
# Sestaví balíček pro Arch / Manjaro (makepkg)
set -e
cd "$(dirname "$(readlink -f "$0")")/packaging"
makepkg -f
mkdir -p ../dist && mv -f ./*.pkg.tar.* ../dist/
echo "Hotovo: $(ls ../dist/*.pkg.tar.*)"
