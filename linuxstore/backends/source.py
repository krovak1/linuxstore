"""Instalace ze zdrojových kódů (GitHub) – na všech distribucích.

Pořadí metod (první nalezená vyhrává):
  own-rpm / own-deb / pkgbuild  → vlastní sestavovací skripty / PKGBUILD → normální balíček (lze aktualizovat i odebrat)
  meson, cmake, autotools, cargo, python, go, install.sh, make
"""
import os
import re
import glob
import shlex
import shutil
import tarfile
import subprocess
import urllib.request
from ..core import DATA_DIR, USER_AGENT, which, HOME
from .pkgfile import detect_pm, makepkg_script

SRC_DIR = os.path.join(DATA_DIR, "src")
LABEL = {"own-rpm": "build-rpm.sh → RPM", "own-deb": "build-deb.sh → DEB", "pkgbuild": "PKGBUILD (makepkg)",
         "meson": "Meson", "cmake": "CMake", "autotools": "configure + make", "cargo": "Cargo (Rust)",
         "python": "Python (pip/pipx)", "go": "Go", "installsh": "install.sh", "make": "Makefile"}
PACKAGE_METHODS = ("own-rpm", "own-deb", "pkgbuild")

# soubory, podle kterých se metoda pozná (i vzdáleně přes raw.githubusercontent.com)
MARKERS = [("own-rpm", ["build-rpm.sh"]), ("own-deb", ["build-deb.sh"]),
           ("pkgbuild", ["PKGBUILD", "packaging/PKGBUILD", "pkg/PKGBUILD", "arch/PKGBUILD"]),
           ("meson", ["meson.build"]), ("cmake", ["CMakeLists.txt"]),
           ("autotools", ["configure", "configure.ac", "autogen.sh"]), ("cargo", ["Cargo.toml"]),
           ("python", ["pyproject.toml", "setup.py"]), ("go", ["go.mod"]), ("installsh", ["install.sh"]),
           ("make", ["Makefile", "makefile"])]

# nástroje pro sestavení: metoda → (příkaz, {pm: balíčky})
TOOLS = {
    "own-rpm": [("rpmbuild", {"dnf": "rpm-build", "zypper": "rpm-build"})],
    "own-deb": [("dpkg-deb", {"apt": "dpkg-dev"})],
    "pkgbuild": [("makepkg", {"pacman": "base-devel"}), ("fakeroot", {"pacman": "base-devel"})],
    "meson": [("meson", {"dnf": "meson", "apt": "meson", "pacman": "meson", "zypper": "meson"}),
              ("ninja", {"dnf": "ninja-build", "apt": "ninja-build", "pacman": "ninja", "zypper": "ninja"}),
              ("cc", {"dnf": "gcc gcc-c++", "apt": "build-essential", "pacman": "base-devel", "zypper": "gcc gcc-c++"})],
    "cmake": [("cmake", {"dnf": "cmake", "apt": "cmake", "pacman": "cmake", "zypper": "cmake"}),
              ("make", {"dnf": "make", "apt": "build-essential", "pacman": "base-devel", "zypper": "make"}),
              ("c++", {"dnf": "gcc-c++", "apt": "build-essential", "pacman": "base-devel", "zypper": "gcc-c++"})],
    "autotools": [("make", {"dnf": "make", "apt": "build-essential", "pacman": "base-devel", "zypper": "make"}),
                  ("cc", {"dnf": "gcc", "apt": "build-essential", "pacman": "base-devel", "zypper": "gcc"}),
                  ("autoreconf", {"dnf": "autoconf automake libtool", "apt": "autoconf automake libtool",
                                  "pacman": "autoconf automake libtool", "zypper": "autoconf automake libtool"})],
    "make": [("make", {"dnf": "make gcc", "apt": "build-essential", "pacman": "base-devel", "zypper": "make gcc"})],
    "cargo": [("cargo", {"dnf": "cargo", "apt": "cargo", "pacman": "rust", "zypper": "cargo"})],
    "go": [("go", {"dnf": "golang", "apt": "golang", "pacman": "go", "zypper": "go"})],
    "python": [("pip3", {"dnf": "python3-pip", "apt": "python3-pip", "pacman": "python-pip",
                         "zypper": "python3-pip"})],
}


def available_methods(pm=None):
    pm = pm or detect_pm()
    allowed = []
    for m, _files in MARKERS:
        if m == "own-rpm" and pm not in ("dnf", "zypper"):
            continue
        if m == "own-deb" and pm != "apt":
            continue
        if m == "pkgbuild" and pm != "pacman":
            continue
        allowed.append(m)
    return allowed


