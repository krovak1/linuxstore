"""Práce s balíčky ze souborů: rozpoznání, metadata, kompatibilita, instalační příkazy.

Podporováno: .rpm, .deb, .pkg.tar.(zst|xz|gz), .flatpakref, .flatpak, .snap, .AppImage
"""
import os
import re
import io
import shlex
import tarfile
import platform
import subprocess
import configparser
from .base import Op
from ..core import which, run, human_size

MACHINE = platform.machine().lower()
_ARCH_OK = {"x86_64": {"x86_64", "amd64", "noarch", "all", "any"},
            "aarch64": {"aarch64", "arm64", "noarch", "all", "any"}}.get(MACHINE, {MACHINE, "noarch", "all", "any"})

TYPE_LABEL = {"rpm": "RPM", "deb": "DEB", "pacman": "Arch/Manjaro", "pkgbuild": "PKGBUILD", "flatpakref": "Flatpak ref",
              "flatpak": "Flatpak bundle", "snap": "Snap", "appimage": "AppImage"}
FILE_FILTER = ("Balíčky (*.rpm *.deb *.pkg.tar.zst *.pkg.tar.xz *.pkg.tar.gz *.flatpakref *.flatpak "
               "*.snap *.AppImage *.appimage PKGBUILD);;Vše (*)")
MIME_TYPES = ["application/x-rpm", "application/x-redhat-package-manager",
              "application/vnd.debian.binary-package", "application/x-deb",
              "application/vnd.flatpak.ref", "application/vnd.flatpak", "application/vnd.snap",
              "application/x-alpm-package", "x-scheme-handler/appstream"]


def detect_type(path):
    if os.path.basename(path) == "PKGBUILD":
        return "pkgbuild"
    p = path.lower()
    if p.endswith(".rpm") and not p.endswith(".src.rpm"):
        return "rpm"
    if p.endswith(".deb"):
        return "deb"
    if re.search(r"\.pkg\.tar(\.(zst|xz|gz|bz2))?$", p):
        return "pacman"
    if p.endswith(".flatpakref"):
        return "flatpakref"
    if p.endswith(".flatpak"):
        return "flatpak"
    if p.endswith(".snap"):
        return "snap"
    if p.endswith(".appimage"):
        return "appimage"
    return None


def detect_pm():
    if which("rpm-ostree") and os.path.exists("/run/ostree-booted"):
        return "rpm-ostree"
    for pm in ("dnf5", "dnf", "apt-get", "pacman", "zypper"):
        if which(pm):
            return {"dnf5": "dnf", "apt-get": "apt"}.get(pm, pm)
    return None


# ---------------------------------------------------------------- porovnání verzí (rpm-like)
def vercmp(a, b):
    """-1 / 0 / 1. Používá pacman vercmp, jinak vlastní implementaci rpmvercmp."""
    if a == b:
        return 0
    def split_epoch(v):
        if ":" in v:
            e, v = v.split(":", 1)
            return int(e) if e.isdigit() else 0, v
        return 0, v
    ea, a = split_epoch(a or "")
    eb, b = split_epoch(b or "")
    if ea != eb:
        return 1 if ea > eb else -1
    sa, sb = re.findall(r"\d+|[a-zA-Z]+|~", a), re.findall(r"\d+|[a-zA-Z]+|~", b)
    for x, y in zip(sa, sb):
        if x == y:
            continue
        if x == "~" or y == "~":
            return -1 if x == "~" else 1
        if x.isdigit() and y.isdigit():
            return 1 if int(x) > int(y) else -1
        if x.isdigit() != y.isdigit():
            return 1 if x.isdigit() else -1
        return 1 if x > y else -1
    if len(sa) == len(sb):
        return 0
    longer = sa if len(sa) > len(sb) else sb
    nxt = longer[min(len(sa), len(sb))]
    res = -1 if nxt == "~" else 1
    return res if longer is sa else -res


