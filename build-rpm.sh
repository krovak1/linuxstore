#!/usr/bin/env bash
# Sestaví noarch RPM (Fedora / openSUSE). Vyžaduje: rpm-build
set -e
cd "$(dirname "$(readlink -f "$0")")"
VER=$(python3 -c "from linuxstore.core import VERSION; print(VERSION)")
TOP="$PWD/build/rpm"
rm -rf "$TOP"; mkdir -p "$TOP"/{SOURCES,SPECS,BUILD,RPMS,SRPMS}
tar --exclude=build --exclude=dist --exclude=__pycache__ --exclude=.git \
    --transform "s,^\.,linuxstore-$VER," -czf "$TOP/SOURCES/linuxstore-$VER.tar.gz" .
sed "s/@VERSION@/$VER/" packaging/linuxstore.spec > "$TOP/SPECS/linuxstore.spec"
rpmbuild --define "_topdir $TOP" -bb "$TOP/SPECS/linuxstore.spec"
mkdir -p dist && cp "$TOP"/RPMS/noarch/*.rpm dist/
echo "Hotovo: $(ls dist/*.rpm)"