def detect_local(root, pm=None):
    """(metoda, adresář) podle souborů v rozbaleném zdrojovém kódu."""
    allowed = available_methods(pm)
    for m, files in MARKERS:
        if m not in allowed:
            continue
        for f in files:
            p = os.path.join(root, f)
            if os.path.isfile(p):
                return m, os.path.dirname(p)
    return None, root


def detect_remote(full, branch, pm=None):
    """Zjistí metodu bez stahování – HEAD na raw.githubusercontent.com (nepočítá se do limitu API)."""
    allowed = available_methods(pm)
    for m, files in MARKERS:
        if m not in allowed:
            continue
        for f in files:
            u = f"https://raw.githubusercontent.com/{full}/{branch}/{f}"
            try:
                req = urllib.request.Request(u, method="HEAD", headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=8) as r:
                    if r.status == 200:
                        return m
            except Exception:
                continue
    return None


def tarball_url(full, tag=None, branch=None):
    if tag:
        return f"https://github.com/{full}/archive/refs/tags/{urllib.request.quote(tag)}.tar.gz"
    return f"https://github.com/{full}/archive/refs/heads/{urllib.request.quote(branch or 'main')}.tar.gz"


def fetch(full, url, log, progress):
    """Stáhne a bezpečně rozbalí zdrojový kód do ~/.local/share/linuxstore/src/<vlastník>_<repo>/."""
    dest = os.path.join(SRC_DIR, full.replace("/", "_"))
    tmp = dest + ".tar.gz"
    os.makedirs(SRC_DIR, exist_ok=True)
    log(f"Stahuji zdrojový kód {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if total:
                progress(int(done * 100 / total))
    progress(-1)
    if os.path.isdir(dest):
        shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(dest)
    with tarfile.open(tmp) as t:
        base = os.path.realpath(dest)
        members = []
        for m in t.getmembers():
            target = os.path.realpath(os.path.join(dest, m.name))
            if not target.startswith(base + os.sep) or m.isdev():
                continue                      # ochrana proti „../“ a speciálním souborům
            if (m.issym() or m.islnk()) and not os.path.realpath(
                    os.path.join(os.path.dirname(target), m.linkname)).startswith(base + os.sep):
                continue
            members.append(m)
        t.extractall(dest, members=members)
    os.remove(tmp)
    subdirs = [d for d in glob.glob(os.path.join(dest, "*")) if os.path.isdir(d)]
    return subdirs[0] if len(subdirs) == 1 else dest


def run(cmd, log, cwd=None, env=None):
    """Spustí příkaz (bash -c pro řetězec) a streamuje výstup do logu. Výjimka při chybě."""
    if isinstance(cmd, str):
        cmd = ["bash", "-c", cmd]
    log("$ " + (cmd[2] if cmd[:2] == ["bash", "-c"] else " ".join(cmd)))
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for raw in iter(p.stdout.readline, b""):
        line = raw.decode("utf-8", "replace").rstrip()
        if line:
            log(line)
    if p.wait() != 0:
        raise RuntimeError(f"Sestavení selhalo (kód {p.returncode}) – podrobnosti v logu úlohy.")


def ensure_tools(method, log):
    """Doinstaluje chybějící nástroje pro sestavení (jedno potvrzení heslem)."""
    pm = detect_pm()
    pkgs = []
    for exe, by_pm in TOOLS.get(method, []):
        if exe == "pip3" and (which("pipx") or which("pip3") or which("pip")):
            continue
        if not which(exe) and by_pm.get(pm):
            pkgs += by_pm[pm].split()
    pkgs = list(dict.fromkeys(pkgs))
    if not pkgs:
        return
    log("Doinstaluji nástroje pro sestavení: " + " ".join(pkgs))
    inst = {"dnf": f"{'dnf5' if which('dnf5') else 'dnf'} install -y", "apt": "apt-get install -y",
            "pacman": "pacman -S --noconfirm --needed", "zypper": "zypper -n install"}.get(pm)
    if inst:
        run(["pkexec", "sh", "-c", f"{inst} {' '.join(shlex.quote(p) for p in pkgs)}"], log)


def build_and_install(method, srcdir, log, progress, install_packages):
    """Sestaví a nainstaluje. Vrací dict pro registr (pkgname, kind, uninstall…).

    install_packages(paths) – nainstaluje hotové balíčky (RPM/DEB) přes pkgfile.install_ops.
    """
    ensure_tools(method, log)
    jobs = f"-j{os.cpu_count() or 2}"
    local_bin = os.path.join(HOME, ".local", "bin")
    if method in ("own-rpm", "own-deb"):
        script = "build-rpm.sh" if method == "own-rpm" else "build-deb.sh"
        shutil.rmtree(os.path.join(srcdir, "dist"), ignore_errors=True)
        run(["bash", script], log, cwd=srcdir)
        ext = "*.rpm" if method == "own-rpm" else "*.deb"
        pkgs = [p for p in glob.glob(os.path.join(srcdir, "dist", ext)) if not p.endswith(".src.rpm")]
        if not pkgs:
            raise RuntimeError(f"{script} nevytvořil žádný balíček v dist/.")
        names = install_packages(pkgs)
        return {"kind": "rpm" if method == "own-rpm" else "deb", "pkgname": names[0] if names else ""}
    if method == "pkgbuild":
        from .pkgfile import parse_pkgbuild
        meta = parse_pkgbuild(os.path.join(srcdir, "PKGBUILD"))
        run(["bash", "-c", makepkg_script(srcdir)], log)
        return {"kind": "pacman", "pkgname": meta.get("name", "")}
    if method == "meson":
        run("meson setup _build --prefix=/usr/local --buildtype=release --wipe 2>/dev/null || "
            "meson setup _build --prefix=/usr/local --buildtype=release && ninja -C _build", log, cwd=srcdir)
        run(["pkexec", "ninja", "-C", os.path.join(srcdir, "_build"), "install"], log)
        return {"kind": "source", "uninstall": ["pkexec", "ninja", "-C", os.path.join(srcdir, "_build"), "uninstall"]}
    if method == "cmake":
        run(f"cmake -S . -B _build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr/local && "
            f"cmake --build _build {jobs}", log, cwd=srcdir)
        run(["pkexec", "cmake", "--install", os.path.join(srcdir, "_build")], log)
        man = os.path.join(srcdir, "_build", "install_manifest.txt")
        return {"kind": "source", "uninstall": ["pkexec", "sh", "-c", f"xargs -d '\\n' rm -f < {shlex.quote(man)}"]}
    if method == "autotools":
        run(f"[ -x configure ] || {{ [ -x autogen.sh ] && ./autogen.sh || autoreconf -fi; }}; "
            f"./configure --prefix=/usr/local && make {jobs}", log, cwd=srcdir)
        run(["pkexec", "make", "-C", srcdir, "install"], log)
        return {"kind": "source", "uninstall": ["pkexec", "make", "-C", srcdir, "uninstall"]}
    if method == "make":
        run(f"make {jobs}", log, cwd=srcdir)
        run(["pkexec", "make", "-C", srcdir, "install", "PREFIX=/usr/local"], log)
        return {"kind": "source", "uninstall": ["pkexec", "make", "-C", srcdir, "uninstall", "PREFIX=/usr/local"]}
    if method == "cargo":
        name = ""
        try:
            m = re.search(r'^\[package\][^\[]*?^name\s*=\s*"([^"]+)"',
                          open(os.path.join(srcdir, "Cargo.toml"), encoding="utf-8").read(), re.M | re.S)
            name = m.group(1) if m else ""
        except OSError:
            pass
        run(["cargo", "install", "--path", srcdir, "--root", os.path.join(HOME, ".local"), "--force"], log)
        return {"kind": "source", "uninstall": ["cargo", "uninstall", "--root", os.path.join(HOME, ".local"), name]
                if name else None, "note": f"spustitelné soubory v {local_bin}"}
    if method == "python":
        if which("pipx"):
            run(["pipx", "install", "--force", srcdir], log)
            name = os.path.basename(srcdir).rsplit("-", 1)[0]
            return {"kind": "source", "uninstall": ["pipx", "uninstall", name]}
        run([sys_python(), "-m", "pip", "install", "--user", "--break-system-packages", srcdir], log)
        return {"kind": "source", "uninstall": None, "note": "nainstalováno přes pip --user"}
    if method == "go":
        os.makedirs(local_bin, exist_ok=True)
        env = dict(os.environ, GOBIN=local_bin)
        before = set(os.listdir(local_bin))
        run(["go", "install", "./..."], log, cwd=srcdir, env=env)
        new = sorted(set(os.listdir(local_bin)) - before)
        return {"kind": "source", "uninstall": ["rm", "-f"] + [os.path.join(local_bin, n) for n in new] if new else None}
    if method == "installsh":
        run(["pkexec", "bash", os.path.join(srcdir, "install.sh")], log, cwd=srcdir)
        un = os.path.join(srcdir, "uninstall.sh")
        return {"kind": "source", "uninstall": ["pkexec", "bash", un] if os.path.isfile(un) else None}
    raise RuntimeError("Nerozpoznaný způsob sestavení.")


def sys_python():
    return shutil.which("python3") or "python3"
