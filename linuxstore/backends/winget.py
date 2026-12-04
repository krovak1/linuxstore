"""winget – katalog z oficiálního indexu (source.msix → index.db), detaily z manifestů winget-pkgs."""
import os
import re
import io
import json
import sqlite3
import zipfile
import tempfile
import subprocess
import urllib.parse
from .base import Backend, Op
from .winutil import NO_WINDOW, run_ps, launch_by_name
from . import pkgfile
from ..core import AppEntry, which, cached_get, http_get, CACHE_DIR, normalize_categories, log as flog

INDEX_URLS = ["https://cdn.winget.microsoft.com/cache/source2.msix",
              "https://cdn.winget.microsoft.com/cache/source.msix"]
RAW = "https://raw.githubusercontent.com/microsoft/winget-pkgs/master/manifests"
COMMON = ["--accept-source-agreements", "--disable-interactivity"]

# záloha, kdyby index nešel stáhnout
POPULAR = ["Mozilla.Firefox", "Google.Chrome", "Brave.Brave", "VideoLAN.VLC", "7zip.7zip", "Notepad++.Notepad++",
           "Microsoft.VisualStudioCode", "Git.Git", "Python.Python.3.12", "OBSProject.OBSStudio", "GIMP.GIMP",
           "Inkscape.Inkscape", "TheDocumentFoundation.LibreOffice", "Spotify.Spotify", "Discord.Discord",
           "Valve.Steam", "Telegram.TelegramDesktop", "Zoom.Zoom", "qBittorrent.qBittorrent", "KDE.Krita",
           "Audacity.Audacity", "HandBrake.HandBrake", "Microsoft.PowerToys", "voidtools.Everything",
           "ShareX.ShareX", "Mozilla.Thunderbird", "WinSCP.WinSCP", "PuTTY.PuTTY", "Rufus.Rufus",
           "Microsoft.WindowsTerminal", "AnyDesk.AnyDesk", "TeamViewer.TeamViewer", "Bitwarden.Bitwarden",
           "KeePassXCTeam.KeePassXC", "Blender.Blender", "calibre.calibre", "IrfanSkiljan.IrfanView",
           "Greenshot.Greenshot", "CodecGuide.K-LiteCodecPack.Standard", "Adobe.Acrobat.Reader.64-bit"]


def winget_exe():
    w = which("winget")
    if w:
        return w
    p = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps", "winget.exe")
    return p if os.path.exists(p) else None


