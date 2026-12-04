"""Barevné motivy: tmavý, šedý, světlý. Hodnoty jsou modulové proměnné – mění se při apply()."""
from PyQt6.QtGui import QPalette, QColor

THEMES = {
    "dark": {"label": "Tmavý", "light": False,
             "BG": "#16181d", "BG2": "#1e2128", "BG3": "#262a33", "FG": "#e6e8ec", "FG2": "#9aa1ad",
             "BORDER": "#2f3440", "HOVER": "#272c36", "BTN_HOVER": "#303644", "BTN_PRESS": "#20242c",
             "SCROLL": "#3a404d", "SCROLL_H": "#4a5160", "DISABLED": "#5c6370",
             "DANGER_BG": "#3a2226", "DANGER_BD": "#6b2e36", "DANGER_FG": "#ff8a95"},
    "grey": {"label": "Šedý", "light": False,
             "BG": "#2b2d31", "BG2": "#323439", "BG3": "#3c3f45", "FG": "#ececec", "FG2": "#a9acb2",
             "BORDER": "#484b52", "HOVER": "#3b3e45", "BTN_HOVER": "#474a51", "BTN_PRESS": "#2f3136",
             "SCROLL": "#55585f", "SCROLL_H": "#686b72", "DISABLED": "#73767c",
             "DANGER_BG": "#4a2c30", "DANGER_BD": "#7a3a42", "DANGER_FG": "#ff9aa3"},
    "light": {"label": "Světlý", "light": True,
              "BG": "#f4f5f7", "BG2": "#ffffff", "BG3": "#eceef2", "FG": "#1d2128", "FG2": "#5f6775",
              "BORDER": "#d9dde4", "HOVER": "#eef4ff", "BTN_HOVER": "#e2e6ed", "BTN_PRESS": "#d5dae3",
              "SCROLL": "#c3c8d1", "SCROLL_H": "#a9afba", "DISABLED": "#a0a6b0",
              "DANGER_BG": "#fdecee", "DANGER_BD": "#f1b9c0", "DANGER_FG": "#c62f41"},
}

ACCENT = "#3d8bfd"
NAME = "dark"
LIGHT = False
BG = BG2 = BG3 = FG = FG2 = BORDER = HOVER = ""
BTN_HOVER = BTN_PRESS = SCROLL = SCROLL_H = DISABLED = DANGER_BG = DANGER_BD = DANGER_FG = ""


def _set(name):
    global NAME, LIGHT
    if name not in THEMES:
        name = "dark"
    NAME = name
    t = THEMES[name]
    LIGHT = t["light"]
    for k, v in t.items():
        if k.isupper():
            globals()[k] = v


_set("dark")


def badge_text(color):
    """Barva textu odznaku – na světlém motivu tmavší, na tmavém světlejší."""
    c = QColor(color)
    return c.darker(150) if LIGHT else c.lighter(140)


def stylesheet():
    return f"""
* {{ font-size: 10pt; color: {FG}; }}
QMainWindow, QDialog, QWidget#central, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {BG}; }}
QWidget#sidebar {{ background: {BG2}; border-right: 1px solid {BORDER}; }}
QWidget#topbar {{ background: {BG}; border-bottom: 1px solid {BORDER}; }}
QLabel#logo {{ font-size: 15pt; font-weight: 700; padding: 6px 4px; }}
QLabel#sectionTitle {{ color: {FG2}; font-size: 8.5pt; font-weight: 700; padding: 10px 6px 2px 6px; }}
QLabel#pageTitle {{ font-size: 16pt; font-weight: 700; }}
QLabel#muted {{ color: {FG2}; }}
QListWidget#nav {{ background: transparent; border: none; outline: none; }}
QListWidget#nav::item {{ padding: 5px 8px; border-radius: 7px; margin: 1px 4px; }}
QListWidget#nav::item:hover {{ background: {BG3}; }}
QListWidget#nav::item:selected {{ background: {ACCENT}; color: white; }}
QTreeWidget#sources {{ background: transparent; border: none; outline: none; }}
QTreeWidget#sources::item {{ padding: 3px 2px; }}
QTreeWidget::indicator {{ width: 14px; height: 14px; border-radius: 4px; border: 1px solid {FG2}; background: {BG3}; }}
QTreeWidget::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QTreeWidget::indicator:indeterminate {{ background: {BG3}; border: 4px solid {ACCENT}; }}
QListView#apps {{ background: {BG}; border: none; outline: none; }}
QLineEdit, QComboBox, QSpinBox {{ background: {BG3}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 6px 10px; selection-background-color: {ACCENT}; selection-color: white; }}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{ background: {BG2}; border: 1px solid {BORDER}; selection-background-color: {ACCENT}; selection-color: white; }}
QPushButton {{ background: {BG3}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px 14px; }}
QPushButton:hover {{ background: {BTN_HOVER}; }}
QPushButton:pressed {{ background: {BTN_PRESS}; }}
QPushButton:disabled {{ color: {DISABLED}; }}
QPushButton:checked {{ background: {ACCENT}; border-color: {ACCENT}; color: white; }}
QPushButton#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 600; }}
QPushButton#primary:hover {{ background: #5a9dfd; }}
QPushButton#primary:disabled {{ background: {BG3}; border-color: {BORDER}; color: {DISABLED}; }}
QPushButton#danger {{ background: {DANGER_BG}; border-color: {DANGER_BD}; color: {DANGER_FG}; }}
QPushButton#danger:hover {{ border-color: {DANGER_FG}; }}
QToolButton {{ background: transparent; border: none; border-radius: 6px; padding: 4px; }}
QToolButton:hover {{ background: {BG3}; }}
QToolButton:checked {{ background: {BG3}; }}
QToolButton::menu-indicator {{ image: none; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {BORDER}; background: {BG3}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {SCROLL}; border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {SCROLL_H}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {SCROLL}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QProgressBar {{ background: {BG3}; border: none; border-radius: 4px; height: 8px; text-align: center; font-size: 8pt; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QPlainTextEdit, QTextBrowser {{ background: {BG2}; border: 1px solid {BORDER}; border-radius: 8px; }}
QPlainTextEdit {{ font-family: monospace; font-size: 9pt; }}
QTableWidget, QListWidget {{ background: {BG2}; border: 1px solid {BORDER}; border-radius: 8px; gridline-color: {BORDER}; }}
QListWidget::item:selected, QTableWidget::item:selected {{ background: {ACCENT}; color: white; }}
QHeaderView::section {{ background: {BG3}; border: none; padding: 5px; color: {FG2}; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 10px; margin-top: 14px; padding: 12px; background: {BG2}; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {FG2}; font-weight: 700; }}
QFrame#card {{ background: {BG2}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#jobs {{ background: {BG2}; border-top: 1px solid {BORDER}; }}
QFrame#selbar {{ background: {BG2}; border-top: 2px solid {ACCENT}; }}
QStatusBar {{ background: {BG2}; color: {FG2}; border-top: 1px solid {BORDER}; }}
QToolTip {{ background: {BG3}; color: {FG}; border: 1px solid {BORDER}; padding: 4px; }}
QMenu {{ background: {BG2}; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ padding: 6px 20px; border-radius: 5px; }}
QMenu::item:selected {{ background: {ACCENT}; color: white; }}
QSplitter::handle {{ background: {BORDER}; }}
"""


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
