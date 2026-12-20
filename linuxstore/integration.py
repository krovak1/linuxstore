"""Linux Store jako výchozí obchod s aplikacemi (KDE Discover, GNOME Software, Pamac) – vratně.

Co dělá (jen pro aktuálního uživatele, v ~/.local a ~/.config):
  • přesměruje spouštěče Discover / GNOME Software / Pamac na Linux Store (i „Spravovat software“
    v nabídce Start, KRunner, odkazy appstream:// z webu)
  • přiřadí Linux Store k balíčkům .rpm .deb .pkg.tar.zst .flatpakref .flatpak .snap
  • vypne jejich upozornění na aktualizace a zapne vlastní kontrolu aktualizací po přihlášení
"""
import os
import glob
from .core import HOME, APPS_DIR, which, run, resource_path, log

MARK = "X-LinuxStore-Override=true"
AUTOSTART = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config")), "autostart")
MIME_DIR = os.path.join(os.environ.get("XDG_DATA_HOME", os.path.join(HOME, ".local", "share")), "mime")

STORES = ["org.kde.discover.desktop", "org.gnome.Software.desktop", "org.manjaro.pamac.manager.desktop",
          "pamac-manager.desktop", "org.manjaro.pamac.installer.desktop", "pamac-installer.desktop",
          "org.kde.discover.urlhandler.desktop", "org.kde.discover-flatpak.desktop",
          "org.kde.discover.snap.desktop", "gnome-software-local-file.desktop",
          "gnome-software-local-file-flatpak.desktop", "gnome-software-local-file-packagekit.desktop",
          "org.gnome.Software.Editor.desktop"]
NOTIFIERS = ["org.kde.discover.notifier.desktop", "gnome-software-service.desktop",
             "pamac-tray.desktop", "pamac-tray-plasma.desktop", "pamac-tray-budgie.desktop",
             "org.manjaro.pamac.tray.desktop"]
SYSTEM_APP_DIRS = ["/usr/share/applications", "/usr/local/share/applications"]
SYSTEM_AUTOSTART = ["/etc/xdg/autostart"]

ALPM_MIME = """<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="application/x-alpm-package">
    <comment>Arch Linux / Manjaro package</comment>
    <comment xml:lang="cs">Balíček pro Arch Linux / Manjaro</comment>
    <generic-icon name="package-x-generic"/>
    <glob pattern="*.pkg.tar.zst" weight="80"/>
    <glob pattern="*.pkg.tar.xz" weight="80"/>
    <glob pattern="*.pkg.tar.gz" weight="80"/>
  </mime-type>
</mime-info>
"""


