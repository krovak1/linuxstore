"""Webové aplikace – weby jako samostatné okno (Chromium --app) s ikonou v menu."""
import os
import shutil
import urllib.parse
from .base import Backend, Op
from ..core import (AppEntry, which, DATA_DIR, APPS_DIR, write_desktop_file, launch_detached,
                    load_json, save_json, http_get, safe_id, find_desktop_file, parse_desktop_exec)

REGISTRY = os.path.join(DATA_DIR, "webapps.json")
ICONS = os.path.join(DATA_DIR, "icons")
PROFILES = os.path.join(DATA_DIR, "webprofiles")

# (název, url, kategorie, popis)
CATALOG = [
    ("WhatsApp", "https://web.whatsapp.com", "Internet", "Zprávy a hovory WhatsApp"),
    ("Messenger", "https://www.messenger.com", "Internet", "Facebook Messenger"),
    ("Telegram Web", "https://web.telegram.org", "Internet", "Komunikátor Telegram"),
    ("Discord", "https://discord.com/app", "Internet", "Hlasový a textový chat"),
    ("Slack", "https://app.slack.com/client", "Internet", "Týmová komunikace"),
    ("Microsoft Teams", "https://teams.microsoft.com", "Kancelář", "Schůzky a chat Microsoft Teams"),
    ("Outlook", "https://outlook.office.com/mail/", "Kancelář", "Pošta a kalendář Microsoft 365"),
    ("Outlook Kalendář", "https://outlook.office.com/calendar/", "Kancelář", "Kalendář Microsoft 365"),
    ("Microsoft 365", "https://www.office.com", "Kancelář", "Word, Excel, PowerPoint online"),
    ("OneDrive", "https://onedrive.live.com", "Kancelář", "Cloudové úložiště Microsoft"),
    ("Gmail", "https://mail.google.com", "Internet", "Pošta Google"),
    ("Google Kalendář", "https://calendar.google.com", "Kancelář", "Kalendář Google"),
    ("Google Disk", "https://drive.google.com", "Kancelář", "Cloudové úložiště Google"),
    ("Google Dokumenty", "https://docs.google.com", "Kancelář", "Online dokumenty"),
    ("Google Keep", "https://keep.google.com", "Kancelář", "Poznámky"),
    ("Google Mapy", "https://maps.google.com", "Nástroje", "Mapy a navigace"),
    ("Seznam Email", "https://email.seznam.cz", "Internet", "Pošta Seznam.cz"),
    ("Mapy.cz", "https://mapy.cz", "Nástroje", "Turistické a automapy"),
    ("YouTube", "https://www.youtube.com", "Multimédia", "Videa"),
    ("YouTube Music", "https://music.youtube.com", "Multimédia", "Hudební streaming"),
    ("Spotify", "https://open.spotify.com", "Multimédia", "Hudební streaming"),
    ("Deezer", "https://www.deezer.com", "Multimédia", "Hudební streaming"),
    ("Tidal", "https://listen.tidal.com", "Multimédia", "Hudba ve vysoké kvalitě"),
    ("Netflix", "https://www.netflix.com", "Multimédia", "Filmy a seriály"),
    ("Disney+", "https://www.disneyplus.com", "Multimédia", "Filmy a seriály"),
    ("iVysílání ČT", "https://www.ceskatelevize.cz/ivysilani/", "Multimédia", "Archiv České televize"),
    ("Twitch", "https://www.twitch.tv", "Multimédia", "Živé přenosy"),
    ("ChatGPT", "https://chatgpt.com", "Nástroje", "AI asistent"),
    ("Claude", "https://claude.ai", "Nástroje", "AI asistent od Anthropic"),
    ("Notion", "https://www.notion.so", "Kancelář", "Poznámky a projekty"),
    ("Trello", "https://trello.com", "Kancelář", "Kanban nástěnky"),
    ("Todoist", "https://app.todoist.com", "Kancelář", "Úkoly"),
    ("Figma", "https://www.figma.com", "Grafika", "Návrh UI"),
    ("Canva", "https://www.canva.com", "Grafika", "Grafický editor"),
    ("Photopea", "https://www.photopea.com", "Grafika", "Online editor obrázků ve stylu Photoshopu"),
    ("Excalidraw", "https://excalidraw.com", "Grafika", "Kreslení diagramů"),
    ("draw.io", "https://app.diagrams.net", "Kancelář", "Diagramy a schémata"),
    ("GitHub", "https://github.com", "Vývoj", "Hosting Git repozitářů"),
    ("GitLab", "https://gitlab.com", "Vývoj", "DevOps platforma"),
    ("VS Code Web", "https://vscode.dev", "Vývoj", "Editor kódu v prohlížeči"),
    ("Proton Mail", "https://mail.proton.me", "Internet", "Šifrovaná pošta"),
    ("pCloud", "https://my.pcloud.com", "Kancelář", "Cloudové úložiště"),
    ("Reddit", "https://www.reddit.com", "Internet", "Diskuze"),
    ("X (Twitter)", "https://x.com", "Internet", "Sociální síť"),
    ("Facebook", "https://www.facebook.com", "Internet", "Sociální síť"),
    ("Instagram", "https://www.instagram.com", "Internet", "Sociální síť"),
    ("LinkedIn", "https://www.linkedin.com", "Internet", "Profesní síť"),
]

