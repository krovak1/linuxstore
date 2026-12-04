"""AppImage – katalog AppImageHub, stahování z GitHub Releases, integrace do menu."""
import os
import re
import json
import shutil
import platform
import urllib.request
from .base import Backend, Op
from ..core import (AppEntry, normalize_categories, cached_get, http_json, http_get, USER_AGENT,
                    DATA_DIR, APPS_DIR, write_desktop_file, launch_detached, load_json, save_json,
                    safe_id)

FEED = "https://appimage.github.io/feed.json"
DB = "https://appimage.github.io/database/"
REGISTRY = os.path.join(DATA_DIR, "appimages.json")
ICONS = os.path.join(DATA_DIR, "icons")

_ARCH = platform.machine().lower()
_ARCH_OK = {"x86_64": ("x86_64", "amd64", "x64"), "aarch64": ("aarch64", "arm64")}.get(_ARCH, (_ARCH,))
_ARCH_BAD = ("aarch64", "arm64", "armhf", "armv7", "i386", "i686", "x86.app") if _ARCH == "x86_64" \
    else ("x86_64", "amd64", "i386", "i686")


class AppImageBackend(Backend):
    id = "appimage"
    label = "AppImage"
    color = "#2fb67c"

    def origins(self):
        return ["AppImageHub", "místní"]

    def _reg(self):
        return load_json(REGISTRY, {})

    # ------------------------------------------------------------ katalog
    def load_catalog(self, log=print):
        try:
            feed = json.loads(cached_get(FEED, "appimagehub.json", 86400))
        except Exception as e:
            log(f"AppImageHub: nelze stáhnout katalog ({e})")
            return []
        apps = []
        for it in feed.get("items", []):
            name = it.get("name")
            if not name:
                continue
            gh, dl = "", ""
            for l in it.get("links", []) or []:
                if l.get("type") == "GitHub":
                    gh = l.get("url", "")
                elif l.get("type") == "Download":
                    dl = l.get("url", "")
            icons = it.get("icons") or []
            authors = it.get("authors") or []
            desc = it.get("description") or ""
            summary = re.sub(r"<[^>]+>", "", desc).strip().split("\n")[0][:160]
            apps.append(AppEntry(
                backend=self.id, id=safe_id(name), name=name, summary=summary,
                description=desc if "<" in desc else f"<p>{desc}</p>",
                icon=DB + icons[0] if icons else "",
                categories=normalize_categories(it.get("categories") or []),
                developer=authors[0].get("name", "") if authors else "",
                license=it.get("license") or "",
                homepage=(f"https://github.com/{gh}" if gh else dl),
                origin="AppImageHub",
                screenshots=[DB + s for s in (it.get("screenshots") or [])][:6],
                extra={"github": gh, "download": dl}))
        log(f"AppImageHub: {len(apps)} aplikací")
        return apps

    def installed(self):
        res = {}
        for app_id, r in self._reg().items():
            if not os.path.exists(r.get("path", "")):
                continue
            res[app_id] = AppEntry(
                backend=self.id, id=app_id, name=r.get("name", app_id), version=r.get("version", ""),
                icon=r.get("icon", ""), origin=r.get("origin", "AppImageHub"),
                summary=r.get("path", ""), extra={"github": r.get("github", ""), "path": r["path"]})
        return res

    def updates(self):
        ups = {}
        for app_id, r in self._reg().items():
            if not r.get("github") or not r.get("version"):
                continue
            try:
                tag, _ = self._find_asset(r["github"])
                if tag and tag != r["version"]:
                    ups[app_id] = tag
            except Exception:
                pass
        return ups

    # ------------------------------------------------------------ GitHub
    def _find_asset(self, repo):
        hdr = {"Accept": "application/vnd.github+json"}
        if os.environ.get("GITHUB_TOKEN"):
            hdr["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
        releases = []
        try:
            releases.append(http_json(f"https://api.github.com/repos/{repo}/releases/latest", headers=hdr))
        except Exception:
            pass
        if not releases or not any(self._pick(r) for r in releases):
            try:
                releases = http_json(f"https://api.github.com/repos/{repo}/releases?per_page=10", headers=hdr)
            except Exception:
                releases = releases or []
        for rel in releases:
            a = self._pick(rel)
            if a:
                return rel.get("tag_name", ""), a
        return None, None

    def _pick(self, rel):
        cands = [a for a in rel.get("assets", []) if a.get("name", "").lower().endswith(".appimage")]
        if not cands:
            return None
        good = [a for a in cands if any(k in a["name"].lower() for k in _ARCH_OK)]
        if good:
            return good[0]
        neutral = [a for a in cands if not any(k in a["name"].lower() for k in _ARCH_BAD)]
        return neutral[0] if neutral else None

    # ------------------------------------------------------------ operace
    def install(self, app):
        def job(log, progress):
            repo = app.extra.get("github")
            if not repo:
                raise RuntimeError("Aplikace nemá GitHub vydání – otevřete stránku ke stažení: "
                                   + (app.extra.get("download") or app.homepage))
            log(f"Hledám poslední vydání v {repo}…")
            tag, asset = self._find_asset(repo)
            if not asset:
                raise RuntimeError("V posledních vydáních nebyl nalezen AppImage pro tuto architekturu.")
            target_dir = os.path.expanduser(self.config["appimage_dir"])
            os.makedirs(target_dir, exist_ok=True)
            path = os.path.join(target_dir, f"{safe_id(app.name)}.AppImage")
            url = asset["browser_download_url"]
            log(f"Stahuji {asset['name']} ({tag})…")
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as r, open(path + ".part", "wb") as f:
                total = int(r.headers.get("Content-Length") or asset.get("size") or 0)
                done = 0
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if total:
                        progress(int(done * 100 / total))
            os.replace(path + ".part", path)
            os.chmod(path, 0o755)
            icon = self._save_icon(app)
            self._integrate(app.id, app.name, path, icon, app.summary, app.categories)
            reg = self._reg()
            reg[app.id] = {"name": app.name, "path": path, "version": tag, "github": repo,
                           "icon": icon, "origin": "AppImageHub"}
            save_json(REGISTRY, reg)
            log(f"Nainstalováno do {path}")
        return Op(f"Instalace {app.name} (AppImage)", func=job, backend=self.id)

    def _save_icon(self, app):
        if not app.icon:
            return "application-x-executable"
        os.makedirs(ICONS, exist_ok=True)
        if app.icon.startswith("http"):
            try:
                p = os.path.join(ICONS, f"appimage-{app.id}.png")
                with open(p, "wb") as f:
                    f.write(http_get(app.icon))
                return p
            except Exception:
                return "application-x-executable"
        return app.icon

    def _integrate(self, app_id, name, path, icon, comment="", cats=None):
        desk = os.path.join(APPS_DIR, f"linuxstore-appimage-{app_id}.desktop")
        write_desktop_file(desk, name, f'"{path}" %U', icon, comment)

    def import_local_op(self, path):
        def job(log, progress):
            name = os.path.basename(path)
            name = re.sub(r"(?i)[-_.]?(x86_64|amd64|aarch64|arm64)?\.appimage$", "", name)
            name = re.sub(r"[-_]v?\d[\w.]*$", "", name) or name
            app_id = "local-" + safe_id(name)
            target_dir = os.path.expanduser(self.config["appimage_dir"])
            os.makedirs(target_dir, exist_ok=True)
            dest = os.path.join(target_dir, os.path.basename(path))
            if os.path.abspath(dest) != os.path.abspath(path):
                log(f"Kopíruji do {dest}…")
                shutil.copy2(path, dest)
            os.chmod(dest, 0o755)
            self._integrate(app_id, name, dest, "application-x-executable")
            reg = self._reg()
            reg[app_id] = {"name": name, "path": dest, "version": "", "github": "",
                           "icon": "application-x-executable", "origin": "místní"}
            save_json(REGISTRY, reg)
            log(f"{name} integrován do menu.")
        return Op(f"Import AppImage {os.path.basename(path)}", func=job, backend=self.id)

    def remove(self, app):
        def job(log, progress):
            reg = self._reg()
            r = reg.pop(app.id, None)
            if r:
                for p in (r.get("path"), os.path.join(APPS_DIR, f"linuxstore-appimage-{app.id}.desktop")):
                    if p and os.path.exists(p):
                        os.remove(p)
                        log(f"Smazáno {p}")
                if r.get("icon", "").startswith(ICONS) and os.path.exists(r["icon"]):
                    os.remove(r["icon"])
            save_json(REGISTRY, reg)
        return Op(f"Odebrání {app.name} (AppImage)", func=job, backend=self.id)

    def update(self, app):
        r = self._reg().get(app.id, {})
        if not r.get("github"):
            return None
        tmp = AppEntry(backend=self.id, id=app.id, name=r["name"], icon=r.get("icon", ""),
                       extra={"github": r["github"]})
        op = self.install(tmp)
        op.title = f"Aktualizace {app.name} (AppImage)"
        return op

    def launch(self, app):
        p = self._reg().get(app.id, {}).get("path")
        return bool(p) and launch_detached([p])
