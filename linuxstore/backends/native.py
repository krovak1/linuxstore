"""Systémové balíčky (dnf / apt / pacman / zypper) s katalogem z AppStream dat distribuce."""
import os
import re
import glob
from .base import Backend, Op
from ..core import AppEntry, which, run, normalize_categories, find_desktop_file, \
    parse_desktop_exec, launch_detached
from .. import appstream

XML_DIRS = ["/usr/share/swcatalog/xml", "/var/lib/swcatalog/xml", "/var/cache/swcatalog/xml",
            "/usr/share/app-info/xmls", "/var/cache/app-info/xmls", "/var/lib/app-info/xmls"]
YAML_DIRS = ["/var/lib/swcatalog/yaml", "/var/lib/app-info/yaml", "/usr/share/swcatalog/yaml"]
ICON_ROOTS = ["/usr/share/swcatalog/icons/{origin}", "/var/lib/swcatalog/icons/{origin}",
              "/var/cache/swcatalog/icons/{origin}", "/usr/share/app-info/icons/{origin}",
              "/var/cache/app-info/icons/{origin}", "/var/lib/app-info/icons/{origin}"]


from .pkgfile import detect_pm  # noqa: E402

PM_LABEL = {"dnf": "DNF (RPM)", "apt": "APT (DEB)", "pacman": "Pacman / Pamac", "zypper": "Zypper",
            "rpm-ostree": "rpm-ostree (Atomic)"}


