"""Model a vykreslování karet aplikací (mřížka i seznam) se zaškrtávátkem a tlačítkem stažení."""
from PyQt6.QtCore import Qt, QEvent, QAbstractListModel, QModelIndex, QSize, QRect, QRectF, QPointF
from PyQt6.QtGui import QPainter, QColor, QFont, QPen, QFontMetrics, QPainterPath, QPolygonF, QLinearGradient
from PyQt6.QtWidgets import QStyledItemDelegate, QStyle, QListView, QToolTip

from . import theme

ROLE = Qt.ItemDataRole.UserRole
GREEN = "#2fb67c"
ORANGE = "#f0a030"


class AppListModel(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.items = []          # [(AppEntry, alt_count)]
        self.index_by_src = {}
        self.row_by_key = {}
        self.selected = {}       # key -> AppEntry
        self.busy = set()        # klíče s běžící/čekající úlohou

    def set_items(self, items):
        self.beginResetModel()
        self.items = items
        self.index_by_src, self.row_by_key = {}, {}
        for i, (e, _) in enumerate(items):
            self.row_by_key[e.key] = i
            if e.icon:
                self.index_by_src.setdefault(e.icon, []).append(i)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return len(self.items)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        e, alts = self.items[index.row()]
        if role == ROLE:
            return (e, alts)
        if role == Qt.ItemDataRole.DisplayRole:
            return e.name
        return None

    def _touch(self, key):
        row = self.row_by_key.get(key)
        if row is not None:
            idx = self.index(row)
            self.dataChanged.emit(idx, idx)

    def icon_ready(self, src):
        for row in self.index_by_src.get(src, []):
            idx = self.index(row)
            self.dataChanged.emit(idx, idx)

    def toggle(self, e):
        if e.key in self.selected:
            del self.selected[e.key]
        else:
            self.selected[e.key] = e
        self._touch(e.key)

    def select_all(self):
        for e, _ in self.items:
            self.selected[e.key] = e
        if self.items:
            self.dataChanged.emit(self.index(0), self.index(len(self.items) - 1))

    def clear_selection(self):
        self.selected.clear()
        if self.items:
            self.dataChanged.emit(self.index(0), self.index(len(self.items) - 1))

    def set_busy(self, key, on):
        (self.busy.add if on else self.busy.discard)(key)
        self._touch(key)


class AppDelegate(QStyledItemDelegate):
    GRID = QSize(300, 120)
    LIST_H = 64
    CHK = 22
    BTN = 32

    def __init__(self, icons, backends, model, parent=None):
        super().__init__(parent)
        self.icons = icons
        self.backends = backends
        self.model = model
        self.mode = "grid"

    def sizeHint(self, option, index):
        if self.mode == "grid":
            return self.GRID
        return QSize(option.rect.width() or 800, self.LIST_H)

    # ------------------------------------------------------------ geometrie
    def geom(self, r):
        if self.mode == "grid":
            card = r.adjusted(5, 5, -5, -5)
            chk = QRect(card.left() + 14, card.bottom() - 12 - self.CHK, self.CHK, self.CHK)
            btn = QRect(card.right() - 12 - self.BTN, card.bottom() - 9 - self.BTN, self.BTN, self.BTN)
            icon = QRect(card.left() + 14, card.top() + 13, 52, 52)
        else:
            card = r.adjusted(4, 2, -4, -2)
            cy = card.center().y()
            chk = QRect(card.left() + 10, cy - self.CHK // 2, self.CHK, self.CHK)
            btn = QRect(card.right() - 10 - self.BTN, cy - self.BTN // 2, self.BTN, self.BTN)
            icon = QRect(chk.right() + 14, cy - 20, 40, 40)
        return card, chk, btn, icon

    def hit(self, rect, pos):
        _, chk, btn, _ = self.geom(rect)
        if chk.adjusted(-6, -6, 6, 6).contains(pos):
            return "check"
        if btn.adjusted(-4, -4, 4, 4).contains(pos):
            return "action"
        return None

    # ------------------------------------------------------------ kreslení
    def _badge(self, p, x, y, text, color, fm):
        w = fm.horizontalAdvance(text) + 12
        r = QRectF(x, y, w, fm.height() + 4)
        c = QColor(color)
        c.setAlpha(45 if theme.LIGHT else 55)
        p.setBrush(c)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(r, 6, 6)
        p.setPen(theme.badge_text(color))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        return w + 5

    def _checkbox(self, p, r, checked, hover):
        rf = QRectF(r).adjusted(1, 1, -1, -1)
        if checked:
            p.setBrush(QColor(theme.ACCENT))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(rf, 5, 5)
            pen = QPen(QColor("white"), 2.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            path = QPainterPath()
            path.moveTo(rf.left() + rf.width() * 0.25, rf.top() + rf.height() * 0.53)
            path.lineTo(rf.left() + rf.width() * 0.43, rf.top() + rf.height() * 0.71)
            path.lineTo(rf.left() + rf.width() * 0.76, rf.top() + rf.height() * 0.32)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        else:
            c = QColor(theme.ACCENT if hover else theme.FG2)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(c, 2))
            p.drawRoundedRect(rf.adjusted(1, 1, -1, -1), 5, 5)

    def _action(self, p, r, e, busy):
        rf = QRectF(r)
        c = rf.center()
        if busy:
            p.setBrush(QColor(theme.BG3))
            p.setPen(QPen(QColor(theme.BORDER), 1))
            p.drawEllipse(rf)
            p.setBrush(QColor(theme.FG2))
            p.setPen(Qt.PenStyle.NoPen)
            for dx in (-7, 0, 7):
                p.drawEllipse(QPointF(c.x() + dx, c.y()), 2.2, 2.2)
            return
        if e.installed and not e.update:
            col = QColor(theme.OK)
            bg = QColor(col)
            bg.setAlpha(50)
            p.setBrush(bg)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(rf)
            p.setBrush(col)
            tri = QPolygonF([QPointF(c.x() - 4, c.y() - 7), QPointF(c.x() - 4, c.y() + 7),
                             QPointF(c.x() + 7, c.y())])
            p.drawPolygon(tri)
            return
        if e.update:
            p.setBrush(QColor(theme.WARN))
        else:                                  # přechod jako tlačítka Strážce / Čističe
            g = QLinearGradient(rf.topLeft(), rf.bottomRight())
            g.setColorAt(0, QColor(theme.ACCENT))
            g.setColorAt(1, QColor(theme.ACCENT2))
            p.setBrush(g)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(rf)
        pen = QPen(QColor("white"), 2.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawLine(QPointF(c.x(), c.y() - 8), QPointF(c.x(), c.y() + 5))
        path = QPainterPath()
        path.moveTo(c.x() - 5.5, c.y())
        path.lineTo(c.x(), c.y() + 5.5)
        path.lineTo(c.x() + 5.5, c.y())
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.drawLine(QPointF(c.x() - 7, c.y() + 9), QPointF(c.x() + 7, c.y() + 9))

    def paint(self, p, option, index):
        e, alts = index.data(ROLE)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        checked = e.key in self.model.selected
        busy = e.key in self.model.busy
        b = self.backends.get(e.backend)
        bcolor = b.color if b else "#888"
        card, chk, btn, icon = self.geom(option.rect)

        if self.mode == "grid":
            p.setBrush(QColor(theme.HOVER if hover or checked else theme.BG2))
            p.setPen(QPen(QColor(theme.ACCENT if checked else theme.BORDER), 1.4 if checked else 1))
            p.drawRoundedRect(QRectF(card), 14, 14)
        elif hover or checked:
            p.setBrush(QColor(theme.HOVER))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(card), 8, 8)

        isz = icon.width()
        pm = self.icons.get(e.icon, isz) if e.icon else None
        if pm is None or pm.isNull():
            pm = self.icons.placeholder(e.name, isz, bcolor)
        p.drawPixmap(icon.x() + (isz - pm.width()) // 2, icon.y() + (isz - pm.height()) // 2, pm)

        tx = icon.right() + 14
        if self.mode == "grid":
            tw = card.right() - tx - 12
            top = card.top() + 12
        else:
            tw = card.right() - tx - 360
            top = card.top() + 9

        f = QFont(option.font)
        f.setBold(True)
        f.setPixelSize(15)
        p.setFont(f)
        fm = QFontMetrics(f)
        p.setPen(QColor(theme.FG))
        p.drawText(tx, top + fm.ascent(), fm.elidedText(e.name, Qt.TextElideMode.ElideRight, tw))
        y = top + fm.height() + 2

        f2 = QFont(option.font)
        f2.setPixelSize(12)
        p.setFont(f2)
        fm2 = QFontMetrics(f2)
        p.setPen(QColor(theme.FG2))
        summary = e.summary or ""
        if e.update or e.extra.get("ignored"):
            new = e.extra.get("new_version", "")
            old = e.extra.get("installed_version", "")
            if new and e.id != "__system__":
                summary = (f"{old} → {new}" if old else f"→ {new}") + ("  ·  " + summary if summary else "")
        if self.mode == "grid":
            words, first, i = summary.split(), "", 0
            while i < len(words):
                t = (first + " " + words[i]).strip()
                if fm2.horizontalAdvance(t) > tw and first:
                    break
                first, i = t, i + 1
            rest = " ".join(words[i:])
            lines = [fm2.elidedText(first, Qt.TextElideMode.ElideRight, tw)]
            if rest:
                lines.append(fm2.elidedText(rest, Qt.TextElideMode.ElideRight, tw))
            for ln in lines:
                p.drawText(tx, y + fm2.ascent(), ln)
                y += fm2.height()
            bx = chk.right() + 12
            by = chk.center().y() - (fm2.height() + 4) // 2
        else:
            p.drawText(tx, y + fm2.ascent(), fm2.elidedText(summary, Qt.TextElideMode.ElideRight, tw))
            bx = card.right() - 340
            by = card.center().y() - (fm2.height() + 4) // 2

        lbl = {"native": "Systém", "flatpak": "Flatpak", "snap": "Snap", "appimage": "AppImage",
               "web": "Web", "local": "Vlastní", "aur": "AUR", "winget": "winget",
               "choco": "Chocolatey", "github": "GitHub"}.get(e.backend, e.backend)
        bx += self._badge(p, bx, by, lbl, bcolor, fm2)
        if alts:
            bx += self._badge(p, bx, by, f"+{alts}", "#7f8896", fm2)
        if e.extra.get("rec_show") is not None and not e.installed and not busy:
            bx += self._badge(p, bx, by, "★ doporučeno" if self.mode == "list" else "★", "#e0a800", fm2)
        if busy:
            bx += self._badge(p, bx, by, "ve frontě", theme.ACCENT, fm2)
        elif e.update:
            bx += self._badge(p, bx, by, "aktualizace", ORANGE, fm2)
        elif e.extra.get("ignored"):
            bx += self._badge(p, bx, by, "ignorováno", "#7f8896", fm2)
        elif e.installed:
            bx += self._badge(p, bx, by, "nainstalováno", GREEN, fm2)
        if self.mode == "list":
            p.setPen(QColor(theme.FG2))
            ver = e.extra.get("installed_version") or e.version
            p.drawText(QRect(btn.left() - 130, card.top(), 115, card.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       fm2.elidedText(ver, Qt.TextElideMode.ElideRight, 115))

        self._checkbox(p, chk, checked, hover)
        self._action(p, btn, e, busy)
        p.restore()


class AppListView(QListView):
    def __init__(self, delegate):
        super().__init__()
        self.setObjectName("apps")
        self.delegate = delegate
        self.setItemDelegate(delegate)
        self.setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(24)
        self.setSelectionMode(QListView.SelectionMode.NoSelection)
        self.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
        self.set_mode("grid")

    def set_mode(self, mode):
        self.delegate.mode = mode
        if mode == "grid":
            self.setViewMode(QListView.ViewMode.IconMode)
            self.setFlow(QListView.Flow.LeftToRight)
            self.setWrapping(True)
            self.setResizeMode(QListView.ResizeMode.Adjust)
            self.setMovement(QListView.Movement.Static)
            self.setSpacing(0)
            self._fit_grid()
        else:
            self.setViewMode(QListView.ViewMode.ListMode)
            self.setFlow(QListView.Flow.TopToBottom)
            self.setWrapping(False)
            self.setGridSize(QSize())
            self.setSpacing(0)
        self.doItemsLayout()

    def _fit_grid(self):
        w = self.viewport().width() - max(12, self.verticalScrollBar().sizeHint().width()) - 8
        cols = max(1, w // 290)
        cw = max(260, (w - 2) // cols)
        AppDelegate.GRID = QSize(cw, 120)
        self.setGridSize(QSize(cw, 120))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.delegate.mode == "grid":
            self._fit_grid()

    def mouseMoveEvent(self, ev):
        super().mouseMoveEvent(ev)
        idx = self.indexAt(ev.position().toPoint())
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if idx.isValid()
                                  else Qt.CursorShape.ArrowCursor)

    def viewportEvent(self, ev):
        if ev.type() == QEvent.Type.ToolTip:
            idx = self.indexAt(ev.pos())
            if not idx.isValid():
                QToolTip.hideText()
                return True
            e, _ = idx.data(ROLE)
            over = self.delegate.hit(self.visualRect(idx), ev.pos())
            if over == "action":
                tip = ("Ve frontě…" if e.key in self.delegate.model.busy else
                       "Aktualizovat" if e.update else "Spustit" if e.installed
                       else "Stáhnout a nainstalovat")
            elif over == "check":
                tip = "Vybrat (hromadná instalace)"
            else:
                tip = f"<b>{e.name}</b><br>{e.summary}<br><i>{e.backend} · {e.origin}</i>"
            QToolTip.showText(ev.globalPos(), tip, self)
            return True
        return super().viewportEvent(ev)
