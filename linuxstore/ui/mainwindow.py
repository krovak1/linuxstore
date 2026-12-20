"""Hlavní okno Linux Store / WinStore."""
import os
import time
from PyQt6.QtCore import Qt, QTimer, QSize
from PyQt6.QtGui import QIcon, QAction, QKeySequence, QCursor, QActionGroup
from PyQt6.QtWidgets import (QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QLabel, QListWidget,
                             QListWidgetItem, QLineEdit, QComboBox, QToolButton, QPushButton,
                             QStackedWidget, QTreeWidget, QTreeWidgetItem, QProgressBar, QMessageBox,
                             QSplitter, QButtonGroup, QFrame, QMenu, QApplication, QFileDialog)

from ..core import APP_NAME, VERSION, CATEGORIES, Config, which, launch_detached, log, IS_WIN
from .store import AppStore
from .icons import IconLoader
from .listview import AppListModel, AppDelegate, AppListView, ROLE
from .detail import DetailPage, BACKEND_LABEL
from .settings import SettingsPage
from .jobs import JobRunner, JobsPanel
from .pkgdialog import PackageDialog
from ..backends import pkgfile
from . import theme

SORTS = [("relevance", "Doporučené"), ("popular", "Nejoblíbenější"), ("name", "Název A → Z"), ("name_desc", "Název Z → A"),
         ("source", "Podle zdroje"), ("installed", "Nainstalované nahoře"),
         ("sources_count", "Nejvíce zdrojů"), ("size", "Velikost")]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {VERSION}")
        self.setWindowIcon(QIcon.fromTheme("linuxstore", QIcon.fromTheme("system-software-install")))
        self.resize(1380, 880)
        self.cfg = Config()
        self.store = AppStore(self.cfg)
        self.icons = IconLoader()
        self.runner = JobRunner()
        self.mode, self.category = "all", None
        self._origin_sig = None
        self._last_upd_count = 0

        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_sidebar())

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        rl.addWidget(self._build_topbar())

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_list_page())

        self.detail = DetailPage(self.store, self.icons)
        self.detail.back.connect(lambda: self.stack.setCurrentIndex(0))
        self.detail.action.connect(self.do_action)
        self.stack.addWidget(self.detail)

        self.settings = SettingsPage(self.store)
        self.settings.add_source_filter(self.tree)
        self.settings.reload_requested.connect(self.reload_all)
        self.settings.filters_changed.connect(self.refresh_view)
        self.settings.op_requested.connect(lambda op, after: self.run_op(op, after))
        self.settings.theme_changed.connect(self.set_theme)
        self.settings.updates_settings_changed.connect(self._updates_settings_changed)
        self.settings.open_files_requested.connect(self.choose_files)
        self.stack.addWidget(self.settings)

        self.jobs = JobsPanel(self.runner)
        self.jobs.btn_hide.clicked.connect(lambda: self.jobs.hide())
        self.jobs.hide()
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.stack)
        split.addWidget(self.jobs)
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        rl.addWidget(split, 1)
        rl.addWidget(self._build_selbar())
        root.addWidget(right, 1)

        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setMaximumWidth(140)
        self.busy.setMaximumHeight(8)
        self.busy.hide()
        self.statusBar().addPermanentWidget(self.busy)

        # signály
        self.icons.ready.connect(lambda src, size: self.model.icon_ready(src))
        self._view_timer = QTimer(singleShot=True, interval=250, timeout=self.refresh_view)
        self._search_timer = QTimer(singleShot=True, interval=700, timeout=self._live_search)
        self._upd_timer = QTimer(timeout=self.store.check_updates)
        self.store.changed.connect(lambda: self._view_timer.start())
        self.store.log.connect(lambda t: self.statusBar().showMessage(t, 6000))
        self.store.busy.connect(self.busy.setVisible)
        self.store.updates_checked.connect(self._updates_checked)
        self.runner.changed.connect(self._jobs_changed)

        self.view.set_mode(self.cfg["view"])
        self.setWindowIcon(theme.app_icon())
        self.refresh_icons()
        self.addAction(QAction(self, shortcut=QKeySequence("Ctrl+F"), triggered=self.search.setFocus))
        self.addAction(QAction(self, shortcut=QKeySequence("F5"), triggered=self.reload_all))
        self.addAction(QAction(self, shortcut=QKeySequence("Ctrl+A"), triggered=self._select_all))
        self.addAction(QAction(self, shortcut=QKeySequence("Esc"), triggered=self._escape))

        self._updates_settings_changed()
        self.setAcceptDrops(True)
        self.nav.setCurrentRow(0)
        QTimer.singleShot(50, self.store.load_all)
        if IS_WIN:
            QTimer.singleShot(2500, self._auto_setup_windows)
        else:
            QTimer.singleShot(1500, self._auto_register_mime)
            QTimer.singleShot(2500, self._ask_default_store)
            QTimer.singleShot(5000, self._ensure_tray)

    # ------------------------------------------------------------ stavba UI
    def _build_sidebar(self):
        sb = QWidget()
        sb.setObjectName("sidebar")
        sb.setFixedWidth(240)
        l = QVBoxLayout(sb)
        l.setContentsMargins(14, 18, 14, 14)
        l.setSpacing(4)
        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(theme.app_pixmap(38))
        brand.addWidget(logo)
        bcol = QVBoxLayout()
        bcol.setSpacing(0)
        b1 = QLabel(APP_NAME)
        b1.setObjectName("brand")
        b2 = QLabel("obchod s aplikacemi")
        b2.setObjectName("brandsub")
        bcol.addWidget(b1)
        bcol.addWidget(b2)
        brand.addSpacing(6)
        brand.addLayout(bcol)
        brand.addStretch()
        l.addLayout(brand)
        l.addSpacing(14)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setIconSize(QSize(20, 20))
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        def add(text, data, ic, title=None):
            if title:
                it = QListWidgetItem(title)
                it.setFlags(Qt.ItemFlag.NoItemFlags)
                self.nav.addItem(it)
            it = QListWidgetItem(text)
            it.setData(Qt.ItemDataRole.UserRole, data)
            it.setData(Qt.ItemDataRole.UserRole + 1, ic)
            self.nav.addItem(it)
            return it
        add("Objevovat", ("all", None), "home")
        self.nav_installed = add("Nainstalované", ("installed", None), "installed")
        self.nav_updates = add("Aktualizace", ("updates", None), "update")
        add("Nastavení", ("settings", None), "settings")
        first = True
        for name, _emoji in CATEGORIES:
            add(name, ("all", name), name, "KATEGORIE" if first else None)
            first = False
        self.nav.currentItemChanged.connect(self._nav_changed)
        self.nav.currentItemChanged.connect(lambda *_: self.refresh_nav_icons())
        l.addWidget(self.nav, 1)
        # filtr zdrojů je v Nastavení (v postranním panelu na něj nebylo místo)
        self.tree = QTreeWidget()
        self.tree.setObjectName("sources")
        self.tree.setHeaderHidden(True)
        self.tree.itemChanged.connect(self._tree_changed)

        v = QLabel("Vzhled")
        v.setObjectName("brandsub")
        l.addWidget(v)
        self.theme_cb = QComboBox()
        for key in theme.ORDER:
            self.theme_cb.addItem(theme.THEMES[key]["label"], key)
        self.theme_cb.setCurrentIndex(max(0, self.theme_cb.findData(self.cfg["theme"])))
        self.theme_cb.currentIndexChanged.connect(lambda: self.set_theme(self.theme_cb.currentData()))
        l.addWidget(self.theme_cb)
        ver = QLabel(f"v{VERSION}")
        ver.setObjectName("version")
        l.addWidget(ver)
        return sb

    def refresh_nav_icons(self):
        cur = self.nav.currentItem()
        for i in range(self.nav.count()):
            it = self.nav.item(i)
            ic = it.data(Qt.ItemDataRole.UserRole + 1)
            if ic:
                it.setIcon(theme.icon(ic, theme.nav_color(ic), 20, 2.1 if it is cur else 1.8))

    def _build_topbar(self):
        tb = QWidget()
        tb.setObjectName("topbar")
        h = QHBoxLayout(tb)
        h.setContentsMargins(16, 10, 16, 10)
        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Hledat aplikace ve všech zdrojích…  (Ctrl+F)")
        self.search_icon = self.search.addAction(theme.icon("search", theme.FG2, 16),
                                                 QLineEdit.ActionPosition.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._search_changed)
        h.addWidget(self.search, 1)
        h.addWidget(QLabel("Řadit:"))
        self.sort = QComboBox()
        for k, v in SORTS:
            self.sort.addItem(v, k)
        self.sort.setCurrentIndex(max(0, self.sort.findData(self.cfg["sort"])))
        self.sort.currentIndexChanged.connect(self._sort_changed)
        h.addWidget(self.sort)
        self.b_grid = QToolButton(checkable=True, toolTip="Mřížka")
        self.b_list = QToolButton(checkable=True, toolTip="Seznam")
        grp = QButtonGroup(self)
        for b in (self.b_grid, self.b_list):
            grp.addButton(b)
            b.setFixedSize(36, 34)
            b.setIconSize(QSize(18, 18))
            h.addWidget(b)
        (self.b_grid if self.cfg["view"] == "grid" else self.b_list).setChecked(True)
        self.b_grid.clicked.connect(lambda: self._set_view("grid"))
        self.b_list.clicked.connect(lambda: self._set_view("list"))

        self.theme_actions = {}

        b = QPushButton(" Ze souboru")
        b.setObjectName("tool")
        self._tb_icons = [(b, "box")]
        b.setToolTip("Instalovat .msi / .exe / .msix / .nupkg" if IS_WIN else
                     "Instalovat .rpm / .deb / .pkg.tar.zst / .flatpakref / .snap / .AppImage")
        b.clicked.connect(self.choose_files)
        h.addWidget(b)
        b = QPushButton(" GitHub")
        b.setObjectName("tool")
        self._tb_icons.append((b, "github"))
        b.setToolTip("Přidat GitHub repozitář nebo účet jako zdroj aplikací")
        b.clicked.connect(lambda: self.settings.ask_add_github())
        h.addWidget(b)
        b = QPushButton(" Obnovit")
        b.setObjectName("tool")
        self._tb_icons.append((b, "update"))
        b.setToolTip("Znovu načíst katalogy (F5)")
        b.clicked.connect(self.reload_all)
        h.addWidget(b)
        self.b_jobs = QPushButton(" Úlohy")
        self.b_jobs.setObjectName("tool")
        self._tb_icons.append((self.b_jobs, "log"))
        self.b_jobs.clicked.connect(lambda: self.jobs.setVisible(not self.jobs.isVisible()))
        h.addWidget(self.b_jobs)
        return tb

    def _build_list_page(self):
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(16, 12, 16, 4)
        hdr = QHBoxLayout()
        self.page_title = QLabel("Objevovat")
        self.page_title.setObjectName("pageTitle")
        self.count_lbl = QLabel()
        self.count_lbl.setObjectName("muted")
        hdr.addWidget(self.page_title)
        hdr.addSpacing(10)
        hdr.addWidget(self.count_lbl)
        hdr.addStretch()
        # ovládání aktualizací
        self.upd_box = QWidget()
        ub = QHBoxLayout(self.upd_box)
        ub.setContentsMargins(0, 0, 0, 0)
        self.last_check_lbl = QLabel()
        self.last_check_lbl.setObjectName("muted")
        self.b_check = QPushButton(" Zkontrolovat")
        self.b_check.clicked.connect(self.check_updates)
        self.b_show_ignored = QPushButton("Ignorované")
        self.b_show_ignored.setCheckable(True)
        self.b_show_ignored.toggled.connect(lambda: self.refresh_view(reset_scroll=True))
        self.b_upd_sel = QPushButton("Vybrat vše")
        self.b_upd_sel.clicked.connect(self._select_all)
        self.btn_update_all = QPushButton(" Aktualizovat vše")
        self.btn_update_all.setObjectName("primary")
        self.btn_update_all.clicked.connect(self.update_all)
        for w in (self.last_check_lbl, self.b_check, self.b_show_ignored, self.b_upd_sel, self.btn_update_all):
            ub.addWidget(w)
        self.upd_box.hide()
        hdr.addWidget(self.upd_box)
        pl.addLayout(hdr)

        self.model = AppListModel()
        self.delegate = AppDelegate(self.icons, self.store.backends, self.model)
        self.view = AppListView(self.delegate)
        self.view.setModel(self.model)
        self.view.clicked.connect(self._item_clicked)
        self.empty = QLabel()
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pl.addWidget(self.view)
        pl.addWidget(self.empty)
        return page

    def _build_selbar(self):
        bar = QFrame()
        bar.setObjectName("selbar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(16, 8, 16, 8)
        self.sel_lbl = QLabel()
        f = self.sel_lbl.font()
        f.setBold(True)
        self.sel_lbl.setFont(f)
        h.addWidget(self.sel_lbl)
        b = QPushButton("Vybrat vše zobrazené")
        b.clicked.connect(self._select_all)
        h.addWidget(b)
        b = QPushButton("Zrušit výběr")
        b.clicked.connect(self._clear_selection)
        h.addWidget(b)
        h.addStretch()
        self.b_sel_remove = QPushButton()
        self.b_sel_remove.setObjectName("danger")
        self.b_sel_remove.clicked.connect(lambda: self.batch("remove"))
        self.b_sel_update = QPushButton()
        self.b_sel_update.clicked.connect(lambda: self.batch("update"))
        self.b_sel_install = QPushButton()
        self.b_sel_install.setObjectName("primary")
        self.b_sel_install.setMinimumWidth(220)
        self.b_sel_install.clicked.connect(lambda: self.batch("install"))
        h.addWidget(self.b_sel_remove)
        h.addWidget(self.b_sel_update)
        h.addWidget(self.b_sel_install)
        bar.hide()
        self.selbar = bar
        return bar

    # ------------------------------------------------------------ motiv
    def refresh_icons(self):
        self.refresh_nav_icons()
        self.search_icon.setIcon(theme.icon("search", theme.FG2, 16))
        self.b_grid.setIcon(theme.icon("grid", theme.FG))
        self.b_list.setIcon(theme.icon("list", theme.FG))
        for b, ic in getattr(self, "_tb_icons", []):
            b.setIcon(theme.icon(ic, theme.FG, 18))
        self.btn_update_all.setIcon(theme.icon("update", "#ffffff", 18))
        self.b_check.setIcon(theme.icon("search", theme.FG, 16))
        self.b_sel_install.setIcon(theme.icon("download", "#ffffff", 18))
        self.b_sel_update.setIcon(theme.icon("update", theme.FG, 18))
        self.b_sel_remove.setIcon(theme.icon("trash", "#ffffff", 18))
        self.detail.refresh_icons()

    def set_theme(self, name):
        theme.apply(QApplication.instance(), name)
        self.cfg["theme"] = name
        self.refresh_icons()
        if hasattr(self, "theme_cb") and self.theme_cb.findData(name) != self.theme_cb.currentIndex():
            self.theme_cb.blockSignals(True)
            self.theme_cb.setCurrentIndex(self.theme_cb.findData(name))
            self.theme_cb.blockSignals(False)
        i = self.settings.theme_cb.findData(name)
        if i >= 0 and self.settings.theme_cb.currentIndex() != i:
            self.settings.theme_cb.blockSignals(True)
            self.settings.theme_cb.setCurrentIndex(i)
            self.settings.theme_cb.blockSignals(False)
        self.view.viewport().update()
        if self.stack.currentIndex() == 1:
            self.detail.refresh()

    # ------------------------------------------------------------ navigace a filtry
    def _nav_changed(self, cur, prev):
        if not cur:
            return
        data = cur.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        mode, cat = data
        if mode == "settings":
            self.settings.refresh()
            self.stack.setCurrentIndex(2)
            return
        self.mode, self.category = mode, cat
        titles = {"all": "Objevovat", "installed": "Nainstalované", "updates": "Aktualizace"}
        self.page_title.setText(cat or titles[mode])
        self.upd_box.setVisible(mode == "updates")
        if mode != "updates":
            self.b_show_ignored.setChecked(False)
        self.stack.setCurrentIndex(0)
        self.refresh_view(reset_scroll=True)

    def _escape(self):
        if self.stack.currentIndex() != 0:
            self.stack.setCurrentIndex(0)
        elif self.model.selected:
            self._clear_selection()

    def _search_changed(self, text):
        if self.stack.currentIndex() != 0:
            self.stack.setCurrentIndex(0)
            cur = self.nav.currentItem()
            if cur and cur.data(Qt.ItemDataRole.UserRole)[0] == "settings":
                self.nav.setCurrentRow(0)
        self._view_timer.start()
        if len(text.strip()) >= 3:
            self._search_timer.start()

    def _live_search(self):
        self.store.live_search(self.search.text().strip())

    def _sort_changed(self):
        self.cfg["sort"] = self.sort.currentData()
        self.refresh_view(reset_scroll=True)

    def _set_view(self, mode):
        self.cfg["view"] = mode
        self.view.set_mode(mode)

    def _rebuild_tree(self):
        origins = self.store.origins()
        if "systém" in origins.get("native", []):
            origins["native"].remove("systém")
        sig = tuple(sorted((k, tuple(v)) for k, v in origins.items()))
        if sig == self._origin_sig:
            return
        self._origin_sig = sig
        disabled = set(self.cfg["disabled_origins"] or [])
        self.tree.blockSignals(True)
        self.tree.clear()
        for bid in self.cfg["priority"]:
            if bid not in origins or not origins[bid]:
                continue
            b = self.store.backends[bid]
            top = QTreeWidgetItem([b.label])
            top.setFlags(top.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
            for o in origins[bid]:
                ch = QTreeWidgetItem([o])
                ch.setData(0, Qt.ItemDataRole.UserRole, f"{bid}/{o}")
                ch.setFlags(ch.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                ch.setCheckState(0, Qt.CheckState.Unchecked if f"{bid}/{o}" in disabled
                                 else Qt.CheckState.Checked)
                top.addChild(ch)
            self.tree.addTopLevelItem(top)
            top.setExpanded(len(origins[bid]) > 1)
        self.tree.blockSignals(False)

    def _tree_changed(self, item, col):
        dis = []
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                ch = top.child(j)
                if ch.checkState(0) == Qt.CheckState.Unchecked:
                    dis.append(ch.data(0, Qt.ItemDataRole.UserRole))
        self.cfg["disabled_origins"] = dis
        self._view_timer.start()

    def refresh_view(self, reset_scroll=False):
        self._rebuild_tree()
        sb = self.view.verticalScrollBar()
        pos = sb.value()
        mode = "ignored" if (self.mode == "updates" and self.b_show_ignored.isChecked()) else self.mode
        items = self.store.query(mode, self.category, self.search.text(),
                                 sort=self.sort.currentData(), merge=self.cfg["merge_duplicates"],
                                 only_icon=self.cfg["only_with_icon"])
        self.model.set_items(items)
        if self.delegate.mode == "grid":
            self.view._fit_grid()
        if not reset_scroll:
            QTimer.singleShot(0, lambda: sb.setValue(pos))
        # výběr: aktualizovat objekty (po reloadu jsou nové instance)
        for k in list(self.model.selected):
            if k in self.store.entries:
                self.model.selected[k] = self.store.entries[k]
            else:
                del self.model.selected[k]
        total, inst, upd = self.store.counts()
        self.count_lbl.setText(f"{len(items)} aplikací")
        self.nav_installed.setText(f"Nainstalované  ({inst})")
        self.nav_updates.setText(f"Aktualizace  ({upd})" if upd else "Aktualizace")
        self.btn_update_all.setEnabled(upd > 0)
        self._update_last_check()
        self.empty.setVisible(not items)
        self.view.setVisible(bool(items))
        if not items:
            if self.store._running:
                self.empty.setText("Načítám zdroje…")
            elif self.mode == "updates":
                self.empty.setText("✔  Vše je aktuální.")
            else:
                self.empty.setText("Nic nenalezeno.")
        self._update_selbar()
        if self.stack.currentIndex() == 1:
            self.detail.busy_keys = self.model.busy
            self.detail.refresh()

    def reload_all(self):
        self._origin_sig = None
        self.store.load_all()

    # ------------------------------------------------------------ aktualizace
    def check_updates(self):
        self.b_check.setEnabled(False)
        self.b_check.setText("Kontroluji…")
        self.store.check_updates()

    def _update_last_check(self):
        lc = self.store.last_check
        self.last_check_lbl.setText(time.strftime("Zkontrolováno %H:%M", time.localtime(lc)) if lc else "")

    def _updates_checked(self, count):
        self.b_check.setEnabled(True)
        self.b_check.setText(" Zkontrolovat")
        self._update_last_check()
        if count:
            self.statusBar().showMessage(f"K dispozici je {count} aktualizací.", 10000)
        if count > self._last_upd_count and self.cfg["notify_updates"]:
            self.notify(f"K dispozici je {count} aktualizací.")
        self._last_upd_count = count

    def _updates_settings_changed(self):
        h = int(self.cfg["update_interval_h"] or 0)
        if h > 0:
            self._upd_timer.start(h * 3600 * 1000)
        else:
            self._upd_timer.stop()
        for bid in self.store.backends:
            self.store._mark_updates(bid)
        self.store.changed.emit()

    def update_all(self):
        n = 0
        for bid, b in self.store.backends.items():
            if not self.store.enabled(bid):
                continue
            ups = [e for e in self.store.entries.values() if e.backend == bid and e.update]
            if not ups:
                continue
            op = b.update_all()
            if op:
                self.run_op(op, bid, ups)
                n += 1
            else:
                for o, apps in b.update_many(ups):
                    if o:
                        self.run_op(o, bid, apps)
                        n += 1
        if not n:
            QMessageBox.information(self, APP_NAME, "Vše je aktuální.")

    # ------------------------------------------------------------ výběr
    def _item_clicked(self, index):
        e, _ = index.data(ROLE)
        pos = self.view.viewport().mapFromGlobal(QCursor.pos())
        hit = self.delegate.hit(self.view.visualRect(index), pos)
        if hit == "check":
            self.model.toggle(e)
            self._update_selbar()
        elif hit == "action":
            if e.key in self.model.busy:
                return
            if e.update:
                self.do_action("update", e)
            elif e.installed:
                if e.id != "__system__":
                    self.do_action("launch", e)
            else:
                self.do_action("install", e)
        else:
            self.detail.busy_keys = self.model.busy
            self.detail.show_entry(e)
            self.stack.setCurrentIndex(1)

    def _select_all(self):
        if self.stack.currentIndex() == 0:
            self.model.select_all()
            self._update_selbar()

    def _clear_selection(self):
        self.model.clear_selection()
        self._update_selbar()

    def _sel_groups(self):
        sel = [e for e in self.model.selected.values() if e.key not in self.model.busy]
        return ([e for e in sel if not e.installed],
                [e for e in sel if e.update],
                [e for e in sel if e.installed and e.id != "__system__"])

    def _update_selbar(self):
        n = len(self.model.selected)
        self.selbar.setVisible(n > 0)
        if not n:
            return
        inst, upd, rem = self._sel_groups()
        self.sel_lbl.setText(f"Vybráno: {n}")
        self.b_sel_install.setText(f" Instalovat vybrané ({len(inst)})")
        self.b_sel_install.setEnabled(bool(inst))
        self.b_sel_update.setText(f" Aktualizovat ({len(upd)})")
        self.b_sel_update.setVisible(bool(upd))
        self.b_sel_remove.setText(f"Odebrat ({len(rem)})")
        self.b_sel_remove.setVisible(bool(rem))

    def batch(self, action):
        inst, upd, rem = self._sel_groups()
        apps = {"install": inst, "update": upd, "remove": rem}[action]
        if not apps:
            return
        if action == "remove":
            if not self._confirm_remove(apps):
                return
        by_backend = {}
        for e in apps:
            by_backend.setdefault(e.backend, []).append(e)
        for bid, group in by_backend.items():
            b = self.store.backends[bid]
            fn = {"install": b.install_many, "update": b.update_many, "remove": b.remove_many}[action]
            for op, g in fn(group):
                self.run_op(op, bid, g)
        for e in apps:
            self.model.selected.pop(e.key, None)
        self.view.viewport().update()
        self._update_selbar()

    # ------------------------------------------------------------ odebrání s náhledem
    CRITICAL = ("kernel", "linux", "systemd", "glibc", "dnf", "rpm", "apt", "dpkg", "pacman", "zypper",
                "plasma-desktop", "plasma-workspace", "gnome-shell", "sddm", "gdm", "xorg-x11-server",
                "mesa", "NetworkManager", "network-manager", "sudo", "polkit", "bash", "coreutils", "python3",
                "kwin", "pipewire", "dbus", "grub2", "shim", "firmware")

    def _confirm_remove(self, apps):
        names = ", ".join(e.name for e in apps[:15]) + ("…" if len(apps) > 15 else "")
        pkgs = [e.id for e in apps if e.backend in ("native", "local")]
        native = self.store.backends.get("native")
        extra, crit = [], []
        if pkgs and native and native.available():
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                will = native.remove_preview(pkgs)
            finally:
                QApplication.restoreOverrideCursor()
            extra = [n for n in will if n not in pkgs]
            crit = [n for n in will if any(n == c or n.startswith(c + "-") or n.startswith(c + "_")
                                           for c in self.CRITICAL)]
            log(f"náhled odebrání {pkgs}: {will}")
        msg = f"Opravdu odebrat {len(apps)} {'aplikaci' if len(apps) == 1 else 'aplikací'}?\n\n{names}"
        if extra:
            shown = ", ".join(extra[:40]) + (f" … (+{len(extra) - 40})" if len(extra) > 40 else "")
            msg += f"\n\nSpolu s nimi se odebere ještě {len(extra)} balíčků:\n{shown}"
        box = QMessageBox(QMessageBox.Icon.Warning if (extra or crit) else QMessageBox.Icon.Question,
                          "Odebrat", msg, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        if crit:
            box.setInformativeText("⚠ POZOR: odebrání zasáhne důležité systémové balíčky: " + ", ".join(crit[:10]) +
                                   "\nTo může poškodit systém. Pokračujte jen pokud přesně víte, co děláte.")
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    # ------------------------------------------------------------ akce
    def run_op(self, op, after=None, apps=None):
        if op is None:
            return
        keys = [e.key for e in (apps or [])]
        for k in keys:
            self.model.set_busy(k, True)

        def done(ok):
            for k in keys:
                self.model.set_busy(k, False)
            if not IS_WIN:
                from ..tray import send_to_tray
                send_to_tray("recheck")              # ikona hlídače se po instalaci / aktualizaci obnoví
            if after == "reload":
                self.reload_all()
            elif after == "flatpak_reload":
                self.store.load_backend("flatpak")
                self.settings.refresh()
            elif after == "web_reload":
                self.store.load_backend("web")
            elif after:
                self.store.refresh_state(after)
                if after == "native":
                    self.store.refresh_state("local")
                elif after == "local":
                    self.store.refresh_state("native")
            if not ok:
                self.statusBar().showMessage(f"Úloha selhala: {op.title}", 10000)
                job = next((j for j in reversed(self.runner.jobs) if j.op is op), None)
                tail = "\n".join(job.log[-12:]) if job else ""
                log(f"úloha selhala: {op.title}\n{tail}")
                if "Not authorized" in tail or "dismissed" in tail.lower() or "126" in tail[-40:]:
                    tail = "Ověření heslem bylo zrušeno nebo selhalo.\n\n" + tail
                QMessageBox.warning(self, "Úloha selhala", f"{op.title}\n\n{tail}")
            self._update_selbar()
        self.runner.add(op, done)
        self.jobs.show()
        self._update_selbar()
        if self.stack.currentIndex() == 1:
            self.detail.refresh()

    def do_action(self, action, e):
        b = self.store.backends[e.backend]
        if action == "launch":
            if not b.launch(e):
                QMessageBox.warning(self, "Spuštění", f"Aplikaci {e.name} se nepodařilo spustit.")
            return
        if action == "source":
            op = b.install_source(e) if hasattr(b, "install_source") else None
            if op:
                self.run_op(op, e.backend, [e])
            return
        if action in ("ignore", "unignore"):
            self.store.set_ignored(e, action == "ignore")
            self.detail.refresh()
            return
        if e.key in self.model.busy:
            return
        if action == "remove":
            if not self._confirm_remove([e]):
                return
            op = b.remove(e)
        elif action == "install":
            op = b.install(e)
        else:
            op = b.update(e)
        if op is None:
            QMessageBox.information(self, APP_NAME, "Tato akce není pro daný zdroj dostupná.")
            return
        self.run_op(op, e.backend, [e])

    # ------------------------------------------------------------ balíčky ze souboru
    def handle_special(self, sp):
        """--updates → stránka Aktualizace; appstream:ID → vyhledat aplikaci (odkaz z webu / Discover)."""
        if sp == "--updates":
            for i in range(self.nav.count()):
                d = self.nav.item(i).data(Qt.ItemDataRole.UserRole)
                if d and d[0] == "updates":
                    self.nav.setCurrentRow(i)
                    break
            return
        if sp.startswith("appstream:"):
            app_id = sp.split(":", 1)[1].strip("/")
            if app_id.endswith(".desktop"):
                app_id = app_id[:-8]
            self.nav.setCurrentRow(0)
            match = next((e for e in self.store.entries.values() if e.id.lower() == app_id.lower()), None)
            if match:
                self.detail.busy_keys = self.model.busy
                self.detail.show_entry(match)
                self.stack.setCurrentIndex(1)
            else:
                self.search.setText(app_id.split(".")[-1])

    def _ensure_tray(self):
        """Linux: hlídač aktualizací na pozadí – zapsat do automatického spuštění a spustit, pokud neběží."""
        if not self.cfg["autostart_updates"]:
            return
        from .. import integration
        from ..tray import start_tray
        integration.set_autostart(True)
        start_tray()

    def _ask_default_store(self):
        """Linux: jednou se zeptat, jestli má být Linux Store výchozí obchod s aplikacemi."""
        from .. import integration
        if self.cfg["default_store"] is not None:
            if self.cfg["default_store"] and not integration.is_default():
                integration.enable(self.cfg["autostart_updates"])        # např. po přeinstalaci
            return
        others = [n.replace(".desktop", "") for n in integration.found_stores()]
        txt = ("Nastavit Linux Store jako výchozí obchod s aplikacemi?\n\n"
               "• otevře se místo " + (", ".join(others) if others else "Discover / GNOME Software / Pamac") +
               " (nabídka Start, „Spravovat software“, odkazy appstream://)\n"
               "• dvojklik na .rpm .deb .pkg.tar.zst .flatpakref .snap otevře Linux Store\n"
               "• upozornění na aktualizace po přihlášení od Linux Store\n\n"
               "Jde kdykoli vrátit v Nastavení.")
        yes = QMessageBox.question(self, APP_NAME, txt) == QMessageBox.StandardButton.Yes
        self.cfg["default_store"] = yes
        if yes:
            integration.enable(self.cfg["autostart_updates"])
            self.statusBar().showMessage("Linux Store je teď výchozí obchod s aplikacemi.", 10000)

    def notify(self, text):
        if IS_WIN:
            from PyQt6.QtWidgets import QSystemTrayIcon
            if not hasattr(self, "_tray"):
                self._tray = QSystemTrayIcon(self.windowIcon() if not self.windowIcon().isNull()
                                             else QApplication.windowIcon(), self)
                self._tray.activated.connect(lambda *_: (self.showNormal(), self.activateWindow()))
            self._tray.show()
            self._tray.showMessage(APP_NAME, text)
        elif which("notify-send"):
            launch_detached(["notify-send", "-a", APP_NAME, "-i", "system-software-update", APP_NAME, text])

    def _auto_setup_windows(self):
        """Windows: Chocolatey se při prvním spuštění nainstaluje samo (jedno UAC okno)."""
        from ..backends.choco import choco_exe
        if self.cfg["choco_setup_done"] or not self.cfg["backends"].get("choco", True):
            return
        if choco_exe():
            self.cfg["choco_setup_done"] = True
            return
        op = self.store.backends["choco"].setup_op()

        def after(ok):
            self.cfg["choco_setup_done"] = True       # neopakovat při každém startu (ručně v Nastavení)
            if ok:
                self.statusBar().showMessage("Chocolatey nainstalováno.", 8000)
        self.runner.add(op, lambda ok: (after(ok), self.store.refresh_state("choco")))
        self.jobs.show()
        self.statusBar().showMessage("Instaluji Chocolatey – potvrďte oprávnění správce (UAC)…", 15000)

    def choose_files(self):
        flt = __import__("linuxstore.backends.winfile", fromlist=["x"]).FILE_FILTER if IS_WIN else pkgfile.FILE_FILTER
        files, _ = QFileDialog.getOpenFileNames(self, "Vyberte balíčky", os.path.expanduser("~"), flt)
        if files:
            self.open_files(files)

    def open_files(self, paths, from_shell=False):
        log(f"open_files {paths} from_shell={from_shell}")
        missing = [p for p in paths if not os.path.isfile(p)]
        paths = [p for p in paths if os.path.isfile(p)]
        if missing:
            QMessageBox.warning(self, APP_NAME, "Soubor nebyl nalezen:\n" + "\n".join(missing))
        if not paths:
            return
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if IS_WIN:
            from ..backends import winfile
            ok = [p for p in paths if winfile.detect_type(p)]
            if not ok:
                QMessageBox.warning(self, APP_NAME, "Nepodporovaný typ souboru (podporováno: .msi, .exe, .msix, .appx, .nupkg).")
                return
            names = "\n".join(os.path.basename(p) for p in ok)
            if not from_shell and QMessageBox.question(self, "Instalace ze souboru", f"Nainstalovat?\n\n{names}") \
                    != QMessageBox.StandardButton.Yes:
                return
            for p in ok:
                op = winfile.install_op(p)
                self.run_op(op, op.backend)
            return
        if from_shell and self.cfg["file_autoinstall"]:
            # dvojklik ve správci souborů → rovnou instalovat, dialog jen při problému
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                infos = []
                for p in paths:
                    i = pkgfile.inspect(p)
                    i["installed"] = pkgfile.installed_version(i) if i["compatible"] else ""
                    infos.append(i)
            finally:
                QApplication.restoreOverrideCursor()
            log("autoinstall: " + "; ".join(f"{i['file']} name={i['name']} ver={i['version']} "
                                          f"compat={i['compatible']} {i['reason']} inst={i['installed']}"
                                          for i in infos))
            # nová verze, aktualizace i přeinstalace stejné verze rovnou; dialog jen při chybě nebo downgradu
            ok = all(i["compatible"] and (not i["installed"] or i["installed"] == "nainstalováno" or
                                          pkgfile.vercmp(i["version"], i["installed"]) >= 0) for i in infos)
            if ok:
                self._install_infos(infos)
                names = ", ".join(i["name"] or i["file"] for i in infos)
                self.statusBar().showMessage(f"Instaluji: {names} – potvrďte heslem", 15000)
                return
        dlg = PackageDialog(paths, self)
        if dlg.exec():
            self._install_infos(dlg.selected_infos())

    def _install_infos(self, infos):
        scope = self.cfg["flatpak_scope"]
        ops = pkgfile.install_ops(infos, "user" if scope == "user" else "system",
                                  self.store.backends["appimage"])
        if not ops:
            QMessageBox.warning(self, APP_NAME, "Pro vybrané soubory nebyla vytvořena žádná instalace.")
            return
        for op, bid, _infos in ops:
            log(f"instalace ze souboru: {op.cmd or op.title}")
            self.run_op(op, bid)
        self.jobs.show()

    def _auto_register_mime(self):
        first = not self.cfg["mime_registered"]
        ok, msg = pkgfile.register_mime()     # při každém startu – opraví i zastaralé přiřazení
        log(f"register_mime: {ok} {msg}")
        self.cfg["mime_registered"] = ok
        if ok and first:
            self.statusBar().showMessage(msg, 8000)

    def dragEnterEvent(self, ev):
        det = __import__("linuxstore.backends.winfile", fromlist=["x"]).detect_type if IS_WIN else pkgfile.detect_type
        if ev.mimeData().hasUrls() and any(det(u.toLocalFile())
                                           for u in ev.mimeData().urls() if u.isLocalFile()):
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        self.open_files([u.toLocalFile() for u in ev.mimeData().urls() if u.isLocalFile()])

    def _jobs_changed(self):
        n = self.runner.pending_count()
        self.b_jobs.setText(f" Úlohy ({n})" if n else " Úlohy")

    def closeEvent(self, ev):
        if self.runner.pending_count():
            if QMessageBox.question(self, APP_NAME, "Probíhají úlohy. Opravdu ukončit?") != \
                    QMessageBox.StandardButton.Yes:
                ev.ignore()
                return
        self.cfg.save()
        ev.accept()