# ---------------------------------------------------------------- metadata
def _ar_members(path):
    with open(path, "rb") as f:
        if f.read(8) != b"!<arch>\n":
            return
        while True:
            hdr = f.read(60)
            if len(hdr) < 60:
                return
            name = hdr[:16].decode().strip().rstrip("/")
            size = int(hdr[48:58].decode().strip())
            data = f.read(size)
            if size % 2:
                f.read(1)
            yield name, data


def _deb_control_py(path):
    for name, data in _ar_members(path):
        if name.startswith("control.tar"):
            if name.endswith(".zst"):
                try:
                    from compression import zstd   # Python 3.14+
                    data = zstd.decompress(data)
                except ImportError:
                    if not which("zstd"):
                        return ""
                    data = subprocess.run(["zstd", "-dc"], input=data, capture_output=True).stdout
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as t:
                for m in t.getmembers():
                    if m.name.lstrip("./") == "control":
                        return t.extractfile(m).read().decode("utf-8", "replace")
    return ""


def _parse_control(text):
    fields, key = {}, None
    for line in text.splitlines():
        if line.startswith((" ", "\t")) and key:
            fields[key] += "\n" + line.strip()
        elif ":" in line:
            key, v = line.split(":", 1)
            fields[key.strip()] = v.strip()
    return fields


def parse_pkgbuild(path):
    """Přečte proměnné z PKGBUILD bez jeho spuštění."""
    with open(path, encoding="utf-8", errors="replace") as f:
        txt = f.read()

    def raw(k):
        m = re.search(rf"^{k}=(\((?:[^)]*)\)|'[^']*'|\"[^\"]*\"|\S+)", txt, re.M | re.S)
        return m.group(1) if m else ""

    def arr(k):
        v = raw(k)
        if v.startswith("("):
            return [x.strip("'\"") for x in re.findall(r"'[^']*'|\"[^\"]*\"|\S+", v[1:-1])]
        return [v.strip("'\"")] if v else []
    one = lambda k: (arr(k) or [""])[0]  # noqa
    return {"name": one("pkgname"), "version": "-".join(x for x in (one("pkgver"), one("pkgrel")) if x),
            "arch": " ".join(arr("arch")), "summary": one("pkgdesc"), "homepage": one("url"),
            "license": " ".join(arr("license")),
            "depends": arr("depends") + [f"{d} (sestavení)" for d in arr("makedepends")],
            "description": "Balíček se sestaví ze zdrojových kódů pomocí makepkg (stejně jako pamac / AUR). "
                           "PKGBUILD je skript – instalujte jen z důvěryhodného zdroje."}


