"""Dibuja el icono de VipLive (PNG 1024×1024) con Qt."""
import sys
from PySide6.QtCore import QRectF, Qt, QPointF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath

out = sys.argv[1]
app = QGuiApplication([])
S = 1024
img = QImage(S, S, QImage.Format_ARGB32)
img.fill(Qt.transparent)
p = QPainter(img)
p.setRenderHint(QPainter.Antialiasing)
# cuadrado redondeado de macOS (margen de 100 px como los iconos del sistema)
m, r = 100, 185
path = QPainterPath()
path.addRoundedRect(QRectF(m, m, S - 2 * m, S - 2 * m), r, r)
g = QLinearGradient(QPointF(m, m), QPointF(S - m, S - m))
g.setColorAt(0, QColor("#c27bff"))
g.setColorAt(0.55, QColor("#7c3aed"))
g.setColorAt(1, QColor("#2a1a5e"))
p.fillPath(path, g)
# onda: empieza suave (a capela), crece en el centro (entra el tema) y se apaga
heights = [0.10, 0.16, 0.12, 0.22, 0.18, 0.30, 0.46, 0.62, 0.78, 0.70, 0.84, 0.66, 0.52,
           0.34, 0.24, 0.16, 0.11]
n = len(heights)
x0, x1 = 205, S - 205
bw = (x1 - x0) / n
cy = S / 2
for i, h in enumerate(heights):
    x = x0 + i * bw + bw * 0.18
    w = bw * 0.64
    hh = h * (S - 2 * m) * 0.78
    c = QColor(255, 255, 255, 235 if 5 <= i <= 12 else 170)
    p.setBrush(c)
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(x, cy - hh / 2, w, hh), w / 2, w / 2)
p.end()
img.save(out)
