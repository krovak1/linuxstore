"""Stránka Zdroje a nastavení."""
import os
import shutil
from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                             QCheckBox, QGroupBox, QGridLayout, QTableWidget, QTableWidgetItem,
                             QHeaderView, QComboBox, QLineEdit, QFileDialog, QListWidget, QDialog,
                             QFormLayout, QDialogButtonBox, QInputDialog, QMessageBox, QFrame,
                             QSpinBox)

from ..core import ICON_CACHE, IS_WIN
from .theme import THEMES
from ..backends.flatpak import KNOWN_REMOTES
from ..backends.web import available_browsers


class WebAppDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Vlastní webová aplikace")
        self.setMinimumWidth(420)
        f = QFormLayout(self)
        self.name = QLineEdit()
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://…")
        self.cat = QComboBox()
        self.cat.addItems(["Internet", "Kancelář", "Multimédia", "Grafika", "Vývoj", "Nástroje"])
        f.addRow("Název:", self.name)
        f.addRow("Adresa:", self.url)
        f.addRow("Kategorie:", self.cat)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)


class SettingsPage(QWidget):
    reload_requested = pyqtSignal()
    filters_changed = pyqtSignal()
    op_requested = pyqtSignal(object, str)      # Op, backend k obnovení po dokončení
    theme_changed = pyqtSignal(str)
    open_files_requested = pyqtSignal()
    updates_settings_changed = pyqtSignal()

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.cfg = store.config
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(sc)
        body = QWidget()
        sc.setWidget(body)
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(28, 20, 28, 28)
        self.lay.setSpacing(12)
        t = QLabel("Nastavení")
        t.setObjectName("pageTitle")
        self.lay.addWidget(t)

        self._linux_groups = []
        # --- vzhled
        g = QGroupBox("Vzhled")
        h = QHBoxLayout(g)
        h.addWidget(QLabel("Motiv:"))
        self.theme_cb = QComboBox()
        for key, t in THEMES.items():
            self.theme_cb.addItem(t["label"], key)
        self.theme_cb.setCurrentIndex(max(0, self.theme_cb.findData(self.cfg["theme"])))
        self.theme_cb.currentIndexChanged.connect(lambda: self.theme_changed.emit(self.theme_cb.currentData()))
        h.addWidget(self.theme_cb)
        h.addStretch()
        self.lay.addWidget(g)

        # --- aktualizace
        g = QGroupBox("Správa aktualizací")
        v = QVBoxLayout(g)
        h = QHBoxLayout()
        h.addWidget(QLabel("Automaticky kontrolovat každých"))
        self.upd_int = QSpinBox()
        self.upd_int.setRange(0, 168)
        self.upd_int.setSuffix(" h")
        self.upd_int.setSpecialValueText("vypnuto")
        self.upd_int.setValue(int(self.cfg["update_interval_h"] or 0))
        self.upd_int.valueChanged.connect(lambda v: (self.cfg.__setitem__("update_interval_h", v),
                                                     self.updates_settings_changed.emit()))
        h.addWidget(self.upd_int)
        self.cb_notify = QCheckBox("Upozornit systémovou notifikací")
        self.cb_notify.setChecked(bool(self.cfg["notify_updates"]))
        self.cb_notify.toggled.connect(lambda c: self.cfg.__setitem__("notify_updates", c))
        h.addSpacing(16)
        h.addWidget(self.cb_notify)
        h.addStretch()
        v.addLayout(h)
        v.addWidget(QLabel("Ignorované aktualizace:"))
        h = QHBoxLayout()
        self.ignored = QListWidget()
        self.ignored.setMaximumHeight(110)
        self.ignored.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        h.addWidget(self.ignored, 1)
        vb = QVBoxLayout()
        b = QPushButton("Zrušit vybrané")
        b.clicked.connect(self._unignore_selected)
        b2 = QPushButton("Zrušit všechna")
        b2.clicked.connect(self._unignore_all)
        vb.addWidget(b)
        vb.addWidget(b2)
        vb.addStretch()
        h.addLayout(vb)
        v.addLayout(h)
        self.lay.addWidget(g)

        # --- GitHub
        g = QGroupBox("GitHub – aplikace z GitHub Releases")
        v = QVBoxLayout(g)
        v.addWidget(QLabel("Účty (všechny jejich repozitáře) nebo jednotlivé repozitáře. Zobrazí se ty, které mají "
                           "ve vydání balíček pro tento systém (na Linuxu i ty, které jdou sestavit ze zdrojových kódů):"))
        h = QHBoxLayout()
        self.gh_list = QListWidget()
        self.gh_list.setMaximumHeight(120)
        h.addWidget(self.gh_list, 1)
        vb = QVBoxLayout()
        b = QPushButton("+ Přidat…")
        b.setObjectName("primary")
        b.clicked.connect(self.ask_add_github)
        b2 = QPushButton("Odebrat")
        b2.clicked.connect(self._remove_github)
        vb.addWidget(b)
        vb.addWidget(b2)
        vb.addStretch()
        h.addLayout(vb)
        v.addLayout(h)
        h = QHBoxLayout()
        h.addWidget(QLabel("GitHub token (nepovinné, zvýší limit 60 → 5000 dotazů/h):"))
        self.gh_token = QLineEdit(self.cfg["github_token"] or "")
        self.gh_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.gh_token.setPlaceholderText("ghp_…  (stačí token bez oprávnění)")
        self.gh_token.editingFinished.connect(lambda: self.cfg.__setitem__("github_token", self.gh_token.text().strip()))
        h.addWidget(self.gh_token, 1)
        v.addLayout(h)
        if not IS_WIN:
            h = QHBoxLayout()
            h.addWidget(QLabel("Instalace z GitHubu:"))
            self.gh_mode = QComboBox()
            for key, text in (("fallback", "Hotový balíček, jinak sestavit ze zdrojových kódů (doporučeno)"),
                              ("binary", "Jen hotové balíčky z vydání"),
                              ("source", "Vždy sestavit ze zdrojových kódů")):
                self.gh_mode.addItem(text, key)
            self.gh_mode.setCurrentIndex(max(0, self.gh_mode.findData(self.cfg["github_mode"] or "fallback")))

            def mode_changed():
                self.cfg["github_mode"] = self.gh_mode.currentData()
                self.store.load_backend("github")
            self.gh_mode.currentIndexChanged.connect(mode_changed)
            h.addWidget(self.gh_mode, 1)
            v.addLayout(h)
        self.lay.addWidget(g)

        # --- zdroje
        self.g_src = QGroupBox("Zdroje aplikací")
        self.src_grid = QGridLayout(self.g_src)
        self.lay.addWidget(self.g_src)

        # --- flatpak
        g = QGroupBox("Flatpak repozitáře")
        self._linux_groups.append(g)
        v = QVBoxLayout(g)
        self.remotes = QTableWidget(0, 4)
        self.remotes.setHorizontalHeaderLabels(["Název", "Instalace", "URL", "Stav"])
        self.remotes.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.remotes.verticalHeader().hide()
        self.remotes.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.remotes.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.remotes.setMaximumHeight(170)
        v.addWidget(self.remotes)
        h = QHBoxLayout()
        self.remote_scope = QComboBox()
        self.remote_scope.addItems(["system", "user"])
        h.addWidget(QLabel("Přidat do:"))
        h.addWidget(self.remote_scope)
        for name in KNOWN_REMOTES:
            b = QPushButton(f"+ {name}")
            b.clicked.connect(lambda _, n=name: self._add_remote(n, KNOWN_REMOTES[n]))
            h.addWidget(b)
        b = QPushButton("+ vlastní…")
        b.clicked.connect(self._add_custom_remote)
        h.addWidget(b)
        h.addStretch()
        v.addLayout(h)
        h2 = QHBoxLayout()
        b_en = QPushButton("Povolit / zrušit filtr")
        b_en.clicked.connect(self._enable_remote)
        b_rm = QPushButton("Odebrat repozitář")
        b_rm.setObjectName("danger")
        b_rm.clicked.connect(self._remove_remote)
        h2.addWidget(b_en)
        h2.addWidget(b_rm)
        h2.addSpacing(20)
        h2.addWidget(QLabel("Preferovaná instalace:"))
        self.fp_scope = QComboBox()
        self.fp_scope.addItems(["auto", "system", "user"])
        self.fp_scope.setCurrentText(self.cfg["flatpak_scope"])
        self.fp_scope.currentTextChanged.connect(lambda t: self.cfg.__setitem__("flatpak_scope", t))
        h2.addWidget(self.fp_scope)
        h2.addStretch()
        v.addLayout(h2)
        self.lay.addWidget(g)

        # --- slučování
        g = QGroupBox("Zobrazení a slučování duplicit")
        v = QVBoxLayout(g)
        self.cb_merge = QCheckBox("Sloučit stejné aplikace z více zdrojů do jedné karty")
        self.cb_merge.setChecked(self.cfg["merge_duplicates"])
        self.cb_merge.toggled.connect(lambda c: (self.cfg.__setitem__("merge_duplicates", c),
                                                 self.filters_changed.emit()))
        self.cb_icon = QCheckBox("Skrýt aplikace bez ikony")
        self.cb_icon.setChecked(self.cfg["only_with_icon"])
        self.cb_icon.toggled.connect(lambda c: (self.cfg.__setitem__("only_with_icon", c),
                                                self.filters_changed.emit()))
        v.addWidget(self.cb_merge)
        v.addWidget(self.cb_icon)
        v.addWidget(QLabel("Priorita zdrojů (který zdroj se nabídne jako první):"))
        h = QHBoxLayout()
        self.prio = QListWidget()
        self.prio.setMinimumHeight(130)
        self.prio.setMaximumWidth(300)
        h.addWidget(self.prio)
        vb = QVBoxLayout()
        up, dn = QPushButton("▲ Nahoru"), QPushButton("▼ Dolů")
        up.clicked.connect(lambda: self._move_prio(-1))
        dn.clicked.connect(lambda: self._move_prio(1))
        vb.addWidget(up)
        vb.addWidget(dn)
        vb.addStretch()
        h.addLayout(vb)
        h.addStretch()
        v.addLayout(h)
        self.lay.addWidget(g)

        # --- vlastní balíčky
        g = QGroupBox("Vlastní balíčky a instalace ze souboru")
        self._linux_groups.append(g)
        v = QVBoxLayout(g)
        v.addWidget(QLabel("Složky s vlastními balíčky (.rpm, .deb, .pkg.tar.zst, .flatpakref, .snap, .AppImage) – "
                           "zobrazí se jako zdroj „Vlastní balíčky“ včetně aktualizací:"))
        h = QHBoxLayout()
        self.local_dirs = QListWidget()
        self.local_dirs.setMaximumHeight(100)
        h.addWidget(self.local_dirs, 1)
        vb = QVBoxLayout()
        b = QPushButton("+ Přidat složku…")
        b.clicked.connect(self._add_local_dir)
        b2 = QPushButton("Odebrat")
        b2.clicked.connect(self._remove_local_dir)
        vb.addWidget(b)
        vb.addWidget(b2)
        vb.addStretch()
        h.addLayout(vb)
        v.addLayout(h)
        h = QHBoxLayout()
        b = QPushButton("📦  Instalovat balíček ze souboru…")
        b.setObjectName("primary")
        b.clicked.connect(self.open_files_requested)
        h.addWidget(b)
        b = QPushButton("Otevírat .rpm / .deb / .flatpakref / .snap v Linux Store")
        b.clicked.connect(self._register_mime)
        h.addWidget(b)
        h.addStretch()
        v.addLayout(h)
        self.cb_default = QCheckBox("Linux Store jako výchozí obchod s aplikacemi (místo Discover / GNOME Software / "
                                    "Pamac, odkazy appstream://, dvojklik na balíčky)")
        self.cb_default.setChecked(bool(self.cfg["default_store"]))
        self.cb_default.toggled.connect(self._toggle_default)
        v.addWidget(self.cb_default)
        self.cb_autoupd = QCheckBox("Hlídat aktualizace na pozadí – ikona v oznamovací oblasti a upozornění "
                                    "(jako Discover, spouští se po přihlášení)")
        self.cb_autoupd.setChecked(bool(self.cfg["autostart_updates"]))
        self.cb_autoupd.toggled.connect(self._toggle_autoupd)
        v.addWidget(self.cb_autoupd)
        self.cb_tray_always = QCheckBox("Zobrazovat ikonu hlídače i když nejsou žádné aktualizace")
        self.cb_tray_always.setChecked(bool(self.cfg["tray_always"]))
        self.cb_tray_always.toggled.connect(self._toggle_tray_always)
        v.addWidget(self.cb_tray_always)
        self.cb_auto = QCheckBox("Po dvojkliku na balíček ve správci souborů rovnou instalovat "
                                 "(dialog jen když je problém nebo je už nainstalováno)")
        self.cb_auto.setChecked(bool(self.cfg["file_autoinstall"]))
        self.cb_auto.toggled.connect(lambda c: self.cfg.__setitem__("file_autoinstall", c))
        v.addWidget(self.cb_auto)
        self.lay.addWidget(g)

        # --- AppImage
        g = QGroupBox("AppImage")
        self._linux_groups.append(g)
        h = QHBoxLayout(g)
        h.addWidget(QLabel("Složka:"))
        self.ai_dir = QLineEdit(self.cfg["appimage_dir"])
        self.ai_dir.editingFinished.connect(lambda: self.cfg.__setitem__("appimage_dir", self.ai_dir.text()))
        h.addWidget(self.ai_dir, 1)
        b = QPushButton("Vybrat…")
        b.clicked.connect(self._pick_dir)
        h.addWidget(b)
        b = QPushButton("Importovat AppImage ze souboru…")
        b.setObjectName("primary")
        b.clicked.connect(self._import_appimage)
        h.addWidget(b)
        self.lay.addWidget(g)

        # --- Web
        g = QGroupBox("Webové aplikace")
        self._linux_groups.append(g)
        h = QHBoxLayout(g)
        h.addWidget(QLabel("Prohlížeč:"))
        self.browser = QComboBox()
        h.addWidget(self.browser)
        b = QPushButton("Přidat vlastní web…")
        b.setObjectName("primary")
        b.clicked.connect(self._add_webapp)
        h.addWidget(b)
        h.addStretch()
        self.lay.addWidget(g)

        # --- ostatní
        g = QGroupBox("Údržba")
        h = QHBoxLayout(g)
        b = QPushButton("Znovu načíst všechny zdroje")
        b.clicked.connect(self.reload_requested)
        h.addWidget(b)
        b = QPushButton("Vymazat cache ikon")
        b.clicked.connect(self._clear_cache)
        h.addWidget(b)
        h.addStretch()
        self.lay.addWidget(g)
        if IS_WIN:
            for g in self._linux_groups:
                g.hide()
            g = QGroupBox("Instalace ze souboru")
            h = QHBoxLayout(g)
            b = QPushButton("📦  Instalovat ze souboru (.msi, .exe, .msix, .nupkg)…")
            b.setObjectName("primary")
            b.clicked.connect(self.open_files_requested)
            h.addWidget(b)
            h.addStretch()
            self.lay.insertWidget(self.lay.count() - 1, g)
        self.lay.addStretch()
        # dlouhé popisky se zalamují a nerozšiřují stránku do strany
        from PyQt6.QtWidgets import QSizePolicy
        for w in body.findChildren(QLabel):
            w.setWordWrap(True)
        for w in body.findChildren(QCheckBox):
            w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            w.setMinimumWidth(120)

    # ------------------------------------------------------------
    def refresh(self):
        self._refresh_ignored()
        self._refresh_github()
        self._refresh_local_dirs()
        # zdroje
        while self.src_grid.count():
            w = self.src_grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        native = self.store.backends.get("native")
        for r, (bid, b) in enumerate(self.store.backends.items()):
            cb = QCheckBox(b.label)
            cb.setChecked(self.cfg["backends"].get(bid, True))
            cb.toggled.connect(lambda c, bid=bid: self._toggle_backend(bid, c))
            ok = b.available()
            st = QLabel("● dostupné" if ok else f"● {b.unavailable_hint()}")
            st.setStyleSheet(f"color: {'#3cc47c' if ok else '#f0a030'};")
            self.src_grid.addWidget(cb, r, 0)
            self.src_grid.addWidget(st, r, 1)
            if IS_WIN and hasattr(b, "installed_ok") and not b.installed_ok():
                st.setText("● katalog dostupný, samotné choco zatím nenainstalováno")
                st.setStyleSheet("color: #f0a030;")
            setup = b.setup_op() if (not ok or (hasattr(b, "installed_ok") and not b.installed_ok())) else None
            if setup:
                btn = QPushButton(f"Nainstalovat {b.label}")
                btn.clicked.connect(lambda _, o=setup, bid=bid: self.op_requested.emit(o, bid))
                self.src_grid.addWidget(btn, r, 2)
            if native and not ok and bid in ("flatpak", "snap") and native.available():
                btn = QPushButton("Nainstalovat podporu")
                btn.clicked.connect(lambda _, w=bid: self.op_requested.emit(native.support_op(w), "reload"))
                self.src_grid.addWidget(btn, r, 2)
            if native and bid == "native" and ok and not native._files():
                btn = QPushButton("Nainstalovat AppStream data")
                btn.clicked.connect(lambda: self.op_requested.emit(native.support_op("appstream"), "reload"))
                self.src_grid.addWidget(btn, r, 2)
        self.src_grid.setColumnStretch(1, 1)

        if IS_WIN:
            self._refresh_prio()
            return
        # remotes
        fp = self.store.backends["flatpak"]
        rem = fp.remotes() if fp.available() else []
        self.remotes.setRowCount(len(rem))
        for i, (n, scope, url, dis) in enumerate(rem):
            for j, val in enumerate((n, scope, url, "vypnutý" if dis else "aktivní")):
                self.remotes.setItem(i, j, QTableWidgetItem(val))
        self.remotes.resizeColumnToContents(0)

        self._refresh_prio()

        # prohlížeče
        self.browser.blockSignals(True)
        self.browser.clear()
        self.browser.addItem("auto")
        for label, _ in available_browsers():
            self.browser.addItem(label)
        self.browser.setCurrentText(self.cfg["web_browser"])
        self.browser.blockSignals(False)
        try:
            self.browser.currentTextChanged.disconnect()
        except TypeError:
            pass
        self.browser.currentTextChanged.connect(lambda t: self.cfg.__setitem__("web_browser", t))

    # ------------------------------------------------------------ GitHub
    def _gh_sources(self):
        from ..backends.github import DEFAULT_SOURCES
        s = self.cfg["github_sources"]
        return list(DEFAULT_SOURCES if s is None else s)

    def _refresh_github(self):
        self.gh_list.clear()
        for s in self._gh_sources():
            self.gh_list.addItem(("👤  " if "/" not in s else "📦  ") + s)

    def ask_add_github(self):
        from ..backends.github import parse_source
        text, ok = QInputDialog.getText(self, "Přidat GitHub zdroj",
                                        "Repozitář nebo účet:\n"
                                        "  • https://github.com/vlastnik/repozitar\n"
                                        "  • vlastnik/repozitar\n"
                                        "  • vlastnik  (všechny jeho repozitáře)")
        if not ok or not text.strip():
            return
        src = parse_source(text)
        if not src:
            QMessageBox.warning(self, "GitHub", "Tohle nevypadá jako GitHub repozitář ani účet.")
            return
        cur = self._gh_sources()
        if src.lower() in (c.lower() for c in cur):
            QMessageBox.information(self, "GitHub", f"{src} už v seznamu je.")
            return
        self.cfg["github_sources"] = cur + [src]
        self._refresh_github()
        self.store.load_backend("github")
        self.filters_changed.emit()

    def _remove_github(self):
        it = self.gh_list.currentItem()
        if not it:
            return
        src = it.text().split("  ", 1)[-1]
        self.cfg["github_sources"] = [s for s in self._gh_sources() if s != src]
        self._refresh_github()
        self.store.load_backend("github")
        self.filters_changed.emit()

    def add_source_filter(self, tree):
        """Filtr zdrojů (strom s fajfkami) – umístí se hned nad „Zdroje aplikací“."""
        g = QGroupBox("Filtr zdrojů – které zdroje a repozitáře zobrazovat")
        v = QVBoxLayout(g)
        hint = QLabel("Odškrtnutím zdroje nebo repozitáře se jeho aplikace skryjí ze seznamů (zdroj zůstává zapnutý).")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        v.addWidget(hint)
        tree.setMinimumHeight(210)
        v.addWidget(tree)
        # nahoru: nejdřív zdroje aplikací, hned pod nimi filtr
        self.lay.removeWidget(self.g_src)
        self.lay.insertWidget(1, self.g_src)
        self.lay.insertWidget(2, g)

    def _refresh_prio(self):
        self.prio.clear()
        for bid in self.cfg["priority"]:
            if bid in self.store.backends:
                self.prio.addItem(self.store.backends[bid].label)
                self.prio.item(self.prio.count() - 1).setData(Qt.ItemDataRole.UserRole, bid)

    def _refresh_local_dirs(self):
        self.local_dirs.clear()
        for d in self.cfg["local_dirs"] or []:
            self.local_dirs.addItem(d)

    def _add_local_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Složka s balíčky", os.path.expanduser("~"))
        if d and d not in (self.cfg["local_dirs"] or []):
            self.cfg["local_dirs"] = (self.cfg["local_dirs"] or []) + [d]
            self._refresh_local_dirs()
            self.store.load_backend("local")

    def _remove_local_dir(self):
        it = self.local_dirs.currentItem()
        if it:
            self.cfg["local_dirs"] = [d for d in self.cfg["local_dirs"] if d != it.text()]
            self._refresh_local_dirs()
            self.store.load_backend("local")

    def _toggle_default(self, on):
        from .. import integration
        self.cfg["default_store"] = on
        if on:
            done = integration.enable(self.cfg["autostart_updates"])
            QMessageBox.information(self, "Výchozí obchod", "Hotovo:\n• " + "\n• ".join(done or ["nastaveno"]))
        else:
            integration.disable()
            QMessageBox.information(self, "Výchozí obchod", "Původní obchod s aplikacemi a jeho upozornění "
                                    "jsou vrácené. (Přiřazení balíčků k Linux Store zůstává.)")

    def _toggle_autoupd(self, on):
        from .. import integration
        from ..tray import start_tray, send_to_tray
        self.cfg["autostart_updates"] = on
        integration.set_autostart(on)
        if on:
            start_tray()
        else:
            send_to_tray("quit")

    def _toggle_tray_always(self, on):
        from ..tray import send_to_tray, start_tray
        self.cfg["tray_always"] = on
        if send_to_tray("quit"):
            QTimer.singleShot(1500, start_tray)

    def _register_mime(self):
        from ..backends.pkgfile import register_mime
        ok, msg = register_mime()
        self.cfg["mime_registered"] = ok
        (QMessageBox.information if ok else QMessageBox.warning)(self, "Přiřazení souborů", msg)

    def _refresh_ignored(self):
        self.ignored.clear()
        for k in self.cfg["ignored_updates"] or []:
            self.ignored.addItem(k)

    def _unignore_selected(self):
        sel = {i.text() for i in self.ignored.selectedItems()}
        self.cfg["ignored_updates"] = [k for k in self.cfg["ignored_updates"] if k not in sel]
        self._refresh_ignored()
        self.updates_settings_changed.emit()

    def _unignore_all(self):
        self.cfg["ignored_updates"] = []
        self._refresh_ignored()
        self.updates_settings_changed.emit()

    def _toggle_backend(self, bid, on):
        be = dict(self.cfg["backends"])
        be[bid] = on
        self.cfg["backends"] = be
        if on and not any(e.backend == bid for e in self.store.entries.values()):
            if self.store.enabled(bid):
                self.store.load_backend(bid)
        self.filters_changed.emit()

    def _selected_remote(self):
        r = self.remotes.currentRow()
        if r < 0:
            return None
        return self.remotes.item(r, 0).text(), self.remotes.item(r, 1).text()

    def _add_remote(self, name, url):
        fp = self.store.backends["flatpak"]
        self.op_requested.emit(fp.add_remote_op(name, url, self.remote_scope.currentText()), "flatpak_reload")

    def _add_custom_remote(self):
        name, ok = QInputDialog.getText(self, "Nový Flatpak repozitář", "Název:")
        if not ok or not name.strip():
            return
        url, ok = QInputDialog.getText(self, "Nový Flatpak repozitář", "URL .flatpakrepo:")
        if ok and url.strip():
            self._add_remote(name.strip(), url.strip())

    def _enable_remote(self):
        sel = self._selected_remote()
        if sel:
            self.op_requested.emit(self.store.backends["flatpak"].enable_remote_op(*sel), "flatpak_reload")

    def _remove_remote(self):
        sel = self._selected_remote()
        if sel and QMessageBox.question(self, "Odebrat repozitář",
                                        f"Opravdu odebrat repozitář {sel[0]}?") == QMessageBox.StandardButton.Yes:
            self.op_requested.emit(self.store.backends["flatpak"].remove_remote_op(*sel), "flatpak_reload")

    def _move_prio(self, d):
        r = self.prio.currentRow()
        if r < 0 or not (0 <= r + d < self.prio.count()):
            return
        it = self.prio.takeItem(r)
        self.prio.insertItem(r + d, it)
        self.prio.setCurrentRow(r + d)
        self.cfg["priority"] = [self.prio.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.prio.count())]
        self.filters_changed.emit()

    def _pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Složka pro AppImage", os.path.expanduser(self.ai_dir.text()))
        if d:
            self.ai_dir.setText(d)
            self.cfg["appimage_dir"] = d

    def _import_appimage(self):
        f, _ = QFileDialog.getOpenFileName(self, "Vyberte AppImage", os.path.expanduser("~/Stažené"),
                                           "AppImage (*.AppImage *.appimage);;Vše (*)")
        if f:
            self.op_requested.emit(self.store.backends["appimage"].import_local_op(f), "appimage")

    def _add_webapp(self):
        d = WebAppDialog(self)
        if d.exec() and d.name.text().strip() and d.url.text().strip():
            web = self.store.backends["web"]
            self.op_requested.emit(web.add_custom_op(d.name.text().strip(), d.url.text().strip(),
                                                     d.cat.currentText()), "web_reload")

    def _clear_cache(self):
        shutil.rmtree(ICON_CACHE, ignore_errors=True)
        os.makedirs(ICON_CACHE, exist_ok=True)
        QMessageBox.information(self, "Cache", "Cache ikon byla vymazána.")
