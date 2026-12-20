"""Asynchronní načítání ikon a screenshotů (lokální soubory, URL s diskovou cache, ikony motivu)."""
import os
from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal, Qt, QSize
from PyQt6.QtGui import QImage, QPixmap, QIcon, QPainter, QColor, QFont

from ..core import http_get, url_cache_path


class _Sig(QObject):
    done = pyqtSignal(str, int, QImage)


class _Job(QRunnable):
    def __init__(self, src, size, sig):
        super().__init__()
        self.src, self.size, self.sig = src, size, sig

    def run(self):
        img = QImage()
        try:
            path = self.src
            if self.src.startswith("http"):
                path = url_cache_path(self.src)
                if not os.path.exists(path):
                    data = http_get(self.src, timeout=20)
                    with open(path, "wb") as f:
                        f.write(data)
            img.load(path)
            if not img.isNull() and self.size > 0:
                if self.size < 300:
                    img = img.scaled(self.size, self.size, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
                else:
                    img = img.scaledToHeight(min(self.size, img.height()),
                                             Qt.TransformationMode.SmoothTransformation)
        except Exception:
            img = QImage()
        try:
            self.sig.done.emit(self.src, self.size, img)
        except RuntimeError:
            pass


class IconLoader(QObject):
    ready = pyqtSignal(str, int)       # src, size

    def __init__(self):
        super().__init__()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(8)
        self.cache = {}                # (src,size) -> QPixmap | None (None = chyba)
        self.pending = set()
        self.sig = _Sig()
        self.sig.done.connect(self._done)
        self._fallback = {}

    def get(self, src, size):
        """Vrátí QPixmap, nebo None (a spustí načítání)."""
        if not src:
            return None
        k = (src, size)
        if k in self.cache:
            return self.cache[k]
        if src.startswith("theme:"):
            ic = QIcon.fromTheme(src[6:])
            pm = ic.pixmap(QSize(size, size)) if not ic.isNull() else None
            self.cache[k] = pm
            return pm
        if k not in self.pending:
            self.pending.add(k)
            self.pool.start(_Job(src, size, self.sig))
        return None

    def _done(self, src, size, img):
        k = (src, size)
        self.pending.discard(k)
        self.cache[k] = QPixmap.fromImage(img) if not img.isNull() else None
        self.ready.emit(src, size)

    def placeholder(self, name, size, color):
        k = (name[:1].upper(), size, color)
        if k in self._fallback:
            return self._fallback[k]
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # dlaždice ve stylu ikon Strážce / Čističe: přechod + jemný lesk nahoře
        from PyQt6.QtGui import QLinearGradient
        base = QColor(color)
        g = QLinearGradient(0, 0, size, size)
        g.setColorAt(0, base.lighter(125))
        g.setColorAt(1, base.darker(115))
        p.setBrush(g)
        p.setPen(Qt.PenStyle.NoPen)
        r = size * 0.24
        p.drawRoundedRect(0, 0, size, size, r, r)
        gl = QLinearGradient(0, 0, 0, size * 0.55)
        gl.setColorAt(0, QColor(255, 255, 255, 70))
        gl.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(gl)
        p.drawRoundedRect(0, 0, size, int(size * 0.55), r, r)
        f = QFont()
        f.setBold(True)
        f.setPixelSize(int(size * 0.5))
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, k[0] or "?")
        p.end()
        self._fallback[k] = pm
        return pm