def inspect(path):
    """Vrátí slovník s metadaty balíčku."""
    path = os.path.abspath(path)
    t = detect_type(path)
    base = os.path.basename(path)
    info = {"path": path, "file": base, "type": t, "name": "", "version": "", "arch": "",
            "summary": "", "description": "", "depends": [], "size": os.path.getsize(path) if os.path.exists(path) else 0,
            "homepage": "", "license": "", "compatible": True, "reason": "", "classic": False}
    try:
        if t == "rpm":
            if which("rpm"):
                rc, out, _ = run(["rpm", "-qp", "--nosignature", "--qf",
                                  "%{NAME}\\t%{EPOCHNUM}:%{VERSION}-%{RELEASE}\\t%{ARCH}\\t%{SUMMARY}\\t%{URL}\\t%{LICENSE}\\n",
                                  path], timeout=30)
                p = out.strip().split("\t")
                if len(p) >= 6:
                    v = p[1][2:] if p[1].startswith("0:") else p[1]
                    info.update(name=p[0], version=v, arch=p[2], summary=p[3],
                                homepage="" if p[4] == "(none)" else p[4], license=p[5])
                rc, out, _ = run(["rpm", "-qp", "--nosignature", "--qf", "%{DESCRIPTION}", path], timeout=30)
                info["description"] = out.strip()
                rc, out, _ = run(["rpm", "-qpR", "--nosignature", path], timeout=30)
                info["depends"] = [d for d in out.splitlines() if d and not d.startswith("rpmlib(")
                                   and not d.startswith("/")][:60]
        elif t == "deb":
            if which("dpkg-deb"):
                rc, out, _ = run(["dpkg-deb", "-f", path], timeout=30)
            else:
                out = _deb_control_py(path)
            f = _parse_control(out)
            desc = f.get("Description", "")
            info.update(name=f.get("Package", ""), version=f.get("Version", ""), arch=f.get("Architecture", ""),
                        summary=desc.split("\n")[0], description="\n".join(desc.split("\n")[1:]).replace("\n.", "\n"),
                        homepage=f.get("Homepage", ""),
                        depends=[d.strip() for d in f.get("Depends", "").split(",") if d.strip()])
        elif t == "pacman":
            rc, out, _ = run(["tar", "-xOf", path, ".PKGINFO"], timeout=60)
            kv = {}
            for line in out.splitlines():
                if " = " in line and not line.startswith("#"):
                    k, v = line.split(" = ", 1)
                    kv.setdefault(k.strip(), []).append(v.strip())
            g = lambda k: (kv.get(k) or [""])[0]  # noqa
            info.update(name=g("pkgname"), version=g("pkgver"), arch=g("arch"), summary=g("pkgdesc"),
                        homepage=g("url"), license=", ".join(kv.get("license", [])),
                        depends=kv.get("depend", []))
        elif t == "pkgbuild":
            info.update(parse_pkgbuild(path))
        elif t == "flatpakref":
            cp = configparser.ConfigParser(interpolation=None)
            cp.read(path, encoding="utf-8")
            s = cp["Flatpak Ref"] if cp.has_section("Flatpak Ref") else {}
            info.update(name=s.get("Name", ""), version=s.get("Branch", "stable"), arch="any",
                        summary=s.get("Title", "") or s.get("Comment", ""),
                        description=s.get("Description", ""), homepage=s.get("Homepage", ""),
                        icon=s.get("Icon", ""))
        elif t == "snap":
            if which("unsquashfs"):
                rc, out, _ = run(["unsquashfs", "-cat", path, "meta/snap.yaml"], timeout=30)
                for line in out.splitlines():
                    if ":" in line and not line.startswith(" "):
                        k, v = line.split(":", 1)
                        v = v.strip().strip("'\"")
                        if k == "name":
                            info["name"] = v
                        elif k == "version":
                            info["version"] = v
                        elif k == "summary":
                            info["summary"] = v
                        elif k == "confinement":
                            info["classic"] = v == "classic"
        if not info["name"]:
            n = re.sub(r"(?i)\.(rpm|deb|flatpakref|flatpak|snap|appimage|pkg\.tar.*)$", "", base)
            n = re.sub(r"(?i)[._-](x86_64|amd64|aarch64|arm64|noarch|all|any|i686)$", "", n)
            m = re.match(r"(.+?)[-_]v?(\d[\w.+~:-]*)$", n)
            info["name"], info["version"] = (m.group(1), info["version"] or m.group(2)) if m else (n, info["version"])
    except Exception as e:  # noqa
        info["reason"] = f"chyba čtení: {e}"
    check_compat(info)
    return info


