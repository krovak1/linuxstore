#!/usr/bin/env bash
# Nahraje Linux Store na GitHub (krovak1/linuxstore).
# GitHub Actions pak sestaví RPM, DEB a Arch balíček a vytvoří / aktualizuje Release v<verze z core.py>.
# Workflow (.github/workflows/build.yml) si skript v případě potřeby vytvoří sám.
# Hotové balíčky ze složky dist/ (RPM, DEB) nahraje rovnou do Release přes gh – hned, bez čekání.
set -e
cd "$(dirname "$(readlink -f "$0")")"
REPO="linuxstore"
USER_GH="krovak1"
VER=$(python3 -c "from linuxstore.core import VERSION; print(VERSION)")

# --- workflow pro sestavení balíčků (vždy aktuální verze)
mkdir -p .github/workflows
cat > .github/workflows/build.yml <<'WORKFLOW'
name: Sestavení balíčků

on:
  push:
    branches: [main]
  pull_request:
  workflow_dispatch:

permissions:
  contents: write

jobs:
  rpm:
    name: RPM (Fedora)
    runs-on: ubuntu-latest
    container: fedora:latest
    steps:
      - run: dnf install -y rpm-build python3 tar gzip git
      - uses: actions/checkout@v4
      - run: ./build-rpm.sh
      - uses: actions/upload-artifact@v4
        with: { name: rpm, path: dist/*.rpm }

  deb:
    name: DEB (Ubuntu/Debian)
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: ./build-deb.sh
      - uses: actions/upload-artifact@v4
        with: { name: deb, path: dist/*.deb }

  arch:
    name: Arch / Manjaro
    runs-on: ubuntu-latest
    container: archlinux:latest
    steps:
      - run: pacman -Syu --noconfirm --needed base-devel git
      - uses: actions/checkout@v4
      - name: makepkg (nesmí běžet jako root)
        run: |
          useradd -m builder
          chown -R builder "$GITHUB_WORKSPACE"
          su builder -c "cd '$GITHUB_WORKSPACE' && ./build-arch.sh"
      - uses: actions/upload-artifact@v4
        with: { name: arch, path: dist/*.pkg.tar.* }

  windows:
    name: Windows (WinStore)
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - name: Závislosti
        run: python -m pip install --upgrade PyQt6 pyinstaller pillow
      - name: Ikona
        run: python packaging/windows/make_ico.py
      - name: PyInstaller
        run: >
          python -m PyInstaller --noconfirm --clean --windowed --name WinStore
          --icon data/linuxstore.ico --add-data "data;data"
          --hidden-import PyQt6.QtSvg --hidden-import PyQt6.QtNetwork winstore.py
      - name: Instalátor (NSIS) + portable zip
        shell: pwsh
        run: |
          $v = python -c "from linuxstore.core import VERSION; print(VERSION)"
          Compress-Archive -Force -Path dist\WinStore\* -DestinationPath "dist\WinStore-portable-$v.zip"
          $nsis = "${env:ProgramFiles(x86)}\NSIS\makensis.exe"
          if (-not (Test-Path $nsis)) { choco install nsis -y --no-progress; }
          & $nsis "/DVERSION=$v" packaging\windows\installer.nsi
          if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
      - uses: actions/upload-artifact@v4
        with:
          name: windows
          path: |
            dist/WinStore-Setup-*.exe
            dist/WinStore-portable-*.zip

  release:
    name: Vydání (Release)
    needs: [rpm, deb, arch, windows]
    runs-on: ubuntu-latest
    # vydat i když selže jen některý balíček
    if: ${{ !cancelled() && github.event_name != 'pull_request' && (needs.rpm.result == 'success' || needs.deb.result == 'success' || needs.arch.result == 'success' || needs.windows.result == 'success') }}
    steps:
      - uses: actions/checkout@v4
      - name: Verze z linuxstore/core.py
        id: ver
        run: echo "v=$(python3 -c 'from linuxstore.core import VERSION; print(VERSION)')" >> "$GITHUB_OUTPUT"
      - uses: actions/download-artifact@v4
        with: { path: dist, merge-multiple: true }
      - uses: softprops/action-gh-release@v2
        with:
          tag_name: v${{ steps.ver.outputs.v }}
          name: Linux Store ${{ steps.ver.outputs.v }}
          target_commitish: ${{ github.sha }}
          make_latest: true
          overwrite_files: true
          files: dist/*
          body: |
            Balíčky Linux Store / WinStore ${{ steps.ver.outputs.v }}
            - **Fedora / RHEL / openSUSE:** `sudo dnf install ./linuxstore-*.noarch.rpm`
            - **Debian / Ubuntu / Kubuntu / Neon / Mint:** `sudo apt install ./linuxstore_*_all.deb`
            - **Arch / Manjaro:** `sudo pacman -U linuxstore-*.pkg.tar.zst`
            - **Windows 10/11 (WinStore – winget + Chocolatey):** `WinStore-Setup-*.exe`, nebo bez instalace `WinStore-portable-*.zip`
WORKFLOW

[ -d .git ] || git init -q -b main
[ -f .gitignore ] || printf '__pycache__/\nbuild/\ndist/\n*.pyc\n' > .gitignore

# --- napojení na GitHub (existující repozitář použije, jinak ho založí)
if ! git remote | grep -q origin; then
    if git ls-remote "https://github.com/$USER_GH/$REPO.git" >/dev/null 2>&1; then
        git remote add origin "https://github.com/$USER_GH/$REPO.git"
    elif command -v gh >/dev/null; then
        gh repo create "$USER_GH/$REPO" --public
        git remote add origin "https://github.com/$USER_GH/$REPO.git"
    else
        git remote add origin "git@github.com:$USER_GH/$REPO.git"
    fi
fi
command -v gh >/dev/null && gh auth setup-git >/dev/null 2>&1 || true

# --- navázat na historii na GitHubu (složka rozbalená ze zipu nemá společnou historii)
if git fetch -q origin main 2>/dev/null; then
    if ! git merge-base --is-ancestor origin/main HEAD 2>/dev/null; then
        git reset -q --soft origin/main      # soubory zůstanou, commit půjde nad GitHub
    fi
fi
git branch -M main
git add -A
git commit -q -m "Linux Store $VER – $(date '+%Y-%m-%d %H:%M')" || echo "(žádné změny k nahrání)"

if ! git push -u origin main 2>/tmp/linuxstore-push.log; then
    cat /tmp/linuxstore-push.log
    if grep -qi "workflow" /tmp/linuxstore-push.log && command -v gh >/dev/null; then
        echo ">>> Chybí oprávnění 'workflow' – doplňuji (otevře se prohlížeč)…"
        gh auth refresh -h github.com -s workflow
        gh auth setup-git
        git push -u origin main
    else
        echo "Push selhal – viz výpis výše."
        exit 1
    fi
fi

# --- Release s hotovými balíčky z dist/ (hned, bez čekání na Actions)
if command -v gh >/dev/null && ls dist/*"$VER"* >/dev/null 2>&1; then
    set +e
    if gh release view "v$VER" -R "$USER_GH/$REPO" >/dev/null 2>&1; then
        gh release upload "v$VER" dist/*"$VER"* -R "$USER_GH/$REPO" --clobber
    else
        gh release create "v$VER" dist/*"$VER"* -R "$USER_GH/$REPO" --target main \
            --title "Linux Store $VER" \
            --notes "Fedora / openSUSE: sudo dnf install ./linuxstore-$VER-1.noarch.rpm
Debian / Ubuntu / Kubuntu / Neon / Mint: sudo apt install ./linuxstore_${VER}_all.deb
Arch / Manjaro a Windows (WinStore): doplní GitHub Actions za pár minut"
    fi
    if [ $? -eq 0 ]; then
        echo "✔ Release v$VER: https://github.com/$USER_GH/$REPO/releases/tag/v$VER"
    else
        echo "⚠ Release přes gh se nepodařil (gh auth login?) – vytvoří ho GitHub Actions."
    fi
    set -e
elif ! command -v gh >/dev/null; then
    echo "(gh není nainstalován – Release vytvoří GitHub Actions; pro okamžitý Release: sudo dnf install gh && gh auth login)"
fi

echo
echo "✔ Nahráno. Balíčky se sestavují: https://github.com/$USER_GH/$REPO/actions"
echo "  Za 3–5 minut ke stažení:          https://github.com/$USER_GH/$REPO/releases/tag/v$VER"
command -v gh >/dev/null && gh run list -R "$USER_GH/$REPO" -L 3 2>/dev/null || true
