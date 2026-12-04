#!/usr/bin/env bash
# Sestaví všechny balíčky, které jdou na tomto systému sestavit
cd "$(dirname "$(readlink -f "$0")")"
command -v rpmbuild >/dev/null && ./build-rpm.sh
command -v dpkg-deb >/dev/null && ./build-deb.sh
command -v makepkg  >/dev/null && ./build-arch.sh
ls -l dist 2>/dev/null