def check_compat(info):
    pm = detect_pm()
    t = info["type"]
    ok, reason = True, ""
    if t is None:
        ok, reason = False, "neznámý formát"
    elif t == "rpm":
        if pm in ("dnf", "zypper", "rpm-ostree"):
            pass
        elif pm == "apt" and which("alien"):
            reason = "převod přes alien"
        else:
            ok, reason = False, ("RPM na tomto systému nelze (Debian/Ubuntu: nainstalujte alien)"
                                 if pm == "apt" else "RPM na tomto systému nelze nainstalovat")
    elif t == "deb":
        if pm == "apt":
            pass
        elif pm in ("dnf", "zypper") and which("alien"):
            reason = "převod přes alien"
        elif pm == "pacman" and which("debtap"):
            reason = "převod přes debtap"
        else:
            hint = {"dnf": "nainstalujte alien", "zypper": "nainstalujte alien",
                    "pacman": "nainstalujte debtap (AUR)"}.get(pm, "")
            ok, reason = False, "DEB na tomto systému nelze" + (f" ({hint})" if hint else "")
    elif t == "pacman":
        if pm != "pacman":
            ok, reason = False, "balíček pro Arch/Manjaro"
    elif t == "pkgbuild":
        if pm != "pacman" or not which("makepkg"):
            ok, reason = False, "PKGBUILD jde sestavit jen na Arch/Manjaro (makepkg)"
        elif info.get("arch") and not set(info["arch"].lower().split()) & _ARCH_OK:
            ok, reason = False, f"jiná architektura ({info['arch']})"
    elif t in ("flatpakref", "flatpak"):
        if not which("flatpak"):
            ok, reason = False, "chybí flatpak"
    elif t == "snap":
        if not which("snap"):
            ok, reason = False, "chybí snapd"
    if ok and info.get("arch") and t in ("rpm", "deb", "pacman") and info["arch"].lower() not in _ARCH_OK:
        ok, reason = False, f"jiná architektura ({info['arch']})"
    info["compatible"], info["reason"] = ok, reason or info.get("reason", "")
    return info


def installed_version(info):
    n, t = info["name"], info["type"]
    if not n:
        return ""
    if t in ("rpm",) or (t == "deb" and detect_pm() in ("dnf", "zypper")):
        if which("rpm"):
            rc, out, _ = run(["rpm", "-q", "--qf", "%{VERSION}-%{RELEASE}", n])
            return out.strip() if rc == 0 else ""
    if t == "deb" or (t == "rpm" and detect_pm() == "apt"):
        if which("dpkg-query"):
            rc, out, _ = run(["dpkg-query", "-W", "-f=${db:Status-Abbrev}|${Version}", n])
            return out.split("|")[1].strip() if rc == 0 and out.startswith("ii") else ""
    if t in ("pacman", "pkgbuild") and which("pacman"):
        rc, out, _ = run(["pacman", "-Q", n])
        return out.split()[1] if rc == 0 and len(out.split()) > 1 else ""
    if t in ("flatpakref", "flatpak") and which("flatpak"):
        rc, out, _ = run(["flatpak", "info", n])
        if rc == 0:
            m = re.search(r"Version:\s*(\S+)", out)
            return m.group(1) if m else "nainstalováno"
    if t == "snap" and which("snap"):
        rc, out, _ = run(["snap", "list", n])
        lines = out.splitlines()
        return lines[1].split()[1] if rc == 0 and len(lines) > 1 else ""
    return ""


def describe_html(info):
    rows = [("Soubor", info["file"]), ("Typ", TYPE_LABEL.get(info["type"], "?")),
            ("Verze", info["version"]), ("Architektura", info["arch"]), ("Licence", info["license"]),
            ("Velikost souboru", human_size(info["size"])), ("Web", info["homepage"])]
    import html
    h = f"<h3>{html.escape(info['name'])}</h3><p><b>{html.escape(info['summary'])}</b></p>"
    h += "<table>" + "".join(f"<tr><td style='color:gray;padding-right:12px'>{k}</td><td>{html.escape(v)}</td></tr>"
                             for k, v in rows if v) + "</table>"
    if info["description"]:
        h += "<p>" + html.escape(info["description"]).replace("\n", "<br>") + "</p>"
    if info["depends"]:
        h += "<p><b>Závislosti:</b><br>" + html.escape(", ".join(info["depends"])) + "</p>"
    if not info["compatible"]:
        h += f"<p style='color:#e05050'><b>Nelze nainstalovat:</b> {html.escape(info['reason'])}</p>"
    elif info["reason"]:
        h += f"<p style='color:#f0a030'>{html.escape(info['reason'])}</p>"
    return h