# (popis, spustitelný příkaz) – Chromium jádro umí --app režim
BROWSERS = [
    ("Google Chrome", ["google-chrome-stable"]), ("Google Chrome", ["google-chrome"]),
    ("Chromium", ["chromium-browser"]), ("Chromium", ["chromium"]),
    ("Brave", ["brave-browser"]), ("Brave", ["brave"]),
    ("Microsoft Edge", ["microsoft-edge-stable"]), ("Microsoft Edge", ["microsoft-edge"]),
    ("Vivaldi", ["vivaldi-stable"]), ("Vivaldi", ["vivaldi"]),
    ("Chrome (Flatpak)", ["flatpak", "run", "com.google.Chrome"]),
    ("Chromium (Flatpak)", ["flatpak", "run", "org.chromium.Chromium"]),
    ("Brave (Flatpak)", ["flatpak", "run", "com.brave.Browser"]),
    ("Edge (Flatpak)", ["flatpak", "run", "com.microsoft.Edge"]),
    ("Firefox", ["firefox"]),
    ("Firefox (Flatpak)", ["flatpak", "run", "org.mozilla.firefox"]),
]


def _flatpak_has(app_id):
    for base in ("/var/lib/flatpak/app", os.path.expanduser("~/.local/share/flatpak/app")):
        if os.path.isdir(os.path.join(base, app_id)):
            return True
    return False


def available_browsers():
    res, seen = [], set()
    for label, cmd in BROWSERS:
        ok = _flatpak_has(cmd[2]) if cmd[0] == "flatpak" else bool(which(cmd[0]))
        if ok and label not in seen:
            seen.add(label)
            res.append((label, cmd))
    return res


def favicon_url(url):
    host = urllib.parse.urlparse(url).netloc
    return f"https://www.google.com/s2/favicons?domain={host}&sz=128"


