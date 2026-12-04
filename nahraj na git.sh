#!/usr/bin/env bash
# Nahraje projekt na GitHub (krovak1/linuxstore)
cd "$(dirname "$(readlink -f "$0")")"
REPO="${1:-linuxstore}"
USER_GH="krovak1"
if [ ! -d .git ]; then
    git init -b main
    cat > .gitignore <<G
__pycache__/
build/
dist/
*.pyc
G
fi
git add -A
git commit -m "${2:-Aktualizace $(date '+%Y-%m-%d %H:%M')}" || true
if ! git remote | grep -q origin; then
    if command -v gh >/dev/null; then
        gh repo create "$USER_GH/$REPO" --public --source=. --remote=origin --push && exit 0
    fi
    git remote add origin "git@github.com:$USER_GH/$REPO.git"
fi
git push -u origin main