# ---------------------------------------------------------------- instalace
def install_ops(infos, flatpak_scope="system", appimage_backend=None):
    """Vrátí seznam (Op, backend_k_obnovení, [infos]). Stejné typy slučuje do jednoho příkazu."""
    pm = detect_pm()
    dnf = "dnf5" if which("dnf5") else "dnf"
    by = {}
    for i in infos:
        if i["compatible"]:
            by.setdefault(i["type"], []).append(i)
    ops = []

    def names(g):
        return ", ".join(i["name"] or i["file"] for i in g)

    def state(i):
        """new | same | older – podle nainstalované verze (stejná verze = přeinstalovat)."""
        inst = i.get("installed")
        if inst is None:
            inst = installed_version(i)
        if not inst or not i.get("version") or inst == "nainstalováno":
            return "new"
        c = vercmp(i["version"], inst)
        return "same" if c == 0 else ("new" if c > 0 else "older")

    for t, g in by.items():
        paths = [i["path"] for i in g]
        q = " ".join(shlex.quote(p) for p in paths)
        if t == "rpm":
            if pm == "dnf":
                parts = {"new": [], "same": [], "older": []}
                for i in g:
                    parts[state(i)].append(shlex.quote(i["path"]))
                steps = []
                if parts["new"]:
                    steps.append(f"{dnf} install -y {' '.join(parts['new'])}")
                if parts["same"]:           # dnf install stejné verze = „Nothing to do“ → přeinstalovat
                    sq = " ".join(parts["same"])
                    steps.append(f"( {dnf} reinstall -y {sq} || rpm -Uvh --replacepkgs {sq} )")
                if parts["older"]:
                    oq = " ".join(parts["older"])
                    steps.append(f"( {dnf} downgrade -y {oq} || rpm -Uvh --oldpackage --replacepkgs {oq} )")
                cmd = ["pkexec", "sh", "-c", "set -e; " + " && ".join(steps)]
            elif pm == "zypper":
                cmd = ["pkexec", "zypper", "-n", "install", "--allow-unsigned-rpm", "--force", "--oldpackage"] + paths
            elif pm == "rpm-ostree":
                cmd = ["rpm-ostree", "install", "--idempotent"] + paths
            else:  # apt + alien
                cmd = ["pkexec", "sh", "-c", f"set -e; d=$(mktemp -d); cd \"$d\"; alien -d --scripts {q}; "
                                             f"apt-get install -y \"$d\"/*.deb; rm -rf \"$d\""]
            ops.append((Op(f"Instalace RPM: {names(g)}", cmd, backend="native"), "native", g))
        elif t == "deb":
            if pm == "apt":
                cmd = ["pkexec", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y",
                       "--reinstall", "--allow-downgrades"] + paths
            elif pm in ("dnf", "zypper"):
                inst = f"{dnf} install -y" if pm == "dnf" else "zypper -n install --allow-unsigned-rpm"
                cmd = ["pkexec", "sh", "-c", f"set -e; d=$(mktemp -d); cd \"$d\"; alien -r --scripts {q}; "
                                             f"{inst} \"$d\"/*.rpm; rm -rf \"$d\""]
            else:  # pacman + debtap
                cmd = ["pkexec", "sh", "-c", f"set -e; d=$(mktemp -d); cd \"$d\"; for f in {q}; do "
                                             f"debtap -Q -o \"$d\" \"$f\"; done; pacman -U --noconfirm \"$d\"/*.pkg.tar.*"]
            ops.append((Op(f"Instalace DEB: {names(g)}", cmd, backend="native"), "native", g))
        elif t == "pacman":       # pacman -U umí novou, stejnou (přeinstalace) i starší verzi
            ops.append((Op(f"Instalace balíčku: {names(g)}", ["pkexec", "pacman", "-U", "--noconfirm"] + paths,
                           backend="native"), "native", g))
        elif t == "pkgbuild":
            for i in g:
                ops.append((Op(f"Sestavení a instalace z PKGBUILD: {i['name']}",
                               ["bash", "-c", makepkg_script(os.path.dirname(i["path"]))],
                               backend="native"), "native", [i]))
        elif t == "flatpakref":
            for i in g:
                ops.append((Op(f"Instalace Flatpak: {i['name']}",
                               ["flatpak", "install", "-y", "--noninteractive", f"--{flatpak_scope}",
                                "--from", i["path"]], backend="flatpak"), "flatpak", [i]))
        elif t == "flatpak":
            for i in g:
                ops.append((Op(f"Instalace Flatpak bundle: {i['file']}",
                               ["flatpak", "install", "-y", "--noninteractive", f"--{flatpak_scope}",
                                "--bundle", i["path"]], backend="flatpak"), "flatpak", [i]))
        elif t == "snap":
            for i in g:
                cmd = ["snap", "install", "--dangerous", i["path"]] + (["--classic"] if i["classic"] else [])
                ops.append((Op(f"Instalace Snap: {i['name']}", cmd, backend="snap"), "snap", [i]))
        elif t == "appimage" and appimage_backend:
            for i in g:
                ops.append((appimage_backend.import_local_op(i["path"]), "appimage", [i]))
    return ops


