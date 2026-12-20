"""Vzhled Linux Store / WinStore – stejný design jako Strážce, Čistič a Stahovač.

Palety: Tmavý, Světlý, Mušle (perleť), Šedý. Hodnoty jsou modulové proměnné – mění se při apply().
"""
import os
import zlib
import tempfile
from functools import lru_cache
from PyQt6.QtCore import Qt, QByteArray, QRectF
from PyQt6.QtGui import QPalette, QColor, QIcon, QPixmap, QPainter

THEMES = {
    "dark": {"label": "Tmavý", "light": False,
             "bg": "#0d1014", "side": "#11151a", "surface": "#161b21", "surface2": "#1c222a",
             "hover": "#232a33", "border": "#262d36", "text": "#e8ebf0", "muted": "#8a94a3",
             "accent": "#14b8a6", "accent2": "#0ea5e9", "ok": "#22c55e", "warn": "#f59e0b",
             "danger": "#ef4444", "sel": "#123a3a"},
    "light": {"label": "Světlý", "light": True,
              "bg": "#f3f5f8", "side": "#ffffff", "surface": "#ffffff", "surface2": "#f0f3f6",
              "hover": "#e8edf2", "border": "#dde3ea", "text": "#141a22", "muted": "#5f6b7a",
              "accent": "#0d9488", "accent2": "#0284c7", "ok": "#16a34a", "warn": "#d97706",
              "danger": "#dc2626", "sel": "#d5f0ec"},
    # Světlý „Mušle“: perleťový podklad, tmavě modrofialová skořápka, duhový lesk perleti
    "mussel": {"label": "Mušle", "light": True, "nacre": True,
               "bg": "#f4f2f8", "side": "#ece9f4", "surface": "#ffffff", "surface2": "#f4f1f9",
               "hover": "#e8e3f2", "border": "#ddd7e8", "text": "#1c1e35", "muted": "#6a6782",
               "accent": "#3d4a8f", "accent2": "#7b5aa6", "ok": "#17876a", "warn": "#c07812",
               "danger": "#c0334f", "sel": "#e1ddf3"},
    "grey": {"label": "Šedý", "light": False,
             "bg": "#24272c", "side": "#2a2e34", "surface": "#30343b", "surface2": "#383d45",
             "hover": "#40454e", "border": "#454b55", "text": "#eceef1", "muted": "#a2a9b4",
             "accent": "#14b8a6", "accent2": "#0ea5e9", "ok": "#22c55e", "warn": "#f59e0b",
             "danger": "#ef4444", "sel": "#1f4a49"},
}
ORDER = ["dark", "light", "mussel", "grey"]

T = {}
NAME, LIGHT = "dark", False
# zpětně kompatibilní názvy (používá je kreslení karet a dialogy)
ACCENT = ACCENT2 = BG = BG2 = BG3 = FG = FG2 = BORDER = HOVER = SIDE = SEL = ""
OK = WARN = DANGER = ""


def _set(name):
    global NAME, LIGHT, ACCENT, ACCENT2, BG, BG2, BG3, FG, FG2, BORDER, HOVER, SIDE, SEL, OK, WARN, DANGER
    if name not in THEMES:
        name = "dark"
    NAME = name
    T.clear()
    T.update(THEMES[name])
    LIGHT = T["light"]
    ACCENT, ACCENT2 = T["accent"], T["accent2"]
    BG, BG2, BG3 = T["bg"], T["surface"], T["surface2"]
    FG, FG2, BORDER, HOVER, SIDE, SEL = T["text"], T["muted"], T["border"], T["hover"], T["side"], T["sel"]
    OK, WARN, DANGER = T["ok"], T["warn"], T["danger"]
    _render.cache_clear()


