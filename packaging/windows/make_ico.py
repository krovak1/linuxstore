"""Vyrobí data/linuxstore.ico ze SVG (PyQt6 + Pillow)."""
import os
import sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtGui import QGuiApplication, QImage, QPainter
from PyQt6.QtCore import Qt
from PyQt6.QtSvg import QSvgRenderer
from PIL import Image

root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
svg = os.path.join(root, "data", "linuxstore.svg")
out = os.path.join(root, "data", "linuxstore.ico")
app = QGuiApplication(sys.argv)
r = QSvgRenderer(svg)
img = QImage(256, 256, QImage.Format.Format_ARGB32)
img.fill(Qt.GlobalColor.transparent)
p = QPainter(img)
r.render(p)
p.end()
png = os.path.join(root, "data", "_icon256.png")
img.save(png)
Image.open(png).save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
os.remove(png)
print("ikona:", out)
