"""GitHub – aplikace z GitHub Releases (moje repozitáře krovak1 + libovolné přidané repozitáře/účty).

Linux: vybere .rpm / .deb / .pkg.tar.zst podle distribuce, jinak AppImage / Flatpak bundle.
Windows: instalátor .exe / .msi / .msix.
"""
import os
import re
import json
import time
import hashlib
import platform
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import concurrent.futures as cf
from .base import Backend, Op
from ..core import (AppEntry, IS_WIN, CACHE_DIR, DATA_DIR, USER_AGENT, load_json, save_json, http_get,
                    normalize_categories, open_url, log as flog)

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
REGISTRY = os.path.join(DATA_DIR, "github.json")
DL_DIR = os.path.join(CACHE_DIR, "github")
CACHE_TTL = 6 * 3600          # + podmíněné dotazy (ETag) – odpověď 304 se do limitu nepočítá
WEB = "https://github.com"
DEFAULT_SOURCES = ["krovak1"]

_M = platform.machine().lower()
_BAD_ARCH = (("aarch64", "arm64", "armhf", "armv7", "i386", "i686", "-x86.", "win32", "386")
             if _M in ("x86_64", "amd64") else ("x86_64", "amd64", "x64", "i386", "i686"))


def parse_source(text):
    """'krovak1', 'krovak1/linuxstore', 'https://github.com/krovak1/linuxstore(.git)' → 'owner' | 'owner/repo'."""
    t = (text or "").strip().rstrip("/")
    t = re.sub(r"^(https?://)?(www\.)?github\.com/", "", t)
    t = re.sub(r"\.git$", "", t)
    t = t.split("/releases")[0].split("/tree/")[0].split("?")[0].split("#")[0]
    parts = [p for p in t.split("/") if p]
    if not parts or not re.fullmatch(r"[A-Za-z0-9_.-]+", parts[0]):
        return None
    if len(parts) >= 2 and re.fullmatch(r"[A-Za-z0-9_.-]+", parts[1]):
        return f"{parts[0]}/{parts[1]}"
    return parts[0]


def guess_pkgname(asset, kind):
    n = asset
    if kind == "rpm":
        m = re.match(r"^(.+)-[^-]+-[^-]+\.[A-Za-z0-9_]+\.rpm$", n)
        return m.group(1) if m else n.split("-")[0]
    if kind == "deb":
        return n.split("_")[0]
    if kind == "pacman":
        m = re.match(r"^(.+)-[^-]+-[^-]+-[^-]+\.pkg\.tar\.\w+$", n)
        return m.group(1) if m else n.split("-")[0]
    return ""


def upstream(v):
    v = (v or "").strip()
    v = v.split(":", 1)[-1]
    return re.sub(r"^[vV]", "", v.split("-")[0])