# ------------------------------------------------------------------ ikony (24×24, tahové – jako Strážce)
ICONS = {
    "home": '<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v10h5v-6h3v6h5V10"/>',
    "installed": '<path d="M12 3 4.5 6v5.5c0 4.6 3.1 8 7.5 9.5 4.4-1.5 7.5-4.9 7.5-9.5V6z"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
    "update": '<path d="M20 12a8 8 0 1 1-2.4-5.7L20 8.5"/><path d="M20 3.5v5h-5"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    "grid": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5"/>',
    "list": '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><circle cx="4.75" cy="6.5" r=".9"/><circle cx="4.75" cy="12" r=".9"/><circle cx="4.75" cy="17.5" r=".9"/>',
    "box": '<path d="M3.5 7.5 12 3.5l8.5 4v9L12 20.5l-8.5-4z"/><path d="M3.5 7.5 12 11.5l8.5-4M12 11.5v9"/>',
    "github": '<path d="M9 19c-4.3 1.4-4.3-2.5-6-3m12 5v-3.5c0-1 .1-1.4-.5-2 2.8-.3 5.5-1.4 5.5-6a4.6 4.6 0 0 0-1.3-3.2 4.2 4.2 0 0 0-.1-3.2s-1.1-.3-3.5 1.3a12.3 12.3 0 0 0-6.2 0C6.5 2.8 5.4 3.1 5.4 3.1a4.2 4.2 0 0 0-.1 3.2A4.6 4.6 0 0 0 4 9.5c0 4.6 2.7 5.7 5.5 6-.6.6-.6 1.2-.5 2V21"/>',
    "log": '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><circle cx="4.75" cy="6.5" r=".9"/><circle cx="4.75" cy="12" r=".9"/><circle cx="4.75" cy="17.5" r=".9"/>',
    "download": '<path d="M12 4v11"/><path d="M7 10l5 5 5-5"/><path d="M5 20h14"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "trash": '<path d="M4 6.5h16M9.5 6.5V4h5v2.5M6 6.5l1 14h10l1-14"/>',
    "play": '<path d="M7 4.5v15l12-7.5z"/>',
    "external": '<path d="M14 4h6v6M20 4l-9 9"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/>',
    "wrench": '<path d="M14.5 6.5a4 4 0 0 0 5 5L12 19a2.1 2.1 0 0 1-3-3z"/><path d="M14.5 6.5 17 4l3 3-2.5 2.5"/>',
    "back": '<path d="M15 5l-7 7 7 7"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "x": '<path d="M6 6l12 12M18 6 6 18"/>',
    "eye-off": '<path d="M3 3l18 18"/><path d="M10.6 5.6A9.7 9.7 0 0 1 12 5.5C18 5.5 21.5 12 21.5 12a17 17 0 0 1-3 3.7M6.4 6.4C3.9 8.1 2.5 12 2.5 12S6 18.5 12 18.5c1.6 0 3-.4 4.2-1"/>',
    # kategorie
    "Multimédia": '<path d="M9 18V5.5l11-2V16"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/>',
    "Grafika": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m4 18 5-5 4 4 3-3 4 4"/>',
    "Internet": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z"/>',
    "Kancelář": '<path d="M6 2.5h8.5L19 7v14.5H6z"/><path d="M14 2.5V7h5M9 12h7M9 15.5h7"/>',
    "Vývoj": '<path d="m8 7-5 5 5 5M16 7l5 5-5 5M13.5 4.5l-3 15"/>',
    "Hry": '<rect x="2.5" y="7" width="19" height="11" rx="5.5"/><path d="M7.5 10.5v4M5.5 12.5h4"/><circle cx="15.5" cy="11.5" r=".9"/><circle cx="17.5" cy="13.5" r=".9"/>',
    "Vzdělávání": '<path d="M2.5 9 12 4.5 21.5 9 12 13.5z"/><path d="M6.5 11v5c0 1.5 2.5 3 5.5 3s5.5-1.5 5.5-3v-5M21.5 9v5.5"/>',
    "Věda": '<path d="M9.5 3h5M10 3v6l-5.5 10a1.5 1.5 0 0 0 1.3 2h12.4a1.5 1.5 0 0 0 1.3-2L14 9V3"/><path d="M7.5 15h9"/>',
    "Systém": '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9.5 9.5h5v5h-5zM9 2.5V6M15 2.5V6M9 18v3.5M15 18v3.5M2.5 9H6M2.5 15H6M18 9h3.5M18 15h3.5"/>',
    "Nástroje": '<path d="M14.5 6.5a4 4 0 0 0 5 5L12 19a2.1 2.1 0 0 1-3-3z"/><path d="M14.5 6.5 17 4l3 3-2.5 2.5"/>',
}


# barvy ikon v postranním menu (každá položka svou barvou)
NAV_COLORS = {
    "home": "#14b8a6", "installed": "#22c55e", "update": "#f59e0b", "settings": "#94a3b8",
    "Multimédia": "#ec4899", "Grafika": "#a855f7", "Internet": "#0ea5e9", "Kancelář": "#3b82f6",
    "Vývoj": "#10b981", "Hry": "#ef4444", "Vzdělávání": "#f97316", "Věda": "#06b6d4",
    "Systém": "#64748b", "Nástroje": "#eab308",
}


