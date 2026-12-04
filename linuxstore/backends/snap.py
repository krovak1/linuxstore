"""Snap – komunikace přímo se snapd přes REST API na unix socketu."""
import os
import json
import socket
import http.client
import urllib.parse
from .base import Backend, Op
from ..core import AppEntry, which, normalize_categories, launch_detached

SOCKET = "/run/snapd.socket"


class _UnixConn(http.client.HTTPConnection):
    def __init__(self, path, timeout=30):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self._path)
        self.sock = s


def snapd(path, timeout=30):
    conn = _UnixConn(SOCKET, timeout)
    try:
        conn.request("GET", path, headers={"Host": "localhost"})
        data = json.loads(conn.getresponse().read().decode("utf-8", "replace"))
    finally:
        conn.close()
    if data.get("type") == "error":
        raise RuntimeError(data.get("result", {}).get("message", "snapd chyba"))
    return data.get("result")


class SnapBackend(Backend):
    id = "snap"
    label = "Snap"
    color = "#e95420"
    live_search = True

    def available(self):
        return bool(which("snap")) and os.path.exists(SOCKET)

    def unavailable_hint(self):
        if which("snap"):
            return "snapd neběží (sudo systemctl enable --now snapd.socket)."
        return "snapd není nainstalován."

    def origins(self):
        return ["snapcraft"]

    def _entry(self, s, section=None):
        icon, shots = "", []
        for m in s.get("media", []) or []:
            if m.get("type") == "icon" and not icon:
                icon = m.get("url", "")
            elif m.get("type") == "screenshot":
                shots.append(m.get("url", ""))
        if not icon and s.get("icon", "").startswith("http"):
            icon = s["icon"]
        cats = [c.get("name") for c in s.get("categories", []) or [] if isinstance(c, dict)]
        if section:
            cats.append(section)
        pub = s.get("publisher") or {}
        desc = (s.get("description") or "").replace("&", "&amp;").replace("<", "&lt;")
        desc = "".join(f"<p>{p}</p>" for p in desc.split("\n\n") if p.strip())
        return AppEntry(
            backend=self.id, id=s["name"], name=s.get("title") or s["name"],
            summary=s.get("summary", ""), description=desc, icon=icon,
            categories=normalize_categories(cats), version=s.get("version", ""),
            developer=pub.get("display-name", "") if isinstance(pub, dict) else str(pub),
            license=s.get("license", ""), homepage=s.get("website") or s.get("contact", ""),
            origin="snapcraft", size=int(s.get("download-size") or s.get("installed-size") or 0),
            screenshots=shots[:6],
            extra={"confinement": s.get("confinement", "strict"), "channel": s.get("channel", "")})

    def load_catalog(self, log=print):
        apps = {}
        try:
            sections = snapd("/v2/sections") or []
        except Exception as e:
            log(f"Snap: {e}")
            return []
        for sec in sections:
            try:
                for s in snapd(f"/v2/find?section={urllib.parse.quote(sec)}", timeout=40) or []:
                    e = self._entry(s, sec)
                    if e.id in apps:
                        for c in e.categories:
                            if c not in apps[e.id].categories:
                                apps[e.id].categories.append(c)
                    else:
                        apps[e.id] = e
            except Exception as ex:
                log(f"Snap sekce {sec}: {ex}")
        log(f"Snap: {len(apps)} aplikací")
        return list(apps.values())

    def search(self, query):
        try:
            return [self._entry(s) for s in snapd(f"/v2/find?q={urllib.parse.quote(query)}") or []]
        except Exception:
            return []

    def installed(self):
        res = {}
        try:
            for s in snapd("/v2/snaps") or []:
                if s.get("type") not in ("app", None):
                    continue
                res[s["name"]] = self._entry(s)
        except Exception:
            pass
        return res

    def updates(self):
        try:
            return {s["name"]: s.get("version", "") for s in snapd("/v2/find?select=refresh", timeout=60) or []}
        except Exception:
            return {}

    def install(self, app):
        cmd = ["snap", "install", app.id]
        if app.extra.get("confinement") == "classic":
            cmd.append("--classic")
        return Op(f"Instalace {app.name} (Snap)", cmd, backend=self.id)

    def remove(self, app):
        return Op(f"Odebrání {app.name} (Snap)", ["snap", "remove", app.id], backend=self.id)

    def update(self, app):
        return Op(f"Aktualizace {app.name} (Snap)", ["snap", "refresh", app.id], backend=self.id)

    def update_all(self):
        return Op("Aktualizace všech Snap balíčků", ["snap", "refresh"], backend=self.id)

    def launch(self, app):
        return launch_detached(["snap", "run", app.id])

    def install_many(self, apps):
        strict = [a for a in apps if a.extra.get("confinement") != "classic"]
        res = [(self.install(a), [a]) for a in apps if a not in strict]
        if strict:
            res.insert(0, (Op("Instalace (Snap): " + ", ".join(a.name for a in strict),
                              ["snap", "install"] + [a.id for a in strict], backend=self.id), strict))
        return res

    def update_many(self, apps):
        return [(Op("Aktualizace (Snap): " + ", ".join(a.name for a in apps),
                    ["snap", "refresh"] + [a.id for a in apps], backend=self.id), apps)]
