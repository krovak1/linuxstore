"""Společné utility, datový model aplikace a konfigurace."""
import os
import re
import sys
import json
import time
import shlex
import shutil
import hashlib
import subprocess
import urllib.request
from dataclasses import dataclass, field

_REAL_WIN = sys.platform.startswith("win")
IS_WIN = _REAL_WIN or os.environ.get("WINSTORE_PREVIEW") == "1"     # náhled Windows UI na Linuxu (vývoj)
APP_NAME = "WinStore" if IS_WIN else "Linux Store"
VERSION = "2.0.1"
USER_AGENT = f"LinuxStore/{VERSION} (+https://github.com/krovak1)"

HOME = os.path.expanduser("~")
if IS_WIN:
    _LOCAL = os.environ.get("LOCALAPPDATA", os.path.join(HOME, "AppData", "Local"))
    CACHE_DIR = os.path.join(_LOCAL, "WinStore", "cache")
    CONFIG_DIR = os.path.join(os.environ.get("APPDATA", os.path.join(HOME, "AppData", "Roaming")), "WinStore")
    DATA_DIR = os.path.join(_LOCAL, "WinStore", "data")
    APPS_DIR = os.path.join(DATA_DIR, "shortcuts")
else:
    CACHE_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.join(HOME, ".cache")), "linuxstore")
    CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config")), "linuxstore")
    DATA_DIR = os.path.join(os.environ.get("XDG_DATA_HOME", os.path.join(HOME, ".local", "share")), "linuxstore")
    APPS_DIR = os.path.join(os.environ.get("XDG_DATA_HOME", os.path.join(HOME, ".local", "share")), "applications")
ICON_CACHE = os.path.join(CACHE_DIR, "icons")
for _d in (CACHE_DIR, CONFIG_DIR, DATA_DIR, ICON_CACHE):
    os.makedirs(_d, exist_ok=True)

# ---------------------------------------------------------------- kategorie
CATEGORIES = [
    ("Multimédia", "🎵"), ("Grafika", "🎨"), ("Internet", "🌐"), ("Kancelář", "📄"),
    ("Vývoj", "💻"), ("Hry", "🎮"), ("Vzdělávání", "🎓"), ("Věda", "🔬"),
    ("Systém", "⚙"), ("Nástroje", "🧰"),
]
_FD_MAP = {
    "audiovideo": "Multimédia", "audio": "Multimédia", "video": "Multimédia", "music": "Multimédia",
    "player": "Multimédia", "tv": "Multimédia",
    "graphics": "Grafika", "photography": "Grafika", "2dgraphics": "Grafika", "3dgraphics": "Grafika",
    "network": "Internet", "webbrowser": "Internet", "email": "Internet", "chat": "Internet",
    "instantmessaging": "Internet", "filetransfer": "Internet", "p2p": "Internet",
    "office": "Kancelář", "wordprocessor": "Kancelář", "spreadsheet": "Kancelář", "finance": "Kancelář",
    "development": "Vývoj", "ide": "Vývoj", "texteditor": "Vývoj",
    "game": "Hry", "games": "Hry",
    "education": "Vzdělávání", "science": "Věda", "math": "Věda", "astronomy": "Věda",
    "system": "Systém", "settings": "Systém", "security": "Systém", "monitor": "Systém",
    "utility": "Nástroje", "utilities": "Nástroje", "accessories": "Nástroje", "archiving": "Nástroje",
    # snap sekce
    "development-tools": "Vývoj", "productivity": "Kancelář", "photo-and-video": "Grafika",
    "music-and-audio": "Multimédia", "social": "Internet", "server-and-cloud": "Systém",
    "devices-and-iot": "Systém", "news-and-weather": "Internet", "entertainment": "Multimédia",
    "art-and-design": "Grafika", "books-and-reference": "Vzdělávání", "health-and-fitness": "Nástroje",
    "personalisation": "Systém", "featured": None, "monitoring": "Systém", "robotics": "Věda",
    # štítky winget / Chocolatey
    "browser": "Internet", "web": "Internet", "mail": "Internet", "messenger": "Internet", "vpn": "Internet",
    "ftp": "Internet", "torrent": "Internet", "media": "Multimédia", "multimedia": "Multimédia",
    "videoplayer": "Multimédia", "mediaplayer": "Multimédia", "streaming": "Multimédia", "codec": "Multimédia",
    "image": "Grafika", "photo": "Grafika", "design": "Grafika", "3d": "Grafika", "drawing": "Grafika",
    "dev": "Vývoj", "programming": "Vývoj", "git": "Vývoj", "editor": "Vývoj", "sdk": "Vývoj", "python": "Vývoj",
    "nodejs": "Vývoj", "java": "Vývoj", "pdf": "Kancelář", "notes": "Kancelář", "productivity": "Kancelář",
    "gaming": "Hry", "steam": "Hry", "emulator": "Hry", "admin": "Systém", "driver": "Systém", "drivers": "Systém",
    "backup": "Systém", "antivirus": "Systém", "terminal": "Vývoj", "compression": "Nástroje", "zip": "Nástroje",
    "tools": "Nástroje", "tool": "Nástroje", "screenshot": "Nástroje", "file-manager": "Nástroje",
}


