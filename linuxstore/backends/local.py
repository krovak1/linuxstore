"""Vlastní balíčky – složky s .rpm/.deb/… soubory jako samostatný zdroj (s aktualizacemi)."""
import os
from .base import Backend, Op
from . import pkgfile
from .native import NativeBackend
from ..core import AppEntry, CACHE_DIR, load_json, save_json, HOME

CACHE = os.path.join(CACHE_DIR, "local_pkgs.json")


class LocalBackend(Backend):
    id = "local"
    label = "Vlastní balíčky"
    color = "#e84393"

    def __init__(self, config):
        super().__init__(config)
        self.native = NativeBackend(config)
        self.cat = {}          # name -> info
        self._versions = {}

    def available(self):
        return True

    def dirs(self):
        return [os.path.expanduser(d) for d in (self.config["local_dirs"] or []) if os.path.isdir(os.path.expanduser(d))]

    def origins(self):
        return [os.path.basename(d.rstrip("/")) or d for d in self.dirs()]

    def load_catalog(self, log=print):
        cache = load_json(CACHE, {})
        new_cache, best = {}, {}
        for d in self.dirs():
            origin = os.path.basename(d.rstrip("/")) or d
            for root, _dirs, files in os.walk(d):
                for f in files:
                    path = os.path.join(root, f)
                    t = pkgfile.detect_type(path)
                    if not t:
                        continue
                    key = f"{path}|{int(os.path.getmtime(path))}"
                    info = cache.get(key) or pkgfile.inspect(path)
                    pkgfile.check_compat(info)
                    new_cache[key] = info
                    if not info["compatible"] or not info["name"]:
                        continue
                    info["origin"] = origin
                    cur = best.get(info["name"])
                    if not cur or pkgfile.vercmp(info["version"], cur["version"]) > 0:
                        best[info["name"]] = info
        save_json(CACHE, new_cache)
        self.cat = best
        apps = []
        for n, i in best.items():
            desc = (i["description"] or "").replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")
            if i["depends"]:
                desc += "<p><b>Závislosti:</b> " + ", ".join(i["depends"][:30]) + "</p>"
            apps.append(AppEntry(
                backend=self.id, id=n, name=n, summary=i["summary"] or i["file"],
                description=f"<p>{desc}</p><p style='color:gray'>{i['path']}</p>",
                icon=i.get("icon") or f"theme:{n}", version=i["version"], license=i["license"],
                homepage=i["homepage"], origin=i["origin"], size=i["size"],
                categories=["Systém"] if not i["summary"] else [],
                extra={"path": i["path"], "ptype": i["type"]}))
        log(f"Vlastní balíčky: {len(apps)}")
        return apps

    def installed(self):
        res = {}
        self._versions = {}
        for n, i in self.cat.items():
            v = pkgfile.installed_version(i)
            if v:
                res[n] = None
                self._versions[n] = v
        return res

    def installed_version(self, name):
        return self._versions.get(name, "")

    def updates(self):
        ups = {}
        for n, v in self._versions.items():
            i = self.cat.get(n)
            if i and i["type"] in ("rpm", "deb", "pacman") and pkgfile.vercmp(i["version"], v) > 0:
                ups[n] = i["version"]
        return ups

    def _infos(self, apps):
        return [self.cat[a.id] for a in apps if a.id in self.cat]

    def _ops(self, apps, title=None):
        scope = self.config["flatpak_scope"]
        res = []
        for op, _bk, infos in pkgfile.install_ops(self._infos(apps), "user" if scope == "user" else "system"):
            names = {i["name"] for i in infos}
            if title:
                op.title = f"{title}: " + ", ".join(sorted(names))
            op.backend = self.id
            res.append((op, [a for a in apps if a.id in names]))
        return res

    def install(self, app):
        ops = self._ops([app])
        return ops[0][0] if ops else None

    def install_many(self, apps):
        return self._ops(apps)

    def update(self, app):
        ops = self._ops([app], "Aktualizace")
        return ops[0][0] if ops else None

    def update_many(self, apps):
        return self._ops(apps, "Aktualizace")

    def update_all(self):
        return None

    def remove(self, app):
        return self.native.remove(app) if self.native.available() else None

    def remove_many(self, apps):
        return self.native.remove_many(apps)

    def launch(self, app):
        return self.native.launch(AppEntry(backend="native", id=app.id, name=app.name))