class GithubBackend(Backend):
    id = "github"
    label = "GitHub"
    color = "#8b949e"

    def __init__(self, config):
        super().__init__(config)
        self.cat = {}            # key 'owner/repo' -> dict(asset, kind, tag, …)
        self._limited = False

    def origins(self):
        return list(self.sources())

    def sources(self):
        s = self.config["github_sources"]
        return DEFAULT_SOURCES if s is None else s

    # ------------------------------------------------------------ HTTP
    def _headers(self):
        h = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
        tok = (self.config["github_token"] or os.environ.get("GITHUB_TOKEN") or "").strip()
        if tok:
            h["Authorization"] = f"Bearer {tok}"
        return h

    def _api(self, path, ttl=CACHE_TTL):
        os.makedirs(DL_DIR, exist_ok=True)
        cf_ = os.path.join(DL_DIR, "api_" + hashlib.sha1(path.encode()).hexdigest() + ".json")
        ef = cf_ + ".etag"
        if os.path.exists(cf_) and time.time() - os.path.getmtime(cf_) < ttl:
            with open(cf_, encoding="utf-8") as f:
                return json.load(f)
        if self._limited and os.path.exists(cf_):
            with open(cf_, encoding="utf-8") as f:
                return json.load(f)
        if self._limited:
            raise RuntimeError("GitHub API limit")
        h = self._headers()
        if os.path.exists(cf_) and os.path.exists(ef):
            h["If-None-Match"] = open(ef, encoding="utf-8").read().strip()
        try:
            req = urllib.request.Request(API + path, headers=h)
            with urllib.request.urlopen(req, timeout=25) as r:
                data = json.loads(r.read().decode("utf-8"))
                etag = r.headers.get("ETag")
            with open(cf_, "w", encoding="utf-8") as f:
                json.dump(data, f)
            if etag:
                with open(ef, "w", encoding="utf-8") as f:
                    f.write(etag)
            return data
        except urllib.error.HTTPError as e:
            if e.code == 304 and os.path.exists(cf_):       # nezměněno – nepočítá se do limitu
                os.utime(cf_)
                with open(cf_, encoding="utf-8") as f:
                    return json.load(f)
            if e.code in (403, 429):
                self._limited = True
            if e.code == 404:
                return None
            if os.path.exists(cf_):             # starší kopie je lepší než nic
                with open(cf_, encoding="utf-8") as f:
                    return json.load(f)
            raise

    # ------------------------------------------------------------ záloha bez API (web GitHubu, bez limitu)
    def _web(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.geturl(), r.read().decode("utf-8", "replace")

    def _web_repos(self, owner):
        repos, seen = [], set()
        for page in range(1, 6):
            try:
                _u, html = self._web(f"{WEB}/{owner}?tab=repositories&page={page}")
            except Exception:
                break
            found = 0
            for tagm in re.finditer(r'<a\b[^>]*itemprop="name codeRepository"[^>]*>', html):
                hm = re.search(r'href="/' + re.escape(owner) + r'/([A-Za-z0-9_.-]+)"', tagm.group(0), re.I)
                if not hm:
                    continue
                name = hm.group(1)
                if name.lower() in seen:
                    continue
                seen.add(name.lower())
                found += 1
                repos.append({"full_name": f"{owner}/{name}", "name": name, "description": "",
                              "html_url": f"{WEB}/{owner}/{name}", "default_branch": "",
                              "owner": {"login": owner}, "_web": True})
            if not found:
                break
        return repos

    def _web_release(self, full):
        url, _ = self._web(f"{WEB}/{full}/releases/latest")
        m = re.search(r"/releases/tag/([^/?#]+)", url)
        if not m:
            return None
        tag = urllib.parse.unquote(m.group(1))
        _u, html = self._web(f"{WEB}/{full}/releases/expanded_assets/{urllib.parse.quote(tag)}")
        assets, seen = [], set()
        for a in re.finditer(r'href="(/' + re.escape(full) + r'/releases/download/[^"]+)"', html):
            path = a.group(1)
            name = urllib.parse.unquote(path.rsplit("/", 1)[-1])
            if name in seen:
                continue
            seen.add(name)
            assets.append({"name": name, "browser_download_url": WEB + path, "size": 0})
        return {"tag_name": tag, "assets": assets, "body": "", "html_url": f"{WEB}/{full}/releases/tag/{tag}"}

    # ------------------------------------------------------------ výběr souboru z vydání
    def _kind(self, name):
        n = name.lower()
        if n.endswith(".src.rpm") or any(b in n for b in _BAD_ARCH):
            return None
        if IS_WIN:
            if n.endswith(".msi"):
                return "msi"
            if n.endswith(".exe"):
                return "exe"
            if n.endswith((".msix", ".msixbundle", ".appx")):
                return "msix"
            return None
        if n.endswith(".rpm"):
            return "rpm"
        if n.endswith(".deb"):
            return "deb"
        if re.search(r"\.pkg\.tar\.(zst|xz)$", n):
            return "pacman"
        if n.endswith(".appimage"):
            return "appimage"
        if n.endswith(".flatpak"):
            return "flatpak"
        return None

    def _pick_asset(self, assets):
        if IS_WIN:
            def score(a):
                n = a["name"].lower()
                k = self._kind(a["name"])
                return (0 if ("setup" in n or "install" in n) and k == "exe" else 1 if k == "msi" else
                        2 if k == "exe" else 3)
        else:
            from .pkgfile import detect_pm
            pm = detect_pm()
            order = {"dnf": ["rpm"], "zypper": ["rpm"], "rpm-ostree": ["rpm"], "apt": ["deb"],
                     "pacman": ["pacman"]}.get(pm, []) + ["appimage", "flatpak"]

            def score(a):
                k = self._kind(a["name"])
                return order.index(k) if k in order else 99
        cand = [a for a in assets if self._kind(a["name"])]
        cand.sort(key=score)
        if not cand or (not IS_WIN and score(cand[0]) == 99):
            return None
        return cand[0]

    # ------------------------------------------------------------ katalog
    def _repos_of(self, owner):
        repos, page = [], 1
        try:
            while page < 6:
                data = self._api(f"/users/{owner}/repos?per_page=100&sort=pushed&page={page}") or []
                if not isinstance(data, list):
                    break
                repos += data
                if len(data) < 100:
                    break
                page += 1
        except Exception as e:  # noqa
            flog(f"github repos {owner} přes API: {e} – zkouším web")
            repos = self._web_repos(owner)
        return [r for r in repos if not r.get("fork") and not r.get("archived")]

    def _source_method(self, full, branch):
        """Metoda sestavení ze zdrojů (cache 1 den, zjišťuje se přes raw – mimo limit API)."""
        from . import source
        cf_ = os.path.join(DL_DIR, "source_methods.json")
        cache = load_json(cf_, {})
        key = f"{full}@{branch}"
        hit = cache.get(key)
        if hit and time.time() - hit.get("t", 0) < 86400:
            return hit.get("m")
        m = source.detect_remote(full, branch) or (source.detect_remote(full, "master")
                                                   if branch == "main" else None)
        cache = load_json(cf_, {})
        cache[key] = {"m": m, "t": time.time()}
        save_json(cf_, cache)
        return m

    def _repo_entry(self, repo, origin):
        full = repo["full_name"]
        rel = None
        try:
            rels = self._api(f"/repos/{full}/releases?per_page=5") or []     # jeden dotaz na repozitář
            rel = next((r for r in rels if r.get("assets") and not r.get("draft") and not r.get("prerelease")),
                       None) or next((r for r in rels if r.get("assets") and not r.get("draft")), None)
        except Exception as e:  # noqa
            flog(f"github releases {full} přes API: {e} – zkouším web")
            try:
                rel = self._web_release(full)
            except Exception:
                rel = None
        mode = self.config["github_mode"] or "fallback"      # binary | fallback | source
        branch = repo.get("default_branch") or "main"
        asset = self._pick_asset(rel["assets"]) if rel and mode != "source" else None
        if asset:
            kind = self._kind(asset["name"])
            tag = rel.get("tag_name", "")
            info = {"full": full, "asset": asset["name"], "url": asset["browser_download_url"],
                    "size": asset.get("size", 0), "kind": kind, "tag": tag, "version": upstream(tag),
                    "pkgname": guess_pkgname(asset["name"], kind), "branch": branch,
                    "notes": rel.get("body") or "", "release_url": rel.get("html_url", "")}
        else:
            # bez hotového balíčku → sestavení ze zdrojových kódů (Linux, všechny distribuce)
            if IS_WIN or mode == "binary":
                return None
            from . import source
            method = self._source_method(full, branch)
            if not method:
                return None
            tag = (rel or {}).get("tag_name", "")
            pushed = (repo.get("pushed_at") or "")[:10]
            kind = "source"
            info = {"full": full, "asset": f"zdrojový kód ({source.LABEL[method]})",
                    "url": source.tarball_url(full, tag=tag or None, branch=branch), "size": 0, "kind": kind,
                    "method": method, "tag": tag or branch, "version": upstream(tag) if tag else
                    (pushed.replace("-", ".") if pushed else "git"),
                    "pkgname": "", "branch": branch, "notes": (rel or {}).get("body") or "",
                    "release_url": (rel or {}).get("html_url", "")}
            asset = {"name": info["asset"]}
        self.cat[full] = info
        topics = repo.get("topics") or []
        lang = repo.get("language") or ""
        name = self._pretty(repo["name"])
        if IS_WIN:      # na Windows se aplikace jmenuje podle instalátoru (WinStore-Setup-… → WinStore)
            base = re.split(r"[-_ ](setup|install|x64|win|\d)", asset["name"], flags=re.I)[0]
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9 .+]{2,}", base):
                name = base
        return AppEntry(
            backend=self.id, id=full, name=name,
            summary=repo.get("description") or f"{full} · {asset['name']}",
            description="", icon=self._icon(full, repo["name"], info["branch"]),
            categories=normalize_categories(topics + ([lang] if lang else [])),
            version=info["version"], developer=repo.get("owner", {}).get("login", ""),
            homepage=repo.get("homepage") or repo.get("html_url", ""), license=(repo.get("license") or {}).get("spdx_id") or "",
            origin=origin, size=info["size"],
            extra={"asset": asset["name"], "kind": kind, "stars": repo.get("stargazers_count", 0),
                   "pop_raw": repo.get("stargazers_count", 0),
                   "repo_url": repo.get("html_url", ""), "pkgname": info["pkgname"]})

    @staticmethod
    def _pretty(name):
        if name.islower() and ("-" in name or "_" in name):
            return " ".join(w.capitalize() for w in re.split(r"[-_]", name))
        return name

    def _icon(self, full, name, branch):
        """Ikona z repozitáře podle obvyklých cest (raw.githubusercontent – nepočítá se do limitu API)."""
        cache = load_json(os.path.join(DL_DIR, "icons.json"), {})
        hit = cache.get(full)
        if hit is not None and time.time() - hit.get("t", 0) < 7 * 86400:
            return hit.get("url", "")
        low = name.lower()
        cands = [f"data/{low}.svg", f"data/{low}.png", f"data/{name}.svg", f"data/{name}.png", "data/icon.svg",
                 "data/icon.png", f"{low}.svg", f"{low}.png", "icon.svg", "icon.png", "assets/icon.png",
                 "assets/icon.svg", f"resources/{low}.png", "resources/icon.png", f"icons/{low}.svg",
                 f"icons/{low}.png", "app/src/main/res/mipmap-xxxhdpi/ic_launcher.png", "logo.png", "logo.svg"]
        url = ""
        branches = [branch] if branch not in ("main", "") else ["main", "master"]
        for c in [f"{b}/{c}" for b in branches for c in cands]:
            u = f"{RAW}/{full}/{c}"
            try:
                req = urllib.request.Request(u, method="HEAD", headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=8) as r:
                    if r.status == 200:
                        url = u
                        break
            except Exception:
                continue
        cache = load_json(os.path.join(DL_DIR, "icons.json"), {})
        cache[full] = {"url": url, "t": time.time()}
        save_json(os.path.join(DL_DIR, "icons.json"), cache)
        return url

    def load_catalog(self, log=print):
        self._limited = False
        self.cat = {}
        jobs = []
        for src in self.sources():
            src = parse_source(src)
            if not src:
                continue
            try:
                if "/" in src:
                    try:
                        repo = self._api(f"/repos/{src}")
                    except Exception:
                        o, n = src.split("/", 1)
                        repo = {"full_name": src, "name": n, "description": "", "html_url": f"{WEB}/{src}",
                                "default_branch": "", "owner": {"login": o}, "_web": True}
                    if repo:
                        jobs.append((repo, src))
                    else:
                        log(f"GitHub: repozitář {src} nenalezen")
                else:
                    jobs += [(r, src) for r in self._repos_of(src)]
            except Exception as e:  # noqa
                flog(f"github {src}: {e}")
                log(f"GitHub {src}: {e}")
        uniq, seen = [], set()
        for repo, origin in jobs:                      # stejný repozitář z více zdrojů jen jednou
            k = repo["full_name"].lower()
            if k not in seen:
                seen.add(k)
                uniq.append((repo, origin))
        jobs = uniq
        apps = []
        with cf.ThreadPoolExecutor(max_workers=6) as ex:
            for res in ex.map(lambda j: self._safe_entry(*j), jobs):
                if res:
                    apps.append(res)
        if self._limited:
            log("GitHub: limit API vyčerpán – data načtena z webu GitHubu (token v Nastavení limit zvýší)")
        log(f"GitHub: {len(apps)} aplikací z {len(jobs)} repozitářů")
        return apps

    def _safe_entry(self, repo, origin):
        try:
            return self._repo_entry(repo, origin)
        except Exception as e:  # noqa
            flog(f"github repo {repo.get('full_name')}: {e}")
            return None

    # ------------------------------------------------------------ nainstalováno / aktualizace
    def _reg(self):
        return load_json(REGISTRY, {})

    def _installed_version(self, full, info):
        reg = self._reg().get(full)
        if reg and reg.get("method"):                      # instalováno ze zdrojových kódů
            if reg.get("kind") in ("rpm", "deb", "pacman") and reg.get("pkgname"):
                from .pkgfile import installed_version
                return reg["version"] if installed_version({"name": reg["pkgname"], "type": reg["kind"]}) else ""
            return reg.get("version", "")
        kind = info["kind"] if info else (reg or {}).get("kind")
        if kind == "source":
            return ""
        if kind in ("rpm", "deb", "pacman"):
            from .pkgfile import installed_version
            name = (reg or {}).get("pkgname") or (info or {}).get("pkgname")
            return installed_version({"name": name, "type": kind}) if name else ""
        if kind == "appimage":
            return reg.get("version", "") if reg and os.path.exists(reg.get("path", "")) else ""
        if IS_WIN:
            v = self._win_installed(full, info)
            if v:
                return v
        return reg.get("version", "") if reg else ""

    def _win_names(self, full, info):
        names = {full.split("/")[1].lower()}
        if info:
            base = re.split(r"[-_ ](setup|install|portable|x64|win|\d)", info["asset"], flags=re.I)[0]
            names.add(base.lower())
        return names

    def _win_installed(self, full, info):
        try:
            import winreg
        except ImportError:
            return ""
        names = self._win_names(full, info)
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for sub in (r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
                        r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
                try:
                    k = winreg.OpenKey(root, sub)
                except OSError:
                    continue
                for i in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        sk = winreg.OpenKey(k, winreg.EnumKey(k, i))
                        dn = str(winreg.QueryValueEx(sk, "DisplayName")[0]).lower()
                        if dn in names or dn.replace(" ", "") in names:
                            try:
                                return str(winreg.QueryValueEx(sk, "DisplayVersion")[0]) or "?"
                            except OSError:
                                return "?"
                    except OSError:
                        continue
        return ""

    def _win_uninstall_cmd(self, full, info):
        import winreg
        names = self._win_names(full, info)
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for sub in (r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
                        r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
                try:
                    k = winreg.OpenKey(root, sub)
                except OSError:
                    continue
                for i in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        sk = winreg.OpenKey(k, winreg.EnumKey(k, i))
                        dn = str(winreg.QueryValueEx(sk, "DisplayName")[0]).lower()
                        if dn in names or dn.replace(" ", "") in names:
                            for val in ("QuietUninstallString", "UninstallString"):
                                try:
                                    return str(winreg.QueryValueEx(sk, val)[0])
                                except OSError:
                                    pass
                    except OSError:
                        continue
        return None

    def installed(self):
        res = {}
        for full, info in self.cat.items():
            v = self._installed_version(full, info)
            if v:
                res[full] = None
                self._iv = getattr(self, "_iv", {})
                self._iv[full] = v
        for full, r in self._reg().items():           # nainstalované, které už nejsou v katalogu
            if full not in self.cat and self._installed_version(full, None):
                res[full] = AppEntry(backend=self.id, id=full, name=self._pretty(full.split("/")[1]),
                                     version=r.get("version", ""), origin=full.split("/")[0],
                                     summary=r.get("asset", ""), extra={"kind": r.get("kind")})
        return res

    def installed_version(self, full):
        return getattr(self, "_iv", {}).get(full, "")

    def updates(self):
        from .pkgfile import vercmp
        ups = {}
        for full, v in getattr(self, "_iv", {}).items():
            info = self.cat.get(full)
            if info and v != "?" and vercmp(info["version"], upstream(v)) > 0:
                ups[full] = info["version"]
        return ups

    # ------------------------------------------------------------ detail
    def details(self, app):
        info = self.cat.get(app.id)
        if not info:
            return None
        md = ""
        for br in dict.fromkeys([info["branch"], "main", "master"]):
            for name in ("README.md", "readme.md", "Readme.md"):
                try:
                    md = http_get(f"{RAW}/{app.id}/{br}/{name}", timeout=15).decode("utf-8", "replace")
                    info["branch"] = br
                    break
                except Exception:
                    continue
            if md:
                break
        shots = []
        for m in re.finditer(r"!\[[^\]]*\]\(([^)\s]+)", md):
            u = m.group(1)
            if not u.startswith("http"):
                u = f"{RAW}/{app.id}/{info['branch']}/{u.lstrip('./')}"
            if re.search(r"\.(png|jpe?g|webp|gif)(\?|$)", u, re.I) and "badge" not in u and "shields.io" not in u:
                shots.append(u)
        notes = info.get("notes", "")
        full_md = (md or (app.summary or "")) + (f"\n\n---\n\n### Novinky ve verzi {info['tag']}\n\n{notes}" if notes else "")
        full_md += f"\n\nSoubor: `{info['asset']}`"
        return {"description_md": full_md, "screenshots": shots[:6]}

    # ------------------------------------------------------------ operace
    def _download(self, info, log, progress):
        os.makedirs(DL_DIR, exist_ok=True)
        path = os.path.join(DL_DIR, info["asset"])
        log(f"Stahuji {info['asset']} ({info['tag']})…")
        req = urllib.request.Request(info["url"], headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=60) as r, open(path + ".part", "wb") as f:
            total = int(r.headers.get("Content-Length") or info.get("size") or 0)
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
        progress(-1)
        return path

    @staticmethod
    def _run_stream(cmd, log):
        log("$ " + " ".join(cmd))
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             creationflags=0x08000000 if os.name == "nt" else 0)
        for raw in iter(p.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            if line:
                log(line)
        if p.wait() != 0:
            raise RuntimeError(f"Příkaz skončil s kódem {p.returncode}")

    def _install_file(self, path, info, log, progress):
        if IS_WIN:
            from .winfile import install_op
            op = install_op(path)
            if not op:
                raise RuntimeError("Nepodporovaný typ instalátoru.")
            op.func(log, progress)
            return
        from . import pkgfile
        pi = pkgfile.inspect(path)
        if not pi["compatible"]:
            raise RuntimeError(f"Balíček nelze nainstalovat: {pi['reason']}")
        if pi["name"]:
            info["pkgname"] = pi["name"]
        if info["kind"] == "appimage":
            from .appimage import AppImageBackend
            AppImageBackend(self.config).import_local_op(path).func(log, progress)
            return
        scope = self.config["flatpak_scope"]
        for op, _b, _i in pkgfile.install_ops([pi], "user" if scope == "user" else "system"):
            if op.cmd:
                self._run_stream(op.cmd, log)
            else:
                op.func(log, progress)

    def _install_built(self, paths, log, progress):
        """Nainstaluje balíčky vzniklé sestavením (RPM/DEB) – i přeinstalace stejné verze."""
        from . import pkgfile
        infos = [pkgfile.inspect(p) for p in paths]
        bad = [i for i in infos if not i["compatible"]]
        if bad:
            raise RuntimeError(f"Sestavený balíček nelze nainstalovat: {bad[0]['reason']}")
        for op, _b, _i in pkgfile.install_ops(infos):
            if op.cmd:
                self._run_stream(op.cmd, log)
            else:
                op.func(log, progress)
        return [i["name"] for i in infos]

    def install_source(self, app, info=None):
        """Sestavení a instalace ze zdrojových kódů (i u aplikací, které mají hotový balíček)."""
        from . import source
        base = info or self.cat.get(app.id)
        if not base or IS_WIN:
            return None
        info = dict(base)
        if info.get("kind") != "source":
            info.update(kind="source", url=source.tarball_url(app.id, tag=info.get("tag") or None,
                                                                branch=info.get("branch")))

        def job(log, progress):
            srcdir = source.fetch(app.id, info["url"], log, progress)
            method, workdir = source.detect_local(srcdir)
            if not method:
                raise RuntimeError("V repozitáři jsem nenašel žádný známý způsob sestavení "
                                   "(PKGBUILD, build-rpm.sh, meson, cmake, configure, Cargo, pyproject, go, Makefile).")
            log(f"Způsob sestavení: {source.LABEL[method]}")
            res = source.build_and_install(method, workdir, log, progress,
                                           lambda paths: self._install_built(paths, log, progress))
            reg = self._reg()
            reg[app.id] = {"version": info["version"], "tag": info.get("tag", ""), "kind": res["kind"],
                           "pkgname": res.get("pkgname", ""), "method": method, "srcdir": workdir,
                           "uninstall": res.get("uninstall"), "asset": f"zdrojový kód ({source.LABEL[method]})"}
            save_json(REGISTRY, reg)
            if res.get("note"):
                log(res["note"])
            log(f"✔ {app.name} sestaveno a nainstalováno ze zdrojových kódů")
        return Op(f"Sestavení ze zdrojů: {app.name} {info['version']} (GitHub)", func=job, backend=self.id)

    def install(self, app):
        info = self.cat.get(app.id)
        if not info:
            return None
        if info.get("kind") == "source":
            return self.install_source(app, info)

        def job(log, progress):
            path = self._download(info, log, progress)
            self._install_file(path, info, log, progress)
            reg = self._reg()
            entry = {"version": info["version"], "tag": info["tag"], "asset": info["asset"],
                     "kind": info["kind"], "pkgname": info["pkgname"]}
            if info["kind"] == "appimage":
                d = os.path.expanduser(self.config["appimage_dir"])
                entry["path"] = os.path.join(d, info["asset"])
            reg[app.id] = entry
            save_json(REGISTRY, reg)
            if info["kind"] not in ("appimage",):
                try:
                    os.remove(path)
                except OSError:
                    pass
            log(f"✔ {app.name} {info['version']} nainstalováno")
        return Op(f"Instalace {app.name} {info['version']} (GitHub)", func=job, backend=self.id)

    def update(self, app):
        op = self.install(app)
        if op:
            op.title = op.title.replace("Instalace", "Aktualizace")
        return op

    def remove(self, app):
        reg = self._reg().get(app.id, {})
        info = self.cat.get(app.id, {})
        kind = reg.get("kind") or info.get("kind")
        name = reg.get("pkgname") or info.get("pkgname")

        def forget():
            r = self._reg()
            r.pop(app.id, None)
            save_json(REGISTRY, r)
        if kind == "source":                               # make/cmake/meson/cargo/… instalace
            un = reg.get("uninstall")

            def job(log, progress):
                if un:
                    self._run_stream(un, log)
                else:
                    log("Tento způsob instalace nemá automatické odinstalování – odstraňuji jen záznam.")
                forget()
            return Op(f"Odebrání {app.name} (ze zdrojů)", func=job, backend=self.id)
        if kind in ("rpm", "deb", "pacman") and name:
            from .native import NativeBackend
            op = NativeBackend(self.config).remove(AppEntry(backend="native", id=name, name=app.name))

            def job(log, progress, op=op):
                self._run_stream(op.cmd, log)
                forget()
            return Op(f"Odebrání {app.name} (GitHub)", func=job, backend=self.id)
        if kind == "appimage":
            def job(log, progress):
                p = reg.get("path")
                if p and os.path.exists(p):
                    os.remove(p)
                    log(f"Smazáno {p}")
                forget()
            return Op(f"Odebrání {app.name} (AppImage z GitHubu)", func=job, backend=self.id)
        if IS_WIN:
            cmd = self._win_uninstall_cmd(app.id, info or None)
            if not cmd:
                return None

            def job(log, progress):
                from .winutil import run_elevated
                run_elevated(f"$r = Start-Process cmd.exe -ArgumentList '/c', '{cmd.replace(chr(39), chr(39) * 2)}' "
                             f"-Wait -PassThru; exit $r.ExitCode", log, progress, elevate=False)
                forget()
            return Op(f"Odebrání {app.name} (GitHub)", func=job, backend=self.id)
        return None

    def launch(self, app):
        reg = self._reg().get(app.id, {})
        if reg.get("kind") == "appimage" and os.path.exists(reg.get("path", "")):
            from ..core import launch_detached
            return launch_detached([reg["path"]])
        if IS_WIN:
            from .winutil import launch_by_name
            return launch_by_name(app.name, app.id.split("/")[1])
        name = reg.get("pkgname") or self.cat.get(app.id, {}).get("pkgname")
        if name:
            from .native import NativeBackend
            return NativeBackend(self.config).launch(AppEntry(backend="native", id=name, name=app.name))
        return False

    def open_page(self, app):
        open_url(app.extra.get("repo_url") or f"https://github.com/{app.id}")