def _run(args, timeout=180):
    exe = winget_exe()
    if not exe:
        return -1, ""
    try:
        p = subprocess.run([exe] + args, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except Exception as e:  # noqa
        return -1, str(e)


def parse_table(out):
    """Jazykově nezávislé čtení tabulek winget (search / list / upgrade) podle pozic sloupců."""
    lines = [l.split("\r")[-1].rstrip() for l in out.splitlines()]
    rows = []
    for i, l in enumerate(lines):
        if i > 0 and re.fullmatch(r"-{10,}", l.strip()):
            header = lines[i - 1]
            body = [r for r in lines[i + 1:] if r.strip()]
            cand = [m.start() for m in re.finditer(r"(?:(?<=\s)|^)\S", header)]
            # hranice sloupce = pozice, kde má každý datový řádek před sebou mezeru
            # (řeší víceslovné lokalizované hlavičky typu „K dispozici“)
            data = [r for r in body if len(r) > (cand[1] if len(cand) > 1 else 0)] or body

            def boundary(c):
                ok = sum(1 for r in data if len(r) <= c or r[c - 1] == " ")
                return ok >= 0.8 * len(data)
            starts = [c for c in cand if c == 0 or boundary(c)]
            for row in lines[i + 1:]:
                if not row.strip() or re.fullmatch(r"-+", row.strip()):
                    continue
                if len(starts) < 2 or len(row) <= starts[1]:
                    break                     # souhrnný řádek („3 upgrades available.“) – konec tabulky
                cols = []
                for k, s in enumerate(starts):
                    e = starts[k + 1] if k + 1 < len(starts) else None
                    cols.append(row[s:e].strip() if s < len(row) else "")
                rows.append(cols)
            break
    return rows


def _yaml_scalar_map(text):
    """Minimalistický parser manifestu winget (klíč: hodnota, víceřádkové | bloky, seznam Tags)."""
    res, key, block, indent = {}, None, [], None
    for line in text.splitlines():
        if line.startswith("#"):
            continue
        if key and (line.startswith(" ") or not line.strip() or (key == "Tags" and line.startswith("-"))):
            if key == "Tags":
                m = re.match(r"\s*-\s*(.+)", line)
                if m:
                    res.setdefault("Tags", []).append(m.group(1).strip().strip("'\""))
                continue
            block.append(line.strip())
            continue
        if key and key != "Tags":
            res[key] = "\n".join(block).strip()
        key, block = None, []
        m = re.match(r"([A-Za-z]+):\s*(.*)$", line)
        if not m:
            continue
        k, v = m.group(1), m.group(2).strip()
        if v in ("|", "|-", ">", ">-") or (k == "Tags" and not v):
            key = k
        else:
            res[k] = v.strip("'\"")
    if key and key != "Tags":
        res[key] = "\n".join(block).strip()
    return res


class WingetBackend(Backend):
    id = "winget"
    label = "winget"
    color = "#0078d4"

    def __init__(self, config):
        super().__init__(config)
        self.live_search = False
        self._ids = set()

    def available(self):
        return bool(winget_exe())

    def unavailable_hint(self):
        return "winget (App Installer) není nainstalován."

    def origins(self):
        return ["winget"]

    # ------------------------------------------------------------ katalog
    def _index_db(self, log):
        db = os.path.join(CACHE_DIR, "winget-index.db")
        for i, url in enumerate(INDEX_URLS):
            try:
                data = cached_get(url, f"winget-source{i}.msix", 86400, timeout=180)
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    name = next(n for n in z.namelist() if n.lower().endswith("index.db"))
                    with open(db, "wb") as f:
                        f.write(z.read(name))
                return db
            except Exception as e:  # noqa
                flog(f"winget index {url}: {e}")
        return None

    def _query_index(self, db):
        con = sqlite3.connect(db)
        cur = con.cursor()
        tables = {r[0] for r in cur.execute("select name from sqlite_master where type='table'")}
        out = {}

        def cols(t):
            return [r[1] for r in cur.execute(f"pragma table_info({t})")]
        if "packages" in tables and "id" in cols("packages"):
            c = cols("packages")
            ver = "latest_version" if "latest_version" in c else ("version" if "version" in c else None)
            mon = "moniker" if "moniker" in c else None
            q = f"select rowid, id, name, {ver or 'null'}, {mon or 'null'} from packages"
            for rowid, pid, name, v, m in cur.execute(q):
                out[pid] = {"name": name or pid, "version": v or "", "moniker": m or "", "rowid": rowid}
            tagmap = next((t for t in ("tags_map", "tags2_map") if t in tables), None)
            if tagmap and "tags" in tables:
                try:
                    tc = cols(tagmap)
                    pk = "package" if "package" in tc else tc[0]
                    by_row = {v["rowid"]: k for k, v in out.items()}
                    for prow, tag in cur.execute(f"select m.{pk}, t.tag from {tagmap} m join tags t on m.tag=t.rowid"):
                        if prow in by_row:
                            out[by_row[prow]].setdefault("tags", []).append(tag)
                except sqlite3.Error:
                    pass
        elif {"manifest", "ids", "names", "versions"} <= tables:
            q = ("select ids.id, names.name, versions.version, "
                 + ("monikers.moniker " if "monikers" in tables else "null ")
                 + "from manifest join ids on manifest.id=ids.rowid join names on manifest.name=names.rowid "
                   "join versions on manifest.version=versions.rowid "
                 + ("left join monikers on manifest.moniker=monikers.rowid" if "monikers" in tables else ""))
            for pid, name, v, m in cur.execute(q):
                cur_v = out.get(pid)
                if not cur_v or pkgfile.vercmp(v or "", cur_v["version"]) > 0:
                    out[pid] = {"name": name or pid, "version": v or "", "moniker": m or ""}
        con.close()
        return out

    def _entry(self, pid, name, version="", moniker="", tags=None):
        pub = pid.split(".")[0]
        return AppEntry(backend=self.id, id=pid, name=name or pid, version=version,
                        summary=(f"{pub}" + (f" · {moniker}" if moniker and moniker.lower() != name.lower() else "")),
                        developer=pub, origin="winget", categories=normalize_categories(tags or []),
                        extra={"moniker": moniker, "tags": tags or []})

    def load_catalog(self, log=print):
        apps = []
        db = self._index_db(log)
        if db:
            try:
                for pid, d in self._query_index(db).items():
                    apps.append(self._entry(pid, d["name"], d["version"], d.get("moniker", ""), d.get("tags")))
            except Exception as e:  # noqa
                flog(f"winget index query: {e}")
                apps = []
        if not apps:
            log("winget: index nedostupný – oblíbené aplikace + živé hledání")
            self.live_search = True
            apps = [self._entry(p, p.split(".", 1)[-1]) for p in POPULAR]
        else:
            self.live_search = False
        self._ids = {a.id for a in apps}
        log(f"winget: {len(apps)} aplikací")
        return apps

    def search(self, query):
        rc, out = _run(["search", query, "--source", "winget"] + COMMON, timeout=60)
        res = []
        for cols in parse_table(out):
            if len(cols) >= 3 and cols[1] and not cols[1].endswith("…"):
                res.append(self._entry(cols[1], cols[0].rstrip("…"), cols[2]))
        return res

    def installed(self):
        tmp = os.path.join(tempfile.gettempdir(), "winstore_winget_export.json")
        rc, out = _run(["export", "-o", tmp, "--include-versions", "--source", "winget"] + COMMON[:1], timeout=240)
        res = {}
        try:
            with open(tmp, encoding="utf-8-sig") as f:
                data = json.load(f)
            for src in data.get("Sources", []):
                for p in src.get("Packages", []):
                    pid = p.get("PackageIdentifier")
                    if pid:
                        res[pid] = AppEntry(backend=self.id, id=pid, name=pid.split(".", 1)[-1],
                                            version=p.get("Version", ""), origin="winget")
            os.remove(tmp)
        except Exception as e:  # noqa
            flog(f"winget export: {e} {out[-300:]}")
        return res

    def updates(self):
        rc, out = _run(["upgrade", "--source", "winget"] + COMMON, timeout=300)
        ups = {}
        for cols in parse_table(out):
            if len(cols) < 4:
                continue
            pid, avail = cols[1], cols[3]
            if pid.endswith("…"):                     # zkrácené ID – dohledat v katalogu
                pre = pid[:-1]
                cand = [i for i in self._ids if i.startswith(pre)]
                if len(cand) != 1:
                    continue
                pid = cand[0]
            if pid:
                ups[pid] = avail
        return ups

    # ------------------------------------------------------------ detaily (líně při otevření detailu)
    def details(self, app):
        parts = app.id.split(".")
        ver = app.version
        info = {}
        if ver and len(parts) >= 2:
            base = f"{RAW}/{parts[0][0].lower()}/" + "/".join(urllib.parse.quote(p) for p in parts) + \
                   f"/{urllib.parse.quote(ver)}/"
            for fn in (f"{app.id}.locale.en-US.yaml", f"{app.id}.locale.cs-CZ.yaml", f"{app.id}.yaml"):
                try:
                    info = _yaml_scalar_map(http_get(base + urllib.parse.quote(fn), timeout=15).decode("utf-8", "replace"))
                    if info.get("ShortDescription") or info.get("Description"):
                        break
                except Exception:
                    continue
        if not info:
            rc, out = _run(["show", "--id", app.id, "-e"] + COMMON, timeout=60)
            text = "\n".join(l.split("\r")[-1] for l in out.splitlines() if l.strip())
            return {"description": "<pre style='white-space:pre-wrap'>" + text.replace("<", "&lt;") + "</pre>"}
        esc = lambda s: (s or "").replace("&", "&amp;").replace("<", "&lt;")  # noqa
        desc = info.get("Description") or info.get("ShortDescription") or ""
        home = info.get("PackageUrl") or info.get("PublisherUrl") or ""
        res = {"summary": info.get("ShortDescription", ""), "description": "<p>" + esc(desc).replace("\n", "<br>") + "</p>",
               "developer": info.get("Publisher", ""), "license": info.get("License", ""), "homepage": home,
               "name": info.get("PackageName", "")}
        if home:
            res["icon"] = f"https://www.google.com/s2/favicons?domain={urllib.parse.urlparse(home).netloc}&sz=128"
        if info.get("Tags"):
            res["categories"] = normalize_categories(info["Tags"])
        return res

    # ------------------------------------------------------------ operace
    def _op(self, title, args):
        return Op(title, [winget_exe() or "winget"] + args, backend=self.id)

    def install(self, app):
        return self._op(f"Instalace {app.name} (winget)",
                        ["install", "--id", app.id, "-e", "--source", "winget", "--silent",
                         "--accept-package-agreements"] + COMMON)

    def update(self, app):
        return self._op(f"Aktualizace {app.name} (winget)",
                        ["upgrade", "--id", app.id, "-e", "--source", "winget", "--silent",
                         "--accept-package-agreements"] + COMMON)

    def update_all(self):
        return self._op("Aktualizace všech aplikací (winget)",
                        ["upgrade", "--all", "--source", "winget", "--silent", "--accept-package-agreements"] + COMMON)

    def remove(self, app):
        return self._op(f"Odebrání {app.name} (winget)", ["uninstall", "--id", app.id, "-e", "--silent"] + COMMON)

    def launch(self, app):
        return launch_by_name(app.name, app.id.split(".")[-1])

    def setup_op(self):
        def job(log, progress):
            log("Registruji App Installer (winget)…")
            rc, out = run_ps("Add-AppxPackage -RegisterByFamilyName -MainPackage "
                             "Microsoft.DesktopAppInstaller_8wekyb3d8bbwe", timeout=300)
            log(out.strip())
            if not winget_exe():
                from ..core import open_url
                open_url("https://aka.ms/getwinget")
                raise RuntimeError("winget se nepodařilo zaregistrovat – otevřena stránka ke stažení App Installer.")
        return Op("Instalace winget (App Installer)", func=job, backend=self.id)
