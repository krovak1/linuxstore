"""AUR (Arch / Manjaro / EndeavourOS) – hledání přes AUR RPC, instalace přes pamac / paru / yay."""
import urllib.parse
from .base import Backend, Op
from . import pkgfile
from ..core import AppEntry, which, run, http_json, find_desktop_file, parse_desktop_exec, launch_detached

RPC = "https://aur.archlinux.org/rpc/v5"


class AurBackend(Backend):
    id = "aur"
    label = "AUR"
    color = "#1793d1"
    live_search = True

    def helper(self):
        for h in ("pamac", "paru", "yay"):
            if which(h):
                return h
        return None

    def available(self):
        return bool(which("pacman")) and self.helper() is not None

    def unavailable_hint(self):
        if not which("pacman"):
            return "jen pro Arch / Manjaro."
        return "chybí pamac, paru nebo yay."

    def origins(self):
        return ["AUR"]

    def _entry(self, r):
        return AppEntry(
            backend=self.id, id=r["Name"], name=r["Name"], summary=r.get("Description") or "",
            description=f"<p>{(r.get('Description') or '').replace('<', '&lt;')}</p>"
                        f"<p>Hlasů: {r.get('NumVotes', 0)} · popularita {r.get('Popularity', 0):.2f}"
                        f"{' · <b style=color:#f0a030>zastaralý</b>' if r.get('OutOfDate') else ''}</p>"
                        "<p style='color:gray'>Balíček z AUR se sestavuje ze zdrojů – instalace může trvat déle.</p>",
            version=r.get("Version", ""), developer=r.get("Maintainer") or "bez správce",
            homepage=r.get("URL") or f"https://aur.archlinux.org/packages/{r['Name']}",
            origin="AUR", license=", ".join(r.get("License") or []), icon=f"theme:{r['Name']}",
            extra={"votes": r.get("NumVotes", 0), "pop_raw": r.get("NumVotes", 0)})

    def _info(self, names):
        res = []
        names = list(names)
        for i in range(0, len(names), 100):
            q = "&".join("arg[]=" + urllib.parse.quote(n) for n in names[i:i + 100])
            try:
                res += http_json(f"{RPC}/info?{q}").get("results", [])
            except Exception:
                pass
        return res

    def _foreign(self):
        rc, out, _ = run(["pacman", "-Qm"])
        return dict(l.split()[:2] for l in out.splitlines() if len(l.split()) >= 2)

    def load_catalog(self, log=print):
        foreign = self._foreign()
        apps = [self._entry(r) for r in self._info(foreign)]
        log(f"AUR: {len(apps)} nainstalovaných balíčků")
        return apps

    def search(self, query):
        try:
            res = http_json(f"{RPC}/search/{urllib.parse.quote(query)}?by=name-desc").get("results", [])
        except Exception:
            return []
        res.sort(key=lambda r: -(r.get("Popularity") or 0))
        return [self._entry(r) for r in res[:150]]

    def installed(self):
        return {n: AppEntry(backend=self.id, id=n, name=n, version=v, origin="AUR")
                for n, v in self._foreign().items()}

    def updates(self):
        foreign = self._foreign()
        return {r["Name"]: r["Version"] for r in self._info(foreign)
                if r["Name"] in foreign and pkgfile.vercmp(r["Version"], foreign[r["Name"]]) > 0}

    def _cmd(self, names, upgrade=False):
        h = self.helper()
        if h == "pamac":
            return ["pamac", "upgrade", "--aur", "--no-confirm"] if upgrade and not names else \
                ["pamac", "build", "--no-confirm"] + names
        base = [h, "-Sua" if upgrade and not names else "-S", "--noconfirm", "--sudo", "pkexec"]
        if h == "yay":
            base += ["--answerdiff", "None", "--answerclean", "None"]
        else:
            base += ["--skipreview"]
        return base + names

    def install(self, app):
        return Op(f"Instalace {app.name} (AUR)", self._cmd([app.id]), backend=self.id)

    def install_many(self, apps):
        return [(Op("Instalace (AUR): " + ", ".join(a.name for a in apps), self._cmd([a.id for a in apps]),
                    backend=self.id), apps)]

    def update(self, app):
        return self.install(app)

    def update_many(self, apps):
        return self.install_many(apps)

    def update_all(self):
        return Op("Aktualizace AUR balíčků", self._cmd([], upgrade=True), backend=self.id)

    def remove(self, app):
        return Op(f"Odebrání {app.name} (AUR)", ["pkexec", "pacman", "-Rs", "--noconfirm", app.id],
                  backend=self.id)

    def remove_many(self, apps):
        return [(Op("Odebrání (AUR): " + ", ".join(a.name for a in apps),
                    ["pkexec", "pacman", "-Rs", "--noconfirm"] + [a.id for a in apps], backend=self.id), apps)]

    def launch(self, app):
        rc, out, _ = run(["pacman", "-Qlq", app.id])
        for l in out.splitlines():
            if l.startswith("/usr/share/applications/") and l.endswith(".desktop"):
                cmd = parse_desktop_exec(l)
                return bool(cmd) and launch_detached(cmd)
        return False
