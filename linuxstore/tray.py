"""Hlídač aktualizací na pozadí (jako Discover notifier): ikona v oznamovací oblasti.

Spouští se po přihlášení (`linuxstore --tray`). Pravidelně zjistí počet aktualizací ve všech
zdrojích, při nových aktualizacích ukáže upozornění a ikonu s počtem. Když nic není, ikona se schová.
Kliknutí otevře Linux Store na stránce Aktualizace.
"""
import os
import sys
import getpass
from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal, Qt, QRectF
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont, QAction
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon, QMenu
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from .core import APP_NAME, Config, log, resource_path, launch_detached

SERVER = f"linuxstore-tray-{getpass.getuser()}"


def send_to_tray(msg):
    """Pošle hlídači příkaz (recheck / quit). Vrací True, pokud běží."""
    s = QLocalSocket()
    s.connectToServer(SERVER)
    if not s.waitForConnected(300):
        return False
    s.write((msg + "\n").encode())
    s.flush()
    s.waitForBytesWritten(500)
    s.disconnectFromServer()
    return True


def start_tray():
    """Spustí hlídač na pozadí (pokud už neběží)."""
    if send_to_tray("ping"):
        return
    from .integration import launcher
    launch_detached(["sh", "-c", launcher() + " --tray"])


class Checker(QThread):
    done = pyqtSignal(int, list)

    def run(self):
        from .backends import create_backends
        cfg = Config()
        total, parts = 0, []
        for bid, b in create_backends(cfg).items():
            if bid in ("web", "appimage") or not cfg["backends"].get(bid, True):
                continue
            try:
                if not b.available():
                    continue
                if bid in ("github", "local"):          # potřebují znát katalog / nainstalované
                    b.load_catalog(lambda *_: None)
                    b.installed()
                ups = b.updates() or {}
                ign = set(cfg["ignored_updates"] or [])
                n = len([k for k in ups if f"{bid}:{k}" not in ign])
            except Exception as e:  # noqa
                log(f"tray {bid}: {e}")
                continue
            if n:
                total += n
                parts.append(f"{b.label}: {n}")
        log(f"tray: {total} aktualizací ({', '.join(parts)})")
        self.done.emit(total, parts)


class TrayWatcher(QObject):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.cfg = Config()
        self.last = 0
        self.checker = None
        ic = resource_path("data", "linuxstore.svg")
        self.base = QIcon(ic) if os.path.exists(ic) else QIcon.fromTheme("system-software-update")
        self.tray = QSystemTrayIcon(self.base)
        self.tray.setToolTip(f"{APP_NAME} – hlídám aktualizace")
        menu = QMenu()
        self.a_open = QAction("Otevřít aktualizace", self, triggered=self.open_updates)
        menu.addAction(self.a_open)
        menu.addAction(QAction("Otevřít Linux Store", self, triggered=self.open_store))
        menu.addAction(QAction("Zkontrolovat teď", self, triggered=self.check))
        menu.addSeparator()
        menu.addAction(QAction("Ukončit hlídání (do příštího přihlášení)", self, triggered=app.quit))
        self.tray.setContextMenu(menu)
        self.menu = menu
        self.tray.activated.connect(self._activated)
        self.tray.messageClicked.connect(self.open_updates)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self._reschedule()
        QTimer.singleShot(int(os.environ.get("LINUXSTORE_TRAY_DELAY", "120")) * 1000, self.check)

        QLocalServer.removeServer(SERVER)
        self.server = QLocalServer(self)
        self.server.listen(SERVER)
        self.server.newConnection.connect(self._incoming)
        if self.cfg["tray_always"]:
            self.tray.show()

    def _reschedule(self):
        h = int(self.cfg["update_interval_h"] or 0) or 6
        self.timer.start(max(1, h) * 3600 * 1000)

    def _incoming(self):
        c = self.server.nextPendingConnection()

        def read():
            for cmd in bytes(c.readAll()).decode().split():
                if cmd == "recheck":
                    QTimer.singleShot(3000, self.check)
                elif cmd == "quit":
                    self.app.quit()
        c.readyRead.connect(read)

    def _activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.open_updates()

    def _launch(self, extra=""):
        from .integration import launcher
        launch_detached(["sh", "-c", launcher() + extra])

    def open_updates(self):
        self._launch(" --updates")

    def open_store(self):
        self._launch()

    def check(self):
        if self.checker and self.checker.isRunning():
            return
        self.cfg = Config()                   # nastavení se mohlo změnit v aplikaci
        self._reschedule()
        self.checker = Checker()
        self.checker.done.connect(self._result)
        self.checker.start()

    def _badge(self, n):
        pm = self.base.pixmap(64, 64)
        if pm.isNull():
            pm = QPixmap(64, 64)
            pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(28, 28, 36, 36)
        p.setBrush(QColor("#f0a030"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(r)
        f = QFont()
        f.setBold(True)
        f.setPixelSize(22 if n < 10 else 17)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, str(n) if n < 100 else "99+")
        p.end()
        return QIcon(pm)

    def _result(self, n, parts):
        if n:
            self.tray.setIcon(self._badge(n))
            self.tray.setToolTip(f"{APP_NAME}: {n} aktualizací\n" + "\n".join(parts))
            self.a_open.setText(f"Otevřít aktualizace ({n})")
            self.tray.show()
            if n > self.last and self.cfg["notify_updates"]:
                self.tray.showMessage(APP_NAME, f"K dispozici je {n} aktualizací\n" + ", ".join(parts),
                                      QSystemTrayIcon.MessageIcon.Information, 15000)
        else:
            self.tray.setIcon(self.base)
            self.tray.setToolTip(f"{APP_NAME} – vše je aktuální")
            self.a_open.setText("Otevřít aktualizace")
            if not self.cfg["tray_always"]:
                self.tray.hide()          # jako Discover: bez aktualizací není vidět
        self.last = n


def run_tray():
    app = QApplication(sys.argv)
    app.setApplicationName("linuxstore-tray")
    app.setQuitOnLastWindowClosed(False)
    if send_to_tray("ping"):          # už běží
        return 0
    if not QSystemTrayIcon.isSystemTrayAvailable():
        log("tray: oznamovací oblast není k dispozici")
    app._watcher = TrayWatcher(app)   # drží objekt naživu
    return app.exec()