class WebBackend(Backend):
    id = "web"
    label = "Web aplikace"
    color = "#d4a017"

    def origins(self):
        return ["katalog", "vlastní"]

    def _reg(self):
        return load_json(REGISTRY, {})

    def _entry(self, name, url, cat, desc, origin="katalog"):
        return AppEntry(backend=self.id, id=safe_id(name.lower()), name=name, summary=desc,
                        description=f"<p>{desc}</p><p>Spouští <b>{url}</b> v samostatném okně prohlížeče "
                                    f"s vlastním profilem a ikonou v nabídce aplikací.</p>",
                        icon=favicon_url(url), categories=[cat], homepage=url, origin=origin,
                        version="web", developer=urllib.parse.urlparse(url).netloc,
                        extra={"url": url})

    def load_catalog(self, log=print):
        apps = [self._entry(*c) for c in CATALOG]
        ids = {a.id for a in apps}
        for app_id, r in self._reg().items():
            if app_id not in ids:
                apps.append(self._entry(r["name"], r["url"], r.get("category", "Internet"),
                                        r.get("summary", "Vlastní webová aplikace"), "vlastní"))
        return apps

    def installed(self):
        res = {}
        for app_id, r in self._reg().items():
            if os.path.exists(r.get("desktop", "")):
                e = self._entry(r["name"], r["url"], r.get("category", "Internet"),
                                r.get("summary", ""), r.get("origin", "katalog"))
                if r.get("icon"):
                    e.icon = r["icon"]
                res[app_id] = e
        return res

    def browser_cmd(self):
        avail = available_browsers()
        pref = self.config["web_browser"]
        for label, cmd in avail:
            if label == pref:
                return label, cmd
        return avail[0] if avail else (None, None)

    def install(self, app, category=None):
        def job(log, progress):
            label, cmd = self.browser_cmd()
            if not cmd:
                raise RuntimeError("Nebyl nalezen žádný prohlížeč (Chrome, Chromium, Brave, Edge, Firefox).")
            url = app.extra.get("url") or app.homepage
            os.makedirs(ICONS, exist_ok=True)
            icon = "applications-internet"
            try:
                p = os.path.join(ICONS, f"web-{app.id}.png")
                with open(p, "wb") as f:
                    f.write(http_get(favicon_url(url)))
                icon = p
            except Exception as e:
                log(f"Ikonu se nepodařilo stáhnout: {e}")
            wmclass = f"WebApp-{app.id}"
            if "Firefox" in label:
                exec_cmd = " ".join(cmd) + f' --new-window "{url}"'
            else:
                profile = os.path.join(PROFILES, app.id)
                os.makedirs(profile, exist_ok=True)
                exec_cmd = " ".join(cmd) + f' --app="{url}" --class={wmclass} --user-data-dir="{profile}"'
            desk = os.path.join(APPS_DIR, f"linuxstore-web-{app.id}.desktop")
            cat = (category or (app.categories[0] if app.categories else "Internet"))
            fd_cat = {"Internet": "Network;", "Kancelář": "Office;", "Multimédia": "AudioVideo;",
                      "Grafika": "Graphics;", "Vývoj": "Development;", "Nástroje": "Utility;"}.get(cat, "Network;")
            write_desktop_file(desk, app.name, exec_cmd, icon, app.summary, fd_cat, wmclass)
            reg = self._reg()
            reg[app.id] = {"name": app.name, "url": url, "category": cat, "summary": app.summary,
                           "desktop": desk, "icon": icon, "browser": label, "origin": app.origin}
            save_json(REGISTRY, reg)
            log(f"Webová aplikace vytvořena ({label}).")
        return Op(f"Vytvoření webové aplikace {app.name}", func=job, backend=self.id)

    def add_custom_op(self, name, url, category):
        if not url.startswith("http"):
            url = "https://" + url
        e = self._entry(name, url, category, "Vlastní webová aplikace", "vlastní")
        return self.install(e, category)

    def remove(self, app):
        def job(log, progress):
            reg = self._reg()
            r = reg.pop(app.id, None) or {}
            for p in (r.get("desktop"), r.get("icon")):
                if p and os.path.isfile(p):
                    os.remove(p)
            prof = os.path.join(PROFILES, app.id)
            if os.path.isdir(prof):
                shutil.rmtree(prof, ignore_errors=True)
            save_json(REGISTRY, reg)
            log("Odebráno.")
        return Op(f"Odebrání webové aplikace {app.name}", func=job, backend=self.id)

    def launch(self, app):
        r = self._reg().get(app.id)
        cmd = parse_desktop_exec(r["desktop"]) if r else None
        return bool(cmd) and launch_detached(cmd)