def register_mime():
    """Nastaví Linux Store jako výchozí aplikaci pro balíčky (per-user, xdg-mime). Vrací (ok, zpráva)."""
    from ..core import APPS_DIR, write_desktop_file
    if not which("xdg-mime"):
        return False, "chybí xdg-mime (balíček xdg-utils)"
    desk = "linuxstore.desktop"
    user_desk = os.path.join(APPS_DIR, desk)
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    system_install = os.path.exists(os.path.join("/usr/share/applications", desk)) and root.startswith("/opt/")
    if system_install:
        # starý uživatelský .desktop (ze spuštění ze zdrojů) by přebil systémový – smazat
        try:
            with open(user_desk, encoding="utf-8") as f:
                if "X-LinuxStore=true" in f.read():
                    os.remove(user_desk)
                    run(["update-desktop-database", APPS_DIR], timeout=20)
        except OSError:
            pass
    else:
        # spuštěno ze zdrojů – vytvoříme uživatelský .desktop ukazující na tuto složku
        icon = os.path.join(root, "data", "linuxstore.svg")
        path = os.path.join(APPS_DIR, desk)
        write_desktop_file(path, "Linux Store", f'env PYTHONPATH="{root}" python3 -m linuxstore %F',
                           icon if os.path.exists(icon) else "system-software-install",
                           "Obchod s aplikacemi", "System;PackageManager;", "linuxstore")
        with open(path, "a", encoding="utf-8") as f:
            f.write("MimeType=" + ";".join(MIME_TYPES) + ";\n")
        run(["update-desktop-database", APPS_DIR], timeout=20)
    rc, out, err = run(["xdg-mime", "default", desk] + MIME_TYPES, timeout=20)
    if rc != 0:
        return False, err or out
    return True, "Soubory .rpm, .deb, .flatpakref, .flatpak a .snap se teď otevírají v Linux Store."


def makepkg_script(directory):
    """makepkg jako běžný uživatel; závislosti a instalaci autorizuje pkexec (PACMAN_AUTH, pacman ≥ 6.0.1)."""
    d = shlex.quote(directory)
    return ("set -e; conf=$(mktemp); "
            "{ echo 'source /etc/makepkg.conf'; "
            "echo '[ -f \"$HOME/.makepkg.conf\" ] && source \"$HOME/.makepkg.conf\"'; "
            "echo '[ -f \"$HOME/.config/pacman/makepkg.conf\" ] && source \"$HOME/.config/pacman/makepkg.conf\"'; "
            "echo 'PACMAN_AUTH=(pkexec)'; } > \"$conf\"; "
            f"cd {d}; makepkg --config \"$conf\" -sif --noconfirm; rm -f \"$conf\"")
