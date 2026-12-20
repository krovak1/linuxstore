"""Dialog instalace balíčků ze souborů (.rpm, .deb, .pkg.tar.zst, .flatpakref, .snap, .AppImage)."""
import os
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget,
                             QTableWidgetItem, QHeaderView, QTextBrowser, QFileDialog, QSplitter,
                             QApplication, QCheckBox)

from ..backends import pkgfile


class PackageDialog(QDialog):
    def __init__(self, paths, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Instalace balíčků ze souboru")
        self.resize(940, 600)
        self.setAcceptDrops(True)
        self.infos = []
        lay = QVBoxLayout(self)
        t = QLabel("Instalace balíčků ze souboru")
        t.setObjectName("pageTitle")
        lay.addWidget(t)
        pm = pkgfile.detect_pm() or "neznámý"
        hint = QLabel(f"Správce balíčků systému: <b>{pm}</b> · soubory můžete do okna i přetáhnout myší")
        hint.setObjectName("muted")
        lay.addWidget(hint)

        split = QSplitter(Qt.Orientation.Vertical)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["", "Název", "Verze", "Typ", "Stav", "Soubor"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.currentCellChanged.connect(lambda r, *_: self._show(r))
        self.table.itemChanged.connect(lambda *_: self._update_btn())
        split.addWidget(self.table)
        self.info = QTextBrowser()
        self.info.setOpenExternalLinks(True)
        split.addWidget(self.info)
        split.setSizes([300, 260])
        lay.addWidget(split, 1)

        h = QHBoxLayout()
        b = QPushButton("+ Přidat soubory…")
        b.clicked.connect(self._add_dialog)
        h.addWidget(b)
        b = QPushButton("Odebrat ze seznamu")
        b.clicked.connect(self._remove_selected)
        h.addWidget(b)
        self.cb_reinstall = QCheckBox("Povolit návrat ke starší verzi (downgrade)")
        self.cb_reinstall.toggled.connect(lambda: self._refill())
        h.addWidget(self.cb_reinstall)
        h.addStretch()
        b = QPushButton("Zavřít")
        b.clicked.connect(self.reject)
        h.addWidget(b)
        self.b_install = QPushButton()
        self.b_install.setObjectName("primary")
        self.b_install.setMinimumWidth(200)
        self.b_install.clicked.connect(self.accept)
        h.addWidget(self.b_install)
        lay.addLayout(h)
        self.add_paths(paths)

    # ------------------------------------------------------------
    def add_paths(self, paths):
        known = {i["path"] for i in self.infos}
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for p in paths:
                p = os.path.abspath(p)
                if p in known or not os.path.isfile(p):
                    continue
                info = pkgfile.inspect(p)
                info["installed"] = pkgfile.installed_version(info) if info["compatible"] else ""
                self.infos.append(info)
        finally:
            QApplication.restoreOverrideCursor()
        self._refill()
        if self.infos and self.table.currentRow() < 0:
            self.table.selectRow(0)

    def _status(self, i):
        if not i["compatible"]:
            return "✖ " + i["reason"], "#e05050", False
        inst = i.get("installed")
        if inst:
            c = pkgfile.vercmp(i["version"], inst) if i["version"] and inst != "nainstalováno" else 0
            if c > 0:
                return f"⟳ aktualizace z {inst}", "#f0a030", True
            if c < 0:
                return f"↓ downgrade z {inst}", "#9aa1ad", self.cb_reinstall.isChecked()
            return "⟲ přeinstalovat (stejná verze je už nainstalovaná)", "#3cc47c", True
        return "připraveno k instalaci" + (f" · {i['reason']}" if i["reason"] else ""), None, True

    def _refill(self):
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.infos))
        for r, i in enumerate(self.infos):
            text, color, default = self._status(i)
            chk = QTableWidgetItem()
            if i["compatible"]:
                chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                chk.setCheckState(Qt.CheckState.Checked if default else Qt.CheckState.Unchecked)
            else:
                chk.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.table.setItem(r, 0, chk)
            for c, v in enumerate((i["name"], i["version"], pkgfile.TYPE_LABEL.get(i["type"], "?"), text, i["file"]), 1):
                it = QTableWidgetItem(v)
                if c == 4 and color:
                    it.setForeground(QColor(color))
                self.table.setItem(r, c, it)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.blockSignals(False)
        self._update_btn()

    def _show(self, r):
        if 0 <= r < len(self.infos):
            self.info.setHtml(pkgfile.describe_html(self.infos[r]))

    def selected_infos(self):
        return [i for r, i in enumerate(self.infos)
                if self.table.item(r, 0) and self.table.item(r, 0).checkState() == Qt.CheckState.Checked]

    def _update_btn(self):
        n = len(self.selected_infos())
        self.b_install.setText(f"⬇  Instalovat ({n})")
        self.b_install.setEnabled(n > 0)

    def _add_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Vyberte balíčky", os.path.expanduser("~"), pkgfile.FILE_FILTER)
        if files:
            self.add_paths(files)

    def _remove_selected(self):
        rows = sorted({i.row() for i in self.table.selectedItems()}, reverse=True)
        for r in rows:
            del self.infos[r]
        self._refill()

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        self.add_paths([u.toLocalFile() for u in ev.mimeData().urls() if u.isLocalFile()])