class NativeBackend(Backend):
    id = "native"
    label = "Systém"
    color = "#9b59b6"

    def __init__(self, config):
        super().__init__(config)
        self.pm = detect_pm()
        if self.pm:
            self.label = f"Systém ({PM_LABEL[self.pm]})"

    def available(self):
        return self.pm is not None

    def unavailable_hint(self):
        return "Nebyl nalezen podporovaný správce balíčků."

    def origins(self):
        orig = set()
        for f in self._files():
            n = os.path.basename(f).split(".")[0]
            orig.add(re.sub(r"[-_](amd64|x86_64|all|i386|arm64).*", "", n))
        return sorted(orig)

    def _files(self):
        files = []
        for d in XML_DIRS:
            files += glob.glob(os.path.join(d, "*.xml")) + glob.glob(os.path.join(d, "*.xml.gz"))
        for d in YAML_DIRS:
            files += glob.glob(os.path.join(d, "*.yml")) + glob.glob(os.path.join(d, "*.yml.gz"))
        return files

    # ------------------------------------------------------------ katalog
    def load_catalog(self, log=print):
        apps, seen = [], set()
        files = self._files()
        if not files:
            hint = {"dnf": "appstream-data", "apt": "appstream", "pacman": "archlinux-appstream-data",
                    "zypper": "openSUSE-appdata", "rpm-ostree": "appstream-data"}.get(self.pm, "appstream data")
            log(f"Systém: chybí AppStream metadata (nainstalujte balíček {hint})")
        for f in files:
            comps = (appstream.parse_dep11(f, ICON_ROOTS) if ".yml" in f
                     else appstream.parse_xml(f, ICON_ROOTS))
            for c in comps:
                pkg = c["pkgname"]
                if not pkg or pkg in seen:
                    continue
                seen.add(pkg)
                apps.append(AppEntry(
                    backend=self.id, id=pkg, name=c["name"], summary=c["summary"],
                    description=c["description"], icon=c["icon"],
                    categories=normalize_categories(c["categories"]), version=c["version"],
                    developer=c["developer"], license=c["license"], homepage=c["homepage"],
                    origin=c["origin"] or os.path.basename(f).split(".")[0],
                    screenshots=c["screenshots"],
                    extra={"desktop": c["launchable"] or (c["id"] if c["id"].endswith(".desktop") else "")}))
        log(f"Systém: {len(apps)} aplikací")
        return apps

    def installed(self):
        if self.pm in ("dnf", "zypper", "rpm-ostree"):
            rc, out, _ = run(["rpm", "-qa", "--qf", "%{NAME}\t%{VERSION}-%{RELEASE}\n"])
        elif self.pm == "apt":
            rc, out, _ = run(["dpkg-query", "-W", "-f=${db:Status-Abbrev}\t${Package}\t${Version}\n"])
            out = "\n".join("\t".join(l.split("\t")[1:]) for l in out.splitlines() if l.startswith("ii"))
        elif self.pm == "pacman":
            rc, out, _ = run(["pacman", "-Q"])
            out = out.replace(" ", "\t")
        else:
            return {}
        res = {}
        for l in out.splitlines():
            p = l.split("\t")
            if p and p[0]:
                res[p[0]] = None          # None = nevytvářet samostatnou položku (jen knihovny atd.)
                if len(p) > 1:
                    self._versions[p[0]] = p[1]
        # aplikace s ikonou v nabídce (i vlastní RPM/DEB mimo katalog) → samostatná položka k odinstalaci
        try:
            for pkg, desks in self._desktop_apps().items():
                if pkg not in res:
                    continue
                e = self._desktop_entry(pkg, desks)
                if e:
                    res[pkg] = e
        except Exception as ex:  # noqa
            from ..core import log
            log(f"desktop apps: {ex}")
        return res

    # ------------------------------------------------------------ aplikace podle .desktop souborů
    APP_DIRS = ("/usr/share/applications/", "/usr/local/share/applications/")

    def _desktop_apps(self):
        """{balíček: [cesty .desktop]} pro všechny balíčky, které instalují položku do nabídky."""
        owners = {}

        def add(pkg, path):
            if path.endswith(".desktop") and path.startswith(self.APP_DIRS):
                owners.setdefault(pkg, []).append(path)
        if self.pm in ("dnf", "zypper", "rpm-ostree"):
            rc, out, _ = run(["rpm", "-qa", "--qf", "[%{=NAME}\t%{FILENAMES}\n]"], timeout=180)
            for l in out.splitlines():
                if "/applications/" in l:
                    pkg, _, path = l.partition("\t")
                    add(pkg, path)
        elif self.pm == "apt":
            for lst in glob.glob("/var/lib/dpkg/info/*.list"):
                pkg = os.path.basename(lst)[:-5].split(":")[0]
                try:
                    with open(lst, encoding="utf-8", errors="replace") as f:
                        for path in f:
                            if "/applications/" in path:
                                add(pkg, path.strip())
                except OSError:
                    pass
        elif self.pm == "pacman":
            rc, out, _ = run(["pacman", "-Ql"], timeout=180)
            for l in out.splitlines():
                if "/applications/" in l:
                    pkg, _, path = l.partition(" ")
                    add(pkg, path)
        return owners

    @staticmethod
    def _parse_desktop(path):
        d, sect = {}, None
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("["):
                        sect = line
                        continue
                    if sect == "[Desktop Entry]" and "=" in line:
                        k, v = line.split("=", 1)
                        d.setdefault(k.strip(), v.strip())
        except OSError:
            return None
        return d

    def _desktop_entry(self, pkg, paths):
        best = None
        for path in sorted(paths):
            d = self._parse_desktop(path)
            if not d or d.get("Type", "Application") != "Application":
                continue
            if d.get("NoDisplay", "").lower() == "true" or d.get("Hidden", "").lower() == "true":
                continue
            # hlavní položka = ta, jejíž soubor se nejvíc podobá názvu balíčku
            score = 0 if pkg.lower() in os.path.basename(path).lower() else 1
            if best is None or score < best[0]:
                best = (score, path, d)
        if not best:
            return None
        _, path, d = best
        icon = d.get("Icon", "")
        icon = icon if icon.startswith("/") else (f"theme:{icon}" if icon else "")
        cats = [c for c in d.get("Categories", "").split(";") if c]
        name = d.get("Name[cs]") or d.get("Name") or pkg
        summary = d.get("Comment[cs]") or d.get("Comment") or d.get("GenericName[cs]") or d.get("GenericName", "")
        return AppEntry(backend=self.id, id=pkg, name=name, summary=summary, icon=icon,
                        categories=normalize_categories(cats), version=self._versions.get(pkg, ""),
                        origin="nainstalováno", developer=pkg,
                        description=f"<p>{summary}</p><p style='color:gray'>Balíček <b>{pkg}</b> · {path}</p>",
                        extra={"desktop": os.path.basename(path), "installed_version": self._versions.get(pkg, "")})

    # ------------------------------------------------------------ náhled odebrání
    def remove_preview(self, pkgs):
        """Seznam balíčků, které by se odebraly spolu s pkgs (dnf/apt/pacman/zypper „nanečisto“)."""
        pkgs = list(pkgs)
        names = []
        if self.pm == "dnf":
            rc, out, _ = run(["dnf5" if which("dnf5") else "dnf", "remove", "--assumeno"] + pkgs, timeout=180)
            on = False
            for l in out.splitlines():
                low = l.strip().lower()
                if low.startswith("removing") or low.startswith("odebírání"):
                    on = True
                    continue
                if low.startswith("transaction summary") or low.startswith("souhrn") or not l.strip():
                    if names and (low.startswith("transaction") or low.startswith("souhrn")):
                        break
                    continue
                if on and l.startswith(" "):
                    t = l.split()
                    if len(t) >= 4 and t[0] not in names:
                        names.append(t[0])
        elif self.pm == "apt":
            rc, out, _ = run(["apt-get", "-s", "remove"] + pkgs, timeout=120)
            names = [l.split()[1] for l in out.splitlines() if l.startswith("Remv ")]
        elif self.pm == "pacman":
            rc, out, _ = run(["pacman", "-Rsp", "--print-format", "%n"] + pkgs, timeout=120)
            names = [l.strip() for l in out.splitlines() if l.strip() and " " not in l.strip()]
        elif self.pm == "zypper":
            rc, out, _ = run(["zypper", "-n", "rm", "--dry-run"] + pkgs, timeout=180)
            grab = False
            for l in out.splitlines():
                if "going to be REMOVED" in l:
                    grab = True
                    continue
                if grab:
                    if not l.strip():
                        break
                    names += l.split()
        return names

    _versions = {}

    def installed_version(self, pkg):
        return self._versions.get(pkg, "")

    def updates(self):
        """Vrátí {balíček: nová verze} pro všechny aktualizovatelné balíčky."""
        names = {}
        if self.pm == "dnf":
            rc, out, _ = run(["dnf5" if which("dnf5") else "dnf", "check-update", "-q"], timeout=300)
            for l in out.splitlines():
                p = l.split()
                if len(p) >= 3 and "." in p[0] and not l.startswith(" ") and not l.startswith("Obsolet"):
                    names[p[0].rsplit(".", 1)[0]] = p[1]
        elif self.pm == "apt":
            rc, out, _ = run(["apt", "list", "--upgradable"], timeout=120)
            for l in out.splitlines():
                if "/" in l:
                    p = l.split()
                    names[l.split("/")[0]] = p[1] if len(p) > 1 else ""
        elif self.pm == "pacman":
            cmd = ["checkupdates"] if which("checkupdates") else ["pacman", "-Qu"]
            rc, out, _ = run(cmd, timeout=300)
            for l in out.splitlines():
                p = l.split()
                if p:
                    names[p[0]] = p[3] if len(p) > 3 else ""
        elif self.pm == "zypper":
            rc, out, _ = run(["zypper", "-q", "lu"], timeout=300)
            for l in out.splitlines():
                p = [x.strip() for x in l.split("|")]
                if len(p) >= 5 and p[0] == "v":
                    names[p[2]] = p[4]
        elif self.pm == "rpm-ostree":
            rc, out, _ = run(["rpm-ostree", "upgrade", "--check"], timeout=300)
            if rc == 0 and "AvailableUpdate" in out:
                names["nový systémový deployment (rpm-ostree)"] = ""
        return names

    # ------------------------------------------------------------ operace
    def _cmd(self, action, pkg=None):
        pm = self.pm
        dnf = "dnf5" if which("dnf5") else "dnf"
        table = {
            "dnf": {"install": [dnf, "install", "-y"], "remove": [dnf, "remove", "-y"],
                    "update": [dnf, "upgrade", "-y"], "update_all": [dnf, "upgrade", "-y", "--refresh"]},
            "apt": {"install": ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y"],
                    "remove": ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "remove", "-y"],
                    "update": ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install",
                               "--only-upgrade", "-y"],
                    "update_all": ["sh", "-c", "apt-get update && DEBIAN_FRONTEND=noninteractive "
                                               "apt-get -y full-upgrade"]},
            "pacman": {"install": ["pacman", "-S", "--noconfirm", "--needed"],
                       "remove": ["pacman", "-Rs", "--noconfirm"],
                       "update": ["pacman", "-S", "--noconfirm"], "update_all": ["pacman", "-Syu", "--noconfirm"]},
            "zypper": {"install": ["zypper", "-n", "install"], "remove": ["zypper", "-n", "remove"],
                       "update": ["zypper", "-n", "update"], "update_all": ["zypper", "-n", "update"]},
        }
        if pm == "rpm-ostree":       # rpm-ostree si o oprávnění řekne přes polkit sám
            cmd = {"install": ["rpm-ostree", "install", "--idempotent"],
                   "remove": ["rpm-ostree", "uninstall"],
                   "update": ["rpm-ostree", "upgrade"], "update_all": ["rpm-ostree", "upgrade"]}[action]
            if action == "update":
                return cmd
        elif pm == "pacman" and which("pamac"):
            # Manjaro: pamac (respektuje větve Manjara, zámek databáze sdílí s Pamac GUI, polkit si řeší sám)
            cmd = {"install": ["pamac", "install", "--no-confirm"], "remove": ["pamac", "remove", "--no-confirm"],
                   "update": ["pamac", "install", "--no-confirm"],
                   "update_all": ["pamac", "upgrade", "--no-confirm"]}[action]
        else:
            cmd = ["pkexec"] + table[pm][action]
        if pkg:
            cmd.append(pkg)
        return cmd

    def install(self, app):
        return Op(f"Instalace {app.name} ({self.pm})", self._cmd("install", app.id), backend=self.id)

    def remove(self, app):
        return Op(f"Odebrání {app.name} ({self.pm})", self._cmd("remove", app.id), backend=self.id)

    def update(self, app):
        if app.id == "__system__":
            return self.update_all()
        return Op(f"Aktualizace {app.name} ({self.pm})", self._cmd("update", app.id), backend=self.id)

    def _many(self, action, title, apps):
        if any(a.id == "__system__" for a in apps) or (self.pm == "rpm-ostree" and action == "update"):
            return [(self.update_all(), apps)]
        cmd = self._cmd(action) + [a.id for a in apps]
        return [(Op(f"{title} ({self.pm}): " + ", ".join(a.name for a in apps), cmd, backend=self.id), apps)]

    def install_many(self, apps):
        return self._many("install", "Instalace", apps)

    def update_many(self, apps):
        return self._many("update", "Aktualizace", apps)

    def remove_many(self, apps):
        return self._many("remove", "Odebrání", apps)

    def update_all(self):
        return Op("Aktualizace systémových balíčků", self._cmd("update_all"), backend=self.id)

    def launch(self, app):
        path = find_desktop_file(app.extra.get("desktop"))
        if not path:
            rc, out, _ = run(["rpm", "-ql", app.id] if self.pm in ("dnf", "zypper", "rpm-ostree") else
                             ["dpkg", "-L", app.id] if self.pm == "apt" else ["pacman", "-Qlq", app.id])
            for l in out.splitlines():
                if l.startswith("/usr/share/applications/") and l.endswith(".desktop"):
                    path = l
                    break
        cmd = parse_desktop_exec(path) if path else None
        return bool(cmd) and launch_detached(cmd)

    # ------------------------------------------------------------ instalace podpory
    def support_op(self, what):
        """Nainstaluje podporu pro flatpak / snap / appstream data."""
        if what == "flatpak":
            pkgs = "flatpak"
            post = "flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo"
        elif what == "snap":
            pkgs = "snapd"
            post = ("systemctl enable --now snapd.socket; "
                    "[ -d /var/lib/snapd/snap ] && [ ! -e /snap ] && ln -s /var/lib/snapd/snap /snap; true")
        else:
            pkgs = {"dnf": "appstream-data", "apt": "appstream", "pacman": "archlinux-appstream-data",
                    "zypper": "openSUSE-appdata", "rpm-ostree": "appstream-data"}[self.pm]
            post = "true"
        if self.pm == "rpm-ostree":
            return Op(f"Instalace podpory: {pkgs}", ["rpm-ostree", "install", "--idempotent"] + pkgs.split(),
                      backend=self.id)
        inst = {"dnf": f"{'dnf5' if which('dnf5') else 'dnf'} install -y {pkgs}",
                "apt": f"apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y {pkgs}",
                "pacman": f"pacman -S --noconfirm --needed {pkgs}",
                "zypper": f"zypper -n install {pkgs}"}[self.pm]
        return Op(f"Instalace podpory: {pkgs}", ["pkexec", "sh", "-c", f"{inst} && {post}"], backend=self.id)