def normalize_categories(cats):
    out = []
    for c in cats or []:
        n = _FD_MAP.get(str(c).lower().replace(" ", ""))
        if n and n not in out:
            out.append(n)
    return out


# ---------------------------------------------------------------- AppEntry
@dataclass
class AppEntry:
    backend: str                     # flatpak | snap | appimage | native | web
    id: str
    name: str
    summary: str = ""
    description: str = ""            # jednoduché HTML
    icon: str = ""                   # cesta, URL nebo "theme:jmeno"
    categories: list = field(default_factory=list)
    version: str = ""
    developer: str = ""
    license: str = ""
    homepage: str = ""
    origin: str = ""                 # remote / repozitář / katalog
    size: int = 0
    screenshots: list = field(default_factory=list)
    installed: bool = False
    update: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def key(self):
        return f"{self.backend}:{self.origin}:{self.id}"

    @property
    def merge_key(self):
        return re.sub(r"[^a-z0-9]", "", self.name.lower())


# ---------------------------------------------------------------- konfigurace
DEFAULT_CONFIG = {
    "backends": {"flatpak": True, "snap": True, "appimage": True, "native": True, "web": True,
                 "local": True, "aur": True, "winget": True, "choco": True, "github": True},
    "disabled_origins": [],
    "merge_duplicates": True,
    "priority": (["github", "winget", "choco"] if IS_WIN else
                 ["github", "flatpak", "native", "local", "aur", "snap", "appimage", "web"]),
    "github_sources": None,           # None = výchozí ["krovak1"]
    "github_token": "",
    "github_mode": "fallback",        # binary | fallback (zdroje, když chybí balíček) | source
    "default_store": None,            # None = zeptat se při prvním spuštění (Linux)
    "autostart_updates": True,        # Linux: hlídač aktualizací na pozadí po přihlášení
    "tray_always": False,             # ikona v oznamovací oblasti i bez aktualizací
    "choco_setup_done": False,
    "local_dirs": [],
    "mime_registered": False,
    "file_autoinstall": True,         # dvojklik na balíček = rovnou instalovat
    "flatpak_scope": "auto",          # auto | user | system
    "appimage_dir": os.path.join(HOME, "Applications"),
    "web_browser": "auto",
    "only_with_icon": False,
    "view": "grid",
    "theme": "dark",
    "ignored_updates": [],
    "update_interval_h": 6,           # 0 = automatická kontrola vypnuta
    "notify_updates": True,
    "sort": "relevance",
}


class Config:
    path = os.path.join(CONFIG_DIR, "config.json")

    def __init__(self):
        self.data = json.loads(json.dumps(DEFAULT_CONFIG))
        try:
            with open(self.path, encoding="utf-8") as f:
                user = json.load(f)
            for k, v in user.items():
                if isinstance(v, dict) and isinstance(self.data.get(k), dict):
                    self.data[k].update(v)
                else:
                    self.data[k] = v
        except Exception:
            pass

    def __getitem__(self, k):
        return self.data.get(k)

    def __setitem__(self, k, v):
        self.data[k] = v
        self.save()

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass


# ---------------------------------------------------------------- procesy, síť
def which(cmd):
    return shutil.which(cmd)


def run(cmd, timeout=120):
    """Spustí příkaz a vrátí (rc, stdout, stderr). Nikdy nevyhazuje výjimku."""
    env = dict(os.environ, LC_ALL="C", LANG="C")
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env,
                           encoding="utf-8", errors="replace",
                           creationflags=0x08000000 if _REAL_WIN else 0)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:  # noqa
        return -1, "", str(e)


def http_get(url, timeout=25, headers=None):
    h = {"User-Agent": USER_AGENT}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def http_json(url, timeout=25, headers=None):
    return json.loads(http_get(url, timeout, headers).decode("utf-8", "replace"))


def cached_get(url, name, max_age=86400, timeout=40):
    """Stáhne URL s diskovou cache; při chybě sítě vrátí starou kopii."""
    path = os.path.join(CACHE_DIR, name)
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age:
        with open(path, "rb") as f:
            return f.read()
    try:
        data = http_get(url, timeout)
        with open(path, "wb") as f:
            f.write(data)
        return data
    except Exception:
        if os.path.exists(path):
            with open(path, "rb") as f:
                return f.read()
        raise


def url_cache_path(url):
    ext = os.path.splitext(url.split("?")[0])[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif", ".ico"):
        ext = ".img"
    return os.path.join(ICON_CACHE, hashlib.sha1(url.encode()).hexdigest() + ext)


def resource_path(*parts):
    """Cesta k přibaleným datům (zdrojáky i PyInstaller)."""
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def human_size(n):
    if not n:
        return "—"
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"


def safe_id(s):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", s)


# ---------------------------------------------------------------- .desktop soubory
def parse_desktop_exec(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            in_entry = False
            for line in f:
                line = line.strip()
                if line.startswith("["):
                    in_entry = line == "[Desktop Entry]"
                elif in_entry and line.startswith("Exec="):
                    cmd = line[5:]
                    cmd = re.sub(r"%[fFuUdDnNickvm]", "", cmd).replace("%%", "%")
                    return shlex.split(cmd)
    except Exception:
        pass
    return None


def find_desktop_file(desktop_id):
    if not desktop_id:
        return None
    if not desktop_id.endswith(".desktop"):
        desktop_id += ".desktop"
    dirs = [APPS_DIR, "/usr/share/applications", "/usr/local/share/applications",
            "/var/lib/flatpak/exports/share/applications",
            os.path.join(HOME, ".local/share/flatpak/exports/share/applications"),
            "/var/lib/snapd/desktop/applications"]
    for d in dirs:
        p = os.path.join(d, desktop_id)
        if os.path.exists(p):
            return p
    return None


def launch_detached(cmd):
    try:
        if _REAL_WIN:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                             creationflags=0x00000008 | 0x00000200)   # DETACHED_PROCESS | NEW_PROCESS_GROUP
        else:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, start_new_session=True)
        return True
    except Exception:
        return False


def open_url(url):
    if _REAL_WIN:
        try:
            os.startfile(url)    # noqa
            return True
        except OSError:
            return False
    for opener in ("xdg-open", "kde-open", "gio"):
        if which(opener):
            return launch_detached([opener, "open", url] if opener == "gio" else [opener, url])
    return False


def write_desktop_file(path, name, exec_cmd, icon, comment="", categories="", wmclass=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lines = ["[Desktop Entry]", "Type=Application", f"Name={name}", f"Exec={exec_cmd}",
             f"Icon={icon}", "Terminal=false", "X-LinuxStore=true"]
    if comment:
        lines.append(f"Comment={comment}")
    if categories:
        lines.append(f"Categories={categories}")
    if wmclass:
        lines.append(f"StartupWMClass={wmclass}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(path, 0o755)
    if which("update-desktop-database"):
        run(["update-desktop-database", APPS_DIR], timeout=20)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


# ---------------------------------------------------------------- log
LOG_FILE = os.path.join(CACHE_DIR, "linuxstore.log")


def log(msg):
    try:
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 2_000_000:
            os.replace(LOG_FILE, LOG_FILE + ".1")
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass
