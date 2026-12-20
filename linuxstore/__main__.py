import os
import sys
import signal
import traceback


def _file_args(argv):
    out = []
    for a in argv:
        if a.startswith("file://"):
            from urllib.parse import unquote, urlparse
            a = unquote(urlparse(a).path)
        if not a.startswith("-") and os.path.isfile(a):
            out.append(os.path.abspath(a))
    return out


def _special_args(argv):
    """appstream://ID odkazy a přepínače, které se předávají oknu."""
    out = []
    for a in argv:
        if a.startswith(("appstream:", "appstream://")):
            out.append("appstream:" + a.split(":", 1)[1].lstrip("/"))
        elif a in ("--updates",):
            out.append(a)
    return out


def main():
    from PyQt6.QtWidgets import QApplication, QMessageBox
    from PyQt6.QtCore import QTimer
    from PyQt6.QtNetwork import QLocalServer, QLocalSocket
    from .ui import theme
    from .core import APP_NAME, VERSION, Config, log, LOG_FILE

    signal.signal(signal.SIGINT, signal.SIG_DFL)
    if "--tray" in sys.argv[1:]:                   # hlídač aktualizací na pozadí (ikona v oznamovací oblasti)
        from .tray import run_tray
        return run_tray()
    if "--check-updates" in sys.argv[1:]:          # jednorázová kontrola (bez okna)
        from .integration import check_updates_headless
        return check_updates_headless()
    files = _file_args(sys.argv[1:])
    specials = _special_args(sys.argv[1:])
    log(f"start {VERSION} argv={sys.argv[1:]} cwd={os.getcwd()} soubory={files}")
    app = QApplication(sys.argv)
    import getpass
    server_name = f"linuxstore-{getpass.getuser()}"

    def excepthook(t, v, tb):
        text = "".join(traceback.format_exception(t, v, tb))
        log("CHYBA\n" + text)
        sys.__excepthook__(t, v, tb)
        try:
            QMessageBox.critical(None, APP_NAME, f"Neočekávaná chyba:\n\n{v}\n\nPodrobnosti v {LOG_FILE}")
        except Exception:
            pass
    sys.excepthook = excepthook

    # jedna instance: soubory předáme běžícímu oknu (čekáme déle – okno může být zaneprázdněné)
    sock = QLocalSocket()
    sock.connectToServer(server_name)
    if sock.waitForConnected(1500):
        sock.write((("\n".join(files + specials) or "__show__") + "\n\x04").encode("utf-8"))
        sock.flush()
        sock.waitForBytesWritten(3000)
        sock.waitForReadyRead(5000)          # potvrzení od běžící instance
        ack = bytes(sock.readAll())
        sock.disconnectFromServer()
        log(f"předáno běžící instanci, potvrzení={ack!r}")
        if ack.startswith(b"OK"):
            return 0
        log("běžící instance neodpověděla – spouštím nové okno")

    from .ui.mainwindow import MainWindow
    app.setApplicationName("linuxstore")
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName("linuxstore")
    app.setStyle("Fusion")
    from PyQt6.QtGui import QIcon
    from .core import resource_path
    for ic in ("linuxstore.ico", "linuxstore.svg"):
        if os.path.exists(resource_path("data", ic)):
            app.setWindowIcon(QIcon(resource_path("data", ic)))
            break
    theme.apply(app, Config()["theme"])
    w = MainWindow()
    w.show()

    QLocalServer.removeServer(server_name)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(server_name):
        log(f"QLocalServer nelze spustit: {server.errorString()}")
    clients = []

    def incoming():
        while server.hasPendingConnections():
            c = server.nextPendingConnection()
            buf = bytearray()
            clients.append(c)

            def read(c=c, buf=buf):
                buf.extend(bytes(c.readAll()))
                if b"\x04" not in buf:
                    return
                c.write(b"OK")
                c.flush()
                data = buf.split(b"\x04")[0].decode("utf-8", "replace")
                items = [p for p in data.splitlines() if p and p != "__show__"]
                paths = [p for p in items if not p.startswith(("appstream:", "--"))]
                log(f"z jiné instance: {items}")
                w.showNormal()
                w.raise_()
                w.activateWindow()
                if paths:
                    QTimer.singleShot(0, lambda: w.open_files(paths, from_shell=True))
                for sp in items:
                    if sp.startswith(("appstream:", "--")):
                        QTimer.singleShot(0, lambda sp=sp: w.handle_special(sp))
            c.readyRead.connect(read)
            c.disconnected.connect(lambda c=c: (clients.remove(c) if c in clients else None, c.deleteLater()))
            if c.bytesAvailable():
                read()
    server.newConnection.connect(incoming)

    if files:
        QTimer.singleShot(300, lambda: w.open_files(files, from_shell=True))
    for sp in specials:
        QTimer.singleShot(1500, lambda sp=sp: w.handle_special(sp))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