def launcher():
    """Příkaz pro spuštění Linux Store (instalovaná verze nebo zdrojáky)."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root.startswith("/opt/") and which("linuxstore"):
        return "linuxstore"
    return f'env PYTHONPATH="{root}" python3 -m linuxstore'


def _icon():
    p = resource_path("data", "linuxstore.svg")
    return p if os.path.exists(p) and not p.startswith("/opt/") else "linuxstore"


def _write(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def _ours(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return MARK in f.read()
    except OSError:
        return False


def _system_mimetypes(name):
    for d in SYSTEM_APP_DIRS:
        p = os.path.join(d, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.startswith("MimeType="):
                        return line.strip()[9:]
            return ""
    return None


def is_default():
    return any(_ours(os.path.join(APPS_DIR, n)) for n in STORES)


def found_stores():
    return [n for n in STORES if _system_mimetypes(n) is not None]


def enable(autostart_updates=True):
    """Vrací seznam změn (pro zprávu uživateli)."""
    done = []
    exe = launcher()
    # 1) spouštěče jiných obchodů → Linux Store (skryté, aby v nabídce nebyly dvakrát)
    for name in STORES:
        mt = _system_mimetypes(name)
        if mt is None:
            continue
        target = os.path.join(APPS_DIR, name)
        if os.path.exists(target) and not _ours(target):
            continue          # uživatel má vlastní úpravu – nesahat
        _write(target, ["[Desktop Entry]", "Type=Application", "Name=Linux Store",
                        "Comment=Obchod s aplikacemi", f"Exec={exe} %U", f"Icon={_icon()}",
                        "NoDisplay=true", "Terminal=false", f"MimeType={mt}" if mt else "MimeType=",
                        "StartupWMClass=linuxstore", MARK])
        done.append(f"{name} → Linux Store")
    # 2) typ souboru pro balíčky Arch/Manjaro
    pk = os.path.join(MIME_DIR, "packages", "linuxstore-alpm.xml")
    _write(pk, [ALPM_MIME.strip()])
    if which("update-mime-database"):
        run(["update-mime-database", MIME_DIR], timeout=60)
    # 3) přiřazení souborů a odkazů appstream://
    from .backends.pkgfile import register_mime
    ok, _msg = register_mime()
    if ok:
        done.append("balíčky .rpm .deb .pkg.tar.zst .flatpakref .snap a odkazy appstream:// → Linux Store")
    # 4) upozornění na aktualizace
    for name in NOTIFIERS:
        if any(os.path.exists(os.path.join(d, name)) for d in SYSTEM_AUTOSTART):
            target = os.path.join(AUTOSTART, name)
            if os.path.exists(target) and not _ours(target):
                continue
            _write(target, ["[Desktop Entry]", "Type=Application", f"Name={name}", "Hidden=true", MARK])
            done.append(f"vypnuto upozornění {name}")
    set_autostart(autostart_updates)
    if which("update-desktop-database"):
        run(["update-desktop-database", APPS_DIR], timeout=30)
    if which("kbuildsycoca6"):
        run(["kbuildsycoca6"], timeout=60)
    elif which("kbuildsycoca5"):
        run(["kbuildsycoca5"], timeout=60)
    log("výchozí obchod zapnut: " + "; ".join(done))
    return done


def disable():
    removed = []
    for path in glob.glob(os.path.join(APPS_DIR, "*.desktop")) + glob.glob(os.path.join(AUTOSTART, "*.desktop")):
        if _ours(path) and not os.path.basename(path).startswith("linuxstore"):
            os.remove(path)
            removed.append(os.path.basename(path))
    set_autostart(False)
    if which("update-desktop-database"):
        run(["update-desktop-database", APPS_DIR], timeout=30)
    if which("kbuildsycoca6"):
        run(["kbuildsycoca6"], timeout=60)
    log("výchozí obchod vypnut: " + ", ".join(removed))
    return removed


def set_autostart(on):
    path = os.path.join(AUTOSTART, "linuxstore-updates.desktop")
    if on:
        _write(path, ["[Desktop Entry]", "Type=Application", "Name=Linux Store – hlídání aktualizací",
                      "Comment=Ikona v oznamovací oblasti, upozorní na nové aktualizace",
                      f"Exec={launcher()} --tray", f"Icon={_icon()}", "NoDisplay=true",
                      "X-GNOME-Autostart-Delay=30", "X-KDE-autostart-after=panel",
                      "X-KDE-StartupNotify=false", MARK])
    elif os.path.exists(path):
        os.remove(path)


def check_updates_headless():
    """Spouští se po přihlášení: zjistí počet aktualizací a ukáže upozornění (bez okna)."""
    import time
    from .core import Config
    from .backends import create_backends
    time.sleep(5)
    cfg = Config()
    total, parts = 0, []
    for bid, b in create_backends(cfg).items():
        if bid in ("github", "web", "local", "appimage") or not cfg["backends"].get(bid, True):
            continue
        try:
            if not b.available():
                continue
            n = len(b.updates() or {})
        except Exception as e:  # noqa
            log(f"check-updates {bid}: {e}")
            continue
        if n:
            total += n
            parts.append(f"{b.label}: {n}")
    log(f"check-updates: {total} ({', '.join(parts)})")
    if not total or not which("notify-send"):
        return 0
    rc, out, _ = run(["notify-send", "-a", "Linux Store", "-i", "system-software-update", "-A", "open=Otevřít",
                      "-w", "Linux Store", f"K dispozici je {total} aktualizací\n" + ", ".join(parts)],
                     timeout=3600)
    if out.strip() == "open":
        from .core import launch_detached
        launch_detached(["sh", "-c", launcher() + " --updates"])
    return 0