def nav_color(name):
    c = QColor(NAV_COLORS.get(name, T.get("accent", "#14b8a6")))
    if LIGHT:                     # na světlém podkladu trochu tmavší, ať je ikona dobře vidět
        c = c.darker(118)
    return c.name()


@lru_cache(maxsize=512)
def _render(name, color, size, stroke):
    body = ICONS.get(name, ICONS["box"])
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    from PyQt6.QtSvg import QSvgRenderer
    r = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r.render(p, QRectF(0, 0, size * 2, size * 2))
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def pixmap(name, color=None, size=20, stroke=1.8):
    return _render(name, color or T["text"], size, stroke)


def icon(name, color=None, size=20, stroke=1.8):
    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size, stroke))
    return ic


# logo – stejný styl jako ikony Strážce / Čističe (přechod, lesk, bílý symbol)
APP_ICON_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"><defs>'
                '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#14b8a6"/>'
                '<stop offset="1" stop-color="#0ea5e9"/></linearGradient>'
                '<linearGradient id="gl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff" stop-opacity=".30"/>'
                '<stop offset="1" stop-color="#ffffff" stop-opacity="0"/></linearGradient></defs>'
                '<rect width="128" height="128" rx="30" fill="url(#bg)"/>'
                '<path d="M0 30A30 30 0 0 1 30 0H98A30 30 0 0 1 128 30V66H0Z" fill="url(#gl)"/>'
                '<path d="M46 50v-7a18 18 0 0 1 36 0v7" fill="none" stroke="#ffffff" stroke-width="8" stroke-linecap="round"/>'
                '<path d="M30 50h68l-5.5 47a9 9 0 0 1-9 8H44.5a9 9 0 0 1-9-8z" fill="#ffffff"/>'
                '<path d="M64 62v26M53 78l11 11 11-11" fill="none" stroke="#0ea5e9" stroke-width="7" '
                'stroke-linecap="round" stroke-linejoin="round"/></svg>')


def app_pixmap(size=32):
    from PyQt6.QtSvg import QSvgRenderer
    r = QSvgRenderer(QByteArray(APP_ICON_SVG.encode()))
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r.render(p)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


def app_icon():
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128):
        ic.addPixmap(app_pixmap(s))
    return ic


def badge_text(color):
    """Barva textu odznaku – na světlém motivu tmavší, na tmavém světlejší."""
    c = QColor(color)
    return c.darker(150) if LIGHT else c.lighter(140)


def lighten(color, amt=0.14):
    h = color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return "#%02x%02x%02x" % (int(r + (255 - r) * amt), int(g + (255 - g) * amt), int(b + (255 - b) * amt))


CHECK = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M3.5 8.5l3 3 6-7" fill="none" '
         'stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>')
ARROW_R = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M6 3.5l4.5 4.5L6 12.5" fill="none" '
           'stroke="COLOR" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>')
ARROW_D = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M3.5 6l4.5 4.5L12.5 6" fill="none" '
           'stroke="COLOR" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>')
PARTIAL = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M4 8h8" fill="none" '
           'stroke="#ffffff" stroke-width="2.4" stroke-linecap="round"/></svg>')


def _asset(name, svg):
    d = os.path.join(tempfile.gettempdir(), "linuxstore-assets-%s" % (os.getuid() if hasattr(os, "getuid") else "win"))
    os.makedirs(d, exist_ok=True)
    stem, ext = os.path.splitext(name)
    p = os.path.join(d, "%s-%08x%s" % (stem, zlib.crc32(svg.encode()), ext))
    if not os.path.exists(p):
        with open(p, "w", encoding="utf-8") as f:
            f.write(svg)
    return p.replace("\\", "/")


FONTS = '"Segoe UI Variable Text", "Segoe UI", ' if os.name == "nt" else ""


