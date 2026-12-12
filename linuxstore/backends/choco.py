"""Chocolatey – katalog z community.chocolatey.org (OData), instalace jako správce, samoinstalace choco."""
import os
import re
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
from .base import Backend, Op
from .winutil import NO_WINDOW, run_elevated, launch_by_name
from ..core import AppEntry, which, cached_get, http_get, normalize_categories, log as flog

API = "https://community.chocolatey.org/api/v2/"
NS = {"a": "http://www.w3.org/2005/Atom",
      "m": "http://schemas.microsoft.com/ado/2007/08/dataservices/metadata",
      "d": "http://schemas.microsoft.com/ado/2007/08/dataservices"}
PAGES = 20            # 20 × 100 nejstahovanějších balíčků

INSTALL_CHOCO_PS = r"""
Write-Output 'Instaluji Chocolatey…'
Set-ExecutionPolicy Bypass -Scope Process -Force
[System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor 3072
Invoke-Expression ((New-Object System.Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1'))
$env:Path += ";$env:ALLUSERSPROFILE\chocolatey\bin"
"""
CHOCO_VAR = (r"$choco = if ($env:ChocolateyInstall -and (Test-Path (Join-Path $env:ChocolateyInstall 'bin\choco.exe')))"
             r" { Join-Path $env:ChocolateyInstall 'bin\choco.exe' } else { Join-Path $env:ALLUSERSPROFILE 'chocolatey\bin\choco.exe' }")


def choco_exe():
    w = which("choco")
    if w:
        return w
    base = os.environ.get("ChocolateyInstall") or os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"),
                                                               "chocolatey")
    p = os.path.join(base, "bin", "choco.exe")
    return p if os.path.exists(p) else None


