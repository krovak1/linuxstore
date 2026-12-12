"""Flatpak – katalog z lokálních AppStream dat všech nastavených remote repozitářů."""
import os
import glob
from .base import Backend, Op
from ..core import AppEntry, which, run, normalize_categories, launch_detached, HOME
from .. import appstream

KNOWN_REMOTES = {
    "flathub": "https://dl.flathub.org/repo/flathub.flatpakrepo",
    "flathub-beta": "https://flathub.org/beta-repo/flathub-beta.flatpakrepo",
    "gnome-nightly": "https://nightly.gnome.org/gnome-nightly.flatpakrepo",
    "kdeapps": "https://distribute.kde.org/kdeapps.flatpakrepo",
}


class FlatpakBackend(Backend):
    id = "flatpak"
    label = "Flatpak"
    color = "#4a90d9"

    def available(self):
        return bool(which("flatpak"))

    def unavailable_hint(self):
        return "Flatpak není nainstalován."

    # ------------------------------------------------------------ remotes
    def remotes(self):
        """[(name, scope, url, disabled)]"""
        rc, out, _ = run(["flatpak", "remotes", "--show-disabled", "--columns=name,options,url"])
        res = []
        if rc != 0:
            return res
        for line in out.splitlines():
            p = line.split("\t")
            if len(p) < 2 or not p[0]:
                continue
            opts = p[1]
            scope = "user" if "user" in opts else "system"
            res.append((p[0], scope, p[2] if len(p) > 2 else "", "disabled" in opts))
        return res

    def origins(self):
        return [r[0] for r in self.remotes() if not r[3]]

    def _arch(self):
        rc, out, _ = run(["flatpak", "--default-arch"])
        return out.strip() or "x86_64"

    def _appstream_dirs(self, remote, scope):
        base = ("/var/lib/flatpak" if scope == "system"
                else os.path.join(HOME, ".local/share/flatpak"))
        arch = self._arch()
        return os.path.join(base, "appstream", remote, arch, "active")

    # ------------------------------------------------------------ katalog
    def load_catalog(self, log=print):
        apps = []
        remotes = [r for r in self.remotes() if not r[3]]
        for name, scope, _url, _dis in remotes:
            d = self._appstream_dirs(name, scope)
            xml = next((p for p in (os.path.join(d, "appstream.xml.gz"), os.path.join(d, "appstream.xml"))
                        if os.path.exists(p)), None)
            if not xml:
                log(f"Flatpak: stahuji AppStream data pro {name}…")
                run(["flatpak", "update", "--appstream", f"--{scope}", name], timeout=300)
                xml = next((p for p in (os.path.join(d, "appstream.xml.gz"), os.path.join(d, "appstream.xml"))
                            if os.path.exists(p)), None)
            if not xml:
                log(f"Flatpak: pro {name} nejsou AppStream data")
                continue
            for c in appstream.parse_xml(xml, [os.path.join(d, "icons")]):
                app_id = c["id"]
                if c["bundle"].startswith("app/"):
                    app_id = c["bundle"].split("/")[1]
                elif app_id.endswith(".desktop"):
                    app_id = app_id[:-8]
                apps.append(AppEntry(
                    backend=self.id, id=app_id, name=c["name"], summary=c["summary"],
                    description=c["description"], icon=c["icon"],
                    categories=normalize_categories(c["categories"]), version=c["version"],
                    developer=c["developer"], license=c["license"], homepage=c["homepage"],
                    origin=name, screenshots=c["screenshots"],
                    extra={"scope": scope, "ref": c["bundle"]}))
            log(f"Flatpak: {name} načten")
        # oblíbenost z Flathubu (instalace za poslední měsíc)
        pop = self.flathub_popularity()
        for a in apps:
            v = pop.get(a.id) or pop.get(a.id.lower())
            if v:
                a.extra["pop_raw"] = v
        return apps

    def flathub_popularity(self):
        """{app_id: instalace za měsíc} z Flathub API (cache 24 h). Při chybě {}."""
        import json
        from ..core import cached_get, log as flog
        res = {}
        try:
            for page in range(1, 5):
                data = json.loads(cached_get(
                    f"https://flathub.org/api/v2/collection/popular?page={page}&per_page=250",
                    f"flathub_popular_{page}.json", 86400, timeout=30))
                hits = data.get("hits", []) if isinstance(data, dict) else []
                for i, h in enumerate(hits):
                    aid = h.get("app_id") or h.get("id")
                    if aid:
                        res[aid] = h.get("installs_last_month") or max(1, 100000 - (page - 1) * 250 - i)
                if len(hits) < 250:
                    break
        except Exception as e:  # noqa
            flog(f"flathub popular: {e}")
        if not res:
            try:
                data = json.loads(cached_get("https://flathub.org/api/v2/popular/last-month",
                                             "flathub_popular_legacy.json", 86400, timeout=30))
                items = data.get("hits", data) if isinstance(data, dict) else data
                for i, it in enumerate(items or []):
                    aid = it if isinstance(it, str) else (it.get("app_id") or it.get("id"))
                    if aid:
                        res[aid] = max(1, 100000 - i)
            except Exception as e:  # noqa
                flog(f"flathub popular legacy: {e}")
        return res

    def installed(self):
        rc, out, _ = run(["flatpak", "list", "--app",
                          "--columns=application,name,version,origin,installation,size"])
        res = {}
        for line in out.splitlines():
            p = line.split("\t")
            if len(p) < 5:
                continue
            app_id, name, ver, origin, inst = p[:5]
            e = AppEntry(backend=self.id, id=app_id, name=name or app_id, version=ver,
                         origin=origin, icon=self._installed_icon(app_id, inst),
                         extra={"scope": "user" if inst == "user" else "system"})
            res[app_id] = e
        return res

    def _installed_icon(self, app_id, inst):
        base = ("/var/lib/flatpak" if inst != "user" else os.path.join(HOME, ".local/share/flatpak"))
        for sz in ("128x128", "256x256", "64x64", "scalable"):
            for ext in ("png", "svg"):
                p = os.path.join(base, "exports/share/icons/hicolor", sz, "apps", f"{app_id}.{ext}")
                if os.path.exists(p):
                    return p
        return ""

    def updates(self):
        rc, out, _ = run(["flatpak", "remote-ls", "--updates", "--app", "--columns=application,version"],
                         timeout=180)
        res = {}
        for l in out.splitlines():
            p = l.split("\t")
            if p and p[0].strip():
                res[p[0].strip()] = p[1].strip() if len(p) > 1 else ""
        return res

    # ------------------------------------------------------------ operace
    def _scope_flag(self, app):
        pref = self.config["flatpak_scope"]
        scope = app.extra.get("scope", "system")
        if pref in ("user", "system") and app.origin:
            # remote musí existovat ve zvolené instalaci
            if any(r[0] == app.origin and r[1] == pref for r in self.remotes()):
                scope = pref
        return f"--{scope}"

    def install(self, app):
        return Op(f"Instalace {app.name} (Flatpak)",
                  ["flatpak", "install", "-y", "--noninteractive", self._scope_flag(app), app.origin, app.id],
                  backend=self.id)

    def remove(self, app):
        return Op(f"Odebrání {app.name} (Flatpak)",
                  ["flatpak", "uninstall", "-y", "--noninteractive",
                   f"--{app.extra.get('scope', 'system')}", app.id], backend=self.id)

    def update(self, app):
        return Op(f"Aktualizace {app.name} (Flatpak)",
                  ["flatpak", "update", "-y", "--noninteractive", app.id], backend=self.id)

    def update_all(self):
        return Op("Aktualizace všech Flatpak aplikací",
                  ["flatpak", "update", "-y", "--noninteractive"], backend=self.id)

    def launch(self, app):
        return launch_detached(["flatpak", "run", app.id])

    def install_many(self, apps):
        groups = {}
        for a in apps:
            groups.setdefault((a.origin, self._scope_flag(a)), []).append(a)
        res = []
        for (origin, scope), g in groups.items():
            names = ", ".join(a.name for a in g)
            res.append((Op(f"Instalace (Flatpak): {names}",
                           ["flatpak", "install", "-y", "--noninteractive", scope, origin] + [a.id for a in g],
                           backend=self.id), g))
        return res

    def update_many(self, apps):
        return [(Op("Aktualizace (Flatpak): " + ", ".join(a.name for a in apps),
                    ["flatpak", "update", "-y", "--noninteractive"] + [a.id for a in apps],
                    backend=self.id), apps)]

    # ------------------------------------------------------------ správa remote
    def add_remote_op(self, name, url, scope="system"):
        return Op(f"Přidání Flatpak repozitáře {name}",
                  ["flatpak", "remote-add", "--if-not-exists", f"--{scope}", name, url], backend=self.id)

    def remove_remote_op(self, name, scope):
        return Op(f"Odebrání Flatpak repozitáře {name}",
                  ["flatpak", "remote-delete", "--force", f"--{scope}", name], backend=self.id)

    def enable_remote_op(self, name, scope):
        # Fedora dodává flathub jako vypnutý/filtrovaný
        return Op(f"Povolení repozitáře {name}",
                  ["sh", "-c", f"flatpak remote-modify --{scope} --enable {name}; "
                               f"flatpak remote-modify --{scope} --no-filter {name} || true"],
                  backend=self.id)