def stylesheet():
    t = T
    chev = _asset("arrow-down.svg", ARROW_D.replace("COLOR", t["muted"]))
    right = _asset("arrow-right.svg", ARROW_R.replace("COLOR", t["muted"]))
    check = _asset("check.svg", CHECK)
    part = _asset("partial.svg", PARTIAL)
    extra = ""
    if t.get("nacre"):
        extra = f"""
QWidget#sidebar {{ background: qlineargradient(x1:0,y1:0,x2:0.4,y2:1, stop:0 #f3effa, stop:0.45 #e9eef8,
    stop:0.8 #f1eaf3, stop:1 #ebe8f5); border-right: 1px solid {t['border']}; }}
QWidget#central, QStackedWidget {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #f6f3fa, stop:0.5 #f2f4f9, stop:1 #f6f1f6); }}
QPushButton#primary {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #2f3a78, stop:0.55 {t['accent']}, stop:1 {t['accent2']}); }}
QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {t['accent']}, stop:0.5 #6d8fd0, stop:1 {t['accent2']}); }}
"""
    return f"""
* {{ font-family: {FONTS}"Inter", "Noto Sans", "Cantarell", "DejaVu Sans", sans-serif; }}
QWidget {{ color: {t['text']}; font-size: 13px; }}
QMainWindow, QDialog, QMessageBox, QWidget#central, QStackedWidget {{ background: {t['bg']}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QWidget#sidebar {{ background: {t['side']}; border-right: 1px solid {t['border']}; }}
QWidget#sidebar QLabel {{ background: transparent; }}
QWidget#topbar {{ background: transparent; }}
QLabel#brand {{ font-size: 18px; font-weight: 700; letter-spacing: .3px; }}
QLabel#brandsub {{ color: {t['muted']}; font-size: 11px; }}
QLabel#version {{ color: {t['muted']}; font-size: 11px; }}
QLabel#sectionTitle {{ color: {t['muted']}; font-size: 11px; font-weight: 700; letter-spacing: 1px; padding: 12px 6px 4px 6px; }}
QLabel#pageTitle {{ font-size: 26px; font-weight: 700; background: transparent; }}
QLabel#muted {{ color: {t['muted']}; background: transparent; }}

QListWidget#nav {{ background: transparent; border: none; outline: none; }}
QListWidget#nav::item {{ padding: 7px 10px; border-radius: 10px; margin: 1px 0; color: {t['muted']};
    font-weight: 600; border-left: 3px solid transparent; }}
QListWidget#nav::item:hover {{ background: {t['hover']}; color: {t['text']}; }}
QListWidget#nav::item:selected {{ background: {t['hover']}; color: {t['accent']}; border-left: 3px solid {t['accent']}; }}
QListWidget#nav::item:disabled {{ color: {t['muted']}; font-size: 11px; font-weight: 700;
    padding: 10px 6px 2px 6px; background: transparent; border: none; }}
QTreeWidget#sources {{ background: transparent; border: none; outline: none; }}
QTreeWidget#sources::item {{ padding: 4px 2px; }}
QTreeWidget#sources::item:hover {{ background: {t['hover']}; border-radius: 6px; }}
QListView#apps {{ background: transparent; border: none; outline: none; }}

QPushButton {{ background: {t['surface2']}; border: 1px solid {t['border']}; border-radius: 9px;
    padding: 8px 16px; font-weight: 600; outline: 0; }}
QPushButton:hover {{ background: {t['hover']}; }}
QPushButton:pressed {{ background: {t['border']}; }}
QPushButton:disabled {{ color: {t['muted']}; }}
QPushButton:checked {{ background: {t['sel']}; border-color: {t['accent']}; color: {t['accent']}; }}
QPushButton#primary {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {t['accent']}, stop:1 {t['accent2']});
    color: white; border: none; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {lighten(t['accent'])}, stop:1 {lighten(t['accent2'])}); }}
QPushButton#primary:disabled {{ background: {t['border']}; color: {t['muted']}; }}
QPushButton#danger {{ background: {t['danger']}; color: white; border: none; }}
QPushButton#danger:hover {{ background: {lighten(t['danger'], 0.12)}; }}
QPushButton#tool {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 7px 11px; }}
QPushButton#tool:hover {{ background: {t['hover']}; border-color: {t['border']}; }}
QPushButton#tool:checked {{ background: {t['sel']}; border-color: {t['accent']}; color: {t['accent']}; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 6px; }}
QToolButton:hover {{ background: {t['hover']}; border-color: {t['border']}; }}
QToolButton:checked {{ background: {t['sel']}; border-color: {t['accent']}; }}
QToolButton::menu-indicator {{ image: none; }}

QLineEdit, QComboBox, QSpinBox {{ background: {t['surface2']}; border: 1px solid {t['border']};
    border-radius: 8px; padding: 6px 9px; selection-background-color: {t['accent']}; selection-color: white; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {t['accent']}; }}
QLineEdit#search {{ border-radius: 17px; padding: 7px 14px; background: {t['surface']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url({chev}); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {t['surface']}; border: 1px solid {t['border']};
    selection-background-color: {t['hover']}; selection-color: {t['text']}; outline: 0; padding: 4px; }}

QCheckBox {{ spacing: 9px; background: transparent; }}
QCheckBox::indicator, QTreeView::indicator {{ width: 16px; height: 16px; border: 2px solid {t['muted']};
    border-radius: 5px; background: transparent; }}
QCheckBox::indicator:hover, QTreeView::indicator:hover {{ border-color: {t['accent']}; }}
QCheckBox::indicator:checked, QTreeView::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']};
    image: url({check}); }}
QTreeView::indicator:indeterminate {{ background: {t['accent']}; border-color: {t['accent']}; image: url({part}); }}
QTreeView::branch {{ background: transparent; border-image: none; image: none; }}
QTreeView::branch:has-children:closed {{ image: url({right}); }}
QTreeView::branch:has-children:open {{ image: url({chev}); }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['border']}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {t['muted']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t['border']}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QProgressBar {{ background: {t['surface2']}; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ border-radius: 4px; background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {t['accent']}, stop:1 {t['accent2']}); }}
QPlainTextEdit, QTextBrowser {{ background: {t['surface2']}; border: 1px solid {t['border']}; border-radius: 8px; padding: 6px; }}
QPlainTextEdit {{ font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace; font-size: 12px; color: {t['muted']}; }}
QTableWidget, QListWidget, QTreeWidget {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 10px;
    gridline-color: transparent; alternate-background-color: {t['surface2']};
    selection-background-color: {t['sel']}; selection-color: {t['text']}; outline: 0; }}
QListWidget::item {{ padding: 6px 8px; border-radius: 6px; }}
QListWidget::item:selected, QTableWidget::item:selected {{ background: {t['sel']}; color: {t['text']}; }}
QHeaderView::section {{ background: {t['surface']}; color: {t['muted']}; border: none;
    border-bottom: 1px solid {t['border']}; padding: 8px 6px; font-weight: 600; font-size: 12px; }}
QTableCornerButton::section {{ background: {t['surface']}; border: none; }}
QGroupBox {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 14px; margin-top: 18px;
    padding: 16px 14px 12px 14px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 14px; top: 2px; padding: 0 4px; color: {t['muted']};
    font-size: 11px; font-weight: 700; }}
QFrame#card {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 14px; }}
QFrame#jobs {{ background: {t['surface']}; border-top: 1px solid {t['border']}; }}
QFrame#selbar {{ background: {t['surface']}; border-top: 2px solid {t['accent']}; }}
QStatusBar {{ background: {t['side']}; color: {t['muted']}; border-top: 1px solid {t['border']}; }}
QStatusBar QLabel {{ background: transparent; }}
QToolTip {{ background: {t['surface2']}; color: {t['text']}; border: 1px solid {t['border']}; padding: 6px; border-radius: 6px; }}
QMenu {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {t['hover']}; }}
QMenu::separator {{ height: 1px; background: {t['border']}; margin: 5px 8px; }}
QSplitter::handle {{ background: {t['border']}; }}
QSplitter::handle:vertical {{ height: 1px; }}
""" + extra


def apply(app, name):
    _set(name)
    pal = QPalette()
    for role, val in ((QPalette.ColorRole.Window, BG), (QPalette.ColorRole.Base, BG2),
                      (QPalette.ColorRole.AlternateBase, BG3), (QPalette.ColorRole.Button, BG3),
                      (QPalette.ColorRole.Text, FG), (QPalette.ColorRole.WindowText, FG),
                      (QPalette.ColorRole.ButtonText, FG), (QPalette.ColorRole.ToolTipBase, BG3),
                      (QPalette.ColorRole.ToolTipText, FG), (QPalette.ColorRole.Highlight, ACCENT),
                      (QPalette.ColorRole.HighlightedText, "#ffffff"),
                      (QPalette.ColorRole.PlaceholderText, FG2), (QPalette.ColorRole.Link, ACCENT)):
        pal.setColor(role, QColor(val))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet())


_set("dark")
