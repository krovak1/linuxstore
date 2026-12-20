"""Detail aplikace – popis, screenshoty, informace, výběr zdroje, akce."""
import html
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                             QComboBox, QGridLayout, QFrame, QSizePolicy)

from ..core import human_size, open_url
from . import theme

BACKEND_LABEL = {"native": "Systém", "flatpak": "Flatpak", "snap": "Snap", "appimage": "AppImage", "web": "Web",
                 "local": "Vlastní balíčky", "aur": "AUR", "winget": "winget", "choco": "Chocolatey",
                 "github": "GitHub"}


class DetailPage(QWidget):
    back = pyqtSignal()
    action = pyqtSignal(str, object)        # install | remove | update | launch, entry

    def __init__(self, store, icons):
        super().__init__()
        self.store = store
        self.icons = icons
        self.entry = None
        self.busy_keys = set()
        self.choices = []
        self.shot_labels = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(28, 16, 28, 28)
        lay.setSpacing(14)

        btn_back = QPushButton(" Zpět")
        btn_back.setObjectName("tool")
        self.btn_back = btn_back
        btn_back.clicked.connect(self.back)
        btn_back.setFixedWidth(110)
        lay.addWidget(btn_back)

        # hlavička
        head = QHBoxLayout()
        head.setSpacing(20)
        self.icon = QLabel()
        self.icon.setFixedSize(128, 128)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(self.icon)
        info = QVBoxLayout()
        self.name = QLabel()
        self.name.setObjectName("pageTitle")
        self.name.setWordWrap(True)
        self.dev = QLabel()
        self.dev.setObjectName("muted")
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        src_row = QHBoxLayout()
        src_row.addWidget(QLabel("Zdroj:"))
        self.src = QComboBox()
        self.src.setMinimumWidth(280)
        self.src.currentIndexChanged.connect(self._source_changed)
        src_row.addWidget(self.src)
        src_row.addStretch()
        btns = QHBoxLayout()
        self.b_install = QPushButton(" Instalovat")
        self.b_install.setObjectName("primary")
        self.b_open = QPushButton(" Spustit")
        self.b_open.setObjectName("primary")
        self.b_update = QPushButton(" Aktualizovat")
        self.b_remove = QPushButton(" Odebrat")
        self.b_remove.setObjectName("danger")
        self.b_web = QPushButton(" Web")
        self.b_source = QPushButton(" Sestavit ze zdrojů")
        self.b_source.setToolTip("Stáhne zdrojový kód z GitHubu, sestaví ho a nainstaluje "
                                 "(PKGBUILD, build-rpm.sh / build-deb.sh, meson, cmake, make, cargo, python, go)")
        self.b_ignore = QPushButton(" Ignorovat aktualizaci")
        self.b_unignore = QPushButton("Zrušit ignorování")
        for b, a in ((self.b_install, "install"), (self.b_open, "launch"),
                     (self.b_update, "update"), (self.b_source, "source"), (self.b_ignore, "ignore"),
                     (self.b_unignore, "unignore"), (self.b_remove, "remove")):
            b.setMinimumWidth(120)
            b.clicked.connect(lambda _, a=a: self.entry and self.action.emit(a, self.entry))
            btns.addWidget(b)
        self.b_web.clicked.connect(lambda: self.entry and self.entry.homepage and open_url(self.entry.homepage))
        btns.addWidget(self.b_web)
        btns.addStretch()
        info.addWidget(self.name)
        info.addWidget(self.dev)
        info.addWidget(self.summary)
        info.addLayout(src_row)
        info.addSpacing(6)
        info.addLayout(btns)
        head.addLayout(info, 1)
        lay.addLayout(head)

        # screenshoty
        self.shots_area = QScrollArea()
        self.shots_area.setWidgetResizable(True)
        self.shots_area.setFixedHeight(330)
        self.shots_area.setFrameShape(QFrame.Shape.NoFrame)
        self.shots_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.shots_w = QWidget()
        self.shots_lay = QHBoxLayout(self.shots_w)
        self.shots_lay.setContentsMargins(0, 0, 0, 0)
        self.shots_lay.setSpacing(12)
        self.shots_area.setWidget(self.shots_w)
        lay.addWidget(self.shots_area)

        # popis + info
        row = QHBoxLayout()
        row.setSpacing(18)
        self.desc = QLabel()
        self.desc.setWordWrap(True)
        self.desc.setTextFormat(Qt.TextFormat.RichText)
        self.desc.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.desc.setOpenExternalLinks(True)
        self.desc.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.desc.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row.addWidget(self.desc, 3)
        card = QFrame()
        card.setObjectName("card")
        card.setMinimumWidth(300)
        self.grid = QGridLayout(card)
        self.grid.setContentsMargins(16, 14, 16, 14)
        self.grid.setVerticalSpacing(8)
        row.addWidget(card, 1, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(row)
        lay.addStretch()

        icons.ready.connect(self._icon_ready)

    def refresh_icons(self):
        from PyQt6.QtCore import QSize
        for b, ic, col in ((self.btn_back, "back", theme.FG), (self.b_install, "download", "#ffffff"),
                           (self.b_open, "play", "#ffffff"), (self.b_update, "update", theme.FG),
                           (self.b_remove, "trash", "#ffffff"), (self.b_web, "external", theme.FG),
                           (self.b_source, "wrench", theme.FG), (self.b_ignore, "eye-off", theme.FG),
                           (self.b_unignore, "x", theme.FG)):
            b.setIcon(theme.icon(ic, col, 18))
            b.setIconSize(QSize(18, 18))

    # ------------------------------------------------------------
    def show_entry(self, entry):
        group = [entry] + self.store.alternatives(entry)
        prio = {b: i for i, b in enumerate(self.store.config["priority"])}
        group.sort(key=lambda e: (e is not entry, not e.installed, prio.get(e.backend, 9)))
        self.choices = group
        self.src.blockSignals(True)
        self.src.clear()
        for e in group:
            st = " ✔" if e.installed else ""
            self.src.addItem(f"{BACKEND_LABEL.get(e.backend, e.backend)} · {e.origin or '—'}"
                             f"{' · ' + e.version if e.version else ''}{st}")
        self.src.setCurrentIndex(0)
        self.src.setEnabled(len(group) > 1)
        self.src.blockSignals(False)
        self._fill(entry)

    def refresh(self):
        if self.entry:
            cur = self.store.entries.get(self.entry.key, self.entry)
            self.show_entry(cur)

    def _source_changed(self, i):
        if 0 <= i < len(self.choices):
            self._fill(self.choices[i])

    def _fill(self, e):
        self.entry = e
        b = self.store.backends.get(e.backend)
        if b and type(b).details is not __import__("linuxstore.backends.base", fromlist=["Backend"]).Backend.details \
                and not e.extra.get("_details"):
            self.store.load_details(e, lambda ent: self.entry is ent and self._fill(ent))
            if not e.description:
                e.description = "<p style='color:gray'>Načítám podrobnosti…</p>"
        self.name.setText(html.escape(e.name))
        self.dev.setText(html.escape(e.developer or ""))
        self.summary.setText(html.escape(e.summary or ""))
        self._set_icon()
        system = e.id == "__system__"
        busy = e.key in self.busy_keys
        self.b_install.setVisible(not e.installed)
        self.b_open.setVisible(e.installed and not system)
        self.b_remove.setVisible(e.installed and not system)
        self.b_update.setVisible(e.installed and e.update)
        self.b_ignore.setVisible(e.update)
        from ..core import IS_WIN
        self.b_source.setVisible(e.backend == "github" and not IS_WIN and e.extra.get("kind") != "source")
        self.b_unignore.setVisible(bool(e.extra.get("ignored")))
        for bt in (self.b_install, self.b_update, self.b_remove):
            bt.setEnabled(not busy)
        self.b_install.setText(" Ve frontě…" if busy and not e.installed else " Instalovat")
        self.b_web.setVisible(bool(e.homepage))
        desc = e.description or f"<p>{html.escape(e.summary or '')}</p>"
        self.desc.setText(f"<div style='line-height:140%'>{desc}</div>")

        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        rows = [
            ("Zdroj", f"{BACKEND_LABEL.get(e.backend, e.backend)} ({e.origin or '—'})"),
            ("ID", e.id),
            ("Verze", e.version or "—"),
            ("Nainstalovaná verze", e.extra.get("installed_version", "") if e.installed else ""),
            ("Nová verze", e.extra.get("new_version", "") if (e.update or e.extra.get("ignored")) else ""),
            ("Licence", e.license or "—"),
            ("Velikost", human_size(e.size) if e.size else ""),
            ("Kategorie", ", ".join(e.categories) or "—"),
            ("Instalace", e.extra.get("scope", "")),
            ("Omezení", e.extra.get("confinement", "")),
            ("Instalace z", e.extra.get("asset", "") if e.backend == "github" else ""),
            ("Web", f"<a style='color:{theme.ACCENT}' href='{html.escape(e.homepage)}'>"
                    f"{html.escape(e.homepage[:45])}</a>" if e.homepage else ""),
        ]
        r = 0
        for k, v in rows:
            if not v:
                continue
            lk = QLabel(k)
            lk.setObjectName("muted")
            lv = QLabel(v)
            lv.setWordWrap(True)
            lv.setOpenExternalLinks(True)
            lv.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            self.grid.addWidget(lk, r, 0, Qt.AlignmentFlag.AlignTop)
            self.grid.addWidget(lv, r, 1)
            r += 1

        # screenshoty
        while self.shots_lay.count():
            w = self.shots_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.shot_labels = {}
        for url in e.screenshots:
            lbl = QLabel("Načítám…")
            lbl.setObjectName("muted")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setMinimumSize(200, 300)
            lbl.setStyleSheet(f"background:{theme.BG2}; border-radius:10px;")
            self.shots_lay.addWidget(lbl)
            self.shot_labels[url] = lbl
            pm = self.icons.get(url, 300)
            if pm is not None:
                self._set_shot(url, pm)
        self.shots_lay.addStretch()
        self.shots_area.setVisible(bool(e.screenshots))

    def _set_icon(self):
        e = self.entry
        pm = self.icons.get(e.icon, 128) if e.icon else None
        if pm is None or pm.isNull():
            col = self.store.backends[e.backend].color if e.backend in self.store.backends else "#888"
            pm = self.icons.placeholder(e.name, 128, col)
        self.icon.setPixmap(pm)

    def _set_shot(self, url, pm):
        lbl = self.shot_labels.get(url)
        if not lbl:
            return
        if pm is None or pm.isNull():
            lbl.setText("Obrázek nelze načíst")
            return
        lbl.setText("")
        lbl.setPixmap(pm)
        lbl.setFixedSize(pm.size())

    def _icon_ready(self, src, size):
        if not self.entry:
            return
        if src == self.entry.icon and size == 128:
            self._set_icon()
        elif src in self.shot_labels and size == 300:
            self._set_shot(src, self.icons.cache.get((src, size)))