def _run(args, timeout=180):
    exe = choco_exe()
    if not exe:
        return -1, ""
    try:
        p = subprocess.run([exe] + args, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except Exception as e:  # noqa
        return -1, str(e)


def _limit_output(out):
    return [l.strip().split("|") for l in out.splitlines() if "|" in l and not l.startswith(" ")]


class ChocoBackend(Backend):
    id = "choco"
    label = "Chocolatey"
    color = "#80b5e3"
    live_search = True

    def available(self):
        return True          # katalog jde procházet i bez choco – při první instalaci se choco nainstaluje samo

    def installed_ok(self):
        return bool(choco_exe())

    def unavailable_hint(self):
        return ""

    def origins(self):
        return ["chocolatey"]

    # ------------------------------------------------------------ katalog (OData)
    def _parse_feed(self, data):
        apps, nxt = [], None
        root = ET.fromstring(data)
        for link in root.findall("a:link", NS):
            if link.get("rel") == "next":
                nxt = link.get("href")
        for e in root.findall("a:entry", NS):
            props = e.find("m:properties", NS)
            if props is None:
                continue
            g = lambda k: (props.findtext(f"d:{k}", default="", namespaces=NS) or "").strip()  # noqa
            pid = (e.findtext("a:title", default="", namespaces=NS) or g("Id")).strip()
            if not pid:
                continue
            tags = [t for t in re.split(r"[\s,;]+", g("Tags")) if t]
            desc = g("Description")
            author = e.findtext("a:author/a:name", default="", namespaces=NS) or g("Authors")
            try:
                size = int(g("PackageSize") or 0)
            except ValueError:
                size = 0
            esc = desc.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")
            apps.append(AppEntry(
                backend=self.id, id=pid, name=g("Title") or pid, summary=g("Summary") or desc.split("\n")[0][:200],
                description=f"<p>{esc}</p>", icon=g("IconUrl"), version=g("Version"),
                developer=author, homepage=g("ProjectUrl") or g("GalleryDetailsUrl"),
                license=g("LicenseUrl"), origin="chocolatey", size=size,
                categories=normalize_categories(tags),
                extra={"downloads": int(g("DownloadCount") or 0) if g("DownloadCount").isdigit() else 0,
                       "pop_raw": int(g("DownloadCount")) if g("DownloadCount").isdigit() else 0,
                       "tags": tags}))
        return apps, nxt

    def load_catalog(self, log=print):
        apps, seen = [], set()
        url = (API + "Packages()?$filter=IsLatestVersion%20and%20not%20IsPrerelease"
               "&$orderby=DownloadCount%20desc&$top=100")
        for page in range(PAGES):
            try:
                data = cached_get(url if page == 0 else url + f"&$skip={page * 100}",
                                  f"choco_page_{page}.xml", 86400, timeout=60)
                items, _ = self._parse_feed(data)
            except Exception as e:  # noqa
                flog(f"choco feed page {page}: {e}")
                if page == 0:
                    log(f"Chocolatey: katalog nedostupný ({e})")
                break
            new = [a for a in items if a.id not in seen]
            if not new:
                break
            seen.update(a.id for a in new)
            apps += new
        log(f"Chocolatey: {len(apps)} aplikací" + ("" if choco_exe() else " (choco se nainstaluje při první instalaci)"))
        return apps

    def search(self, query):
        q = urllib.parse.quote(f"'{query}'")
        url = (API + f"Search()?searchTerm={q}&targetFramework=''&includePrerelease=false"
               "&$filter=IsLatestVersion&$top=60")
        try:
            items, _ = self._parse_feed(http_get(url, timeout=30))
            return items
        except Exception:
            if not choco_exe():
                return []
            rc, out = _run(["search", query, "--limit-output"], timeout=60)
            return [AppEntry(backend=self.id, id=p[0], name=p[0], version=p[1] if len(p) > 1 else "",
                             origin="chocolatey") for p in _limit_output(out)]

    def installed(self):
        if not choco_exe():
            return {}
        rc, ver = _run(["--version"], timeout=30)
        args = ["list", "--limit-output"] + (["--local-only"] if ver.strip().startswith(("0.", "1.")) else [])
        rc, out = _run(args, timeout=120)
        return {p[0]: AppEntry(backend=self.id, id=p[0], name=p[0], version=p[1] if len(p) > 1 else "",
                               origin="chocolatey")
                for p in _limit_output(out) if p[0] and p[0].lower() not in ("chocolatey",)}

    def updates(self):
        if not choco_exe():
            return {}
        rc, out = _run(["outdated", "--limit-output"], timeout=300)
        return {p[0]: p[2] for p in _limit_output(out) if len(p) >= 3 and p[0].lower() != "chocolatey"}

    # ------------------------------------------------------------ operace (vždy jako správce)
    def _op(self, title, args, ensure_choco=True):
        quoted = " ".join(f"'{a}'" for a in args)

        def job(log, progress):
            body = ""
            if ensure_choco and not choco_exe():
                body += INSTALL_CHOCO_PS
            body += CHOCO_VAR + "\n" + f"& $choco {quoted}\n"
            run_elevated(body, log, progress)
        return Op(title, func=job, backend=self.id)

    def install(self, app):
        return self._op(f"Instalace {app.name} (Chocolatey)", ["install", app.id, "-y", "--no-progress"])

    def install_many(self, apps):
        return [(self._op("Instalace (Chocolatey): " + ", ".join(a.name for a in apps),
                          ["install"] + [a.id for a in apps] + ["-y", "--no-progress"]), apps)]

    def update(self, app):
        return self._op(f"Aktualizace {app.name} (Chocolatey)", ["upgrade", app.id, "-y", "--no-progress"])

    def update_many(self, apps):
        return [(self._op("Aktualizace (Chocolatey): " + ", ".join(a.name for a in apps),
                          ["upgrade"] + [a.id for a in apps] + ["-y", "--no-progress"]), apps)]

    def update_all(self):
        return self._op("Aktualizace všech balíčků (Chocolatey)", ["upgrade", "all", "-y", "--no-progress"])

    def remove(self, app):
        return self._op(f"Odebrání {app.name} (Chocolatey)", ["uninstall", app.id, "-y"], ensure_choco=False)

    def remove_many(self, apps):
        return [(self._op("Odebrání (Chocolatey): " + ", ".join(a.name for a in apps),
                          ["uninstall"] + [a.id for a in apps] + ["-y"], ensure_choco=False), apps)]

    def launch(self, app):
        return launch_by_name(app.name, app.id.replace(".install", "").replace(".portable", ""))

    def setup_op(self):
        def job(log, progress):
            if choco_exe():
                log("Chocolatey je už nainstalovaný.")
                return
            run_elevated(INSTALL_CHOCO_PS + CHOCO_VAR + "\n& $choco --version\n", log, progress)
            if not choco_exe():
                raise RuntimeError("Chocolatey se nepodařilo nainstalovat.")
        return Op("Instalace Chocolatey", func=job, backend=self.id)
