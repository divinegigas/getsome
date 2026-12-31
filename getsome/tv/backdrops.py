"""Theme backdrops other than the neon grid (brand.Theme.motif): "rain", columns of falling code (Code Rain),
and "stars", a starfield with nebula clouds (Deep Space). Drawn once into a picture by the guide and the setup
window, in the neon palette like everything else, so the theme's colour map turns them its own colours."""

from __future__ import annotations

import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QLinearGradient, QPainter, QPen, QRadialGradient

from ..brand import QColor

GLYPHS = "0123456789ABCDEFXZ<>=+*#$%&|:;"


def sky(p: QPainter, w: int, h: int) -> None:
    """A dark vertical gradient (the guide's own colours)."""
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0.0, QColor("#05010f"))
    g.setColorAt(0.3, QColor("#130533"))
    g.setColorAt(1.0, QColor("#07021a"))
    p.fillRect(QRectF(0, 0, w, h), g)


def rain(p: QPainter, w: int, h: int, strength: float = 1.0, seed: int = 42) -> None:
    """Columns of falling code: each column a trail of characters fading upwards from a bright head."""
    from . import overlays

    rnd = random.Random(seed)
    cell = max(14, int(h / 54))
    p.setFont(overlays.font("text", cell))
    cols = int(w / (cell * 0.72)) + 1
    for c in range(cols):
        x = c * cell * 0.72
        for _ in range(rnd.choice((0, 1, 1, 2))):            # 0-2 trails per column
            head = rnd.uniform(0.05, 1.15) * h
            length = rnd.randint(6, 26)
            for k in range(length):
                y = head - k * cell
                if y < -cell or y > h + cell:
                    continue
                fade = 1.0 - k / length
                if k == 0:
                    col = QColor(235, 230, 255, int(230 * strength))    # the head: near white
                else:
                    col = QColor(255, 43, 214, int(170 * fade * fade * strength))
                p.setPen(col)
                p.drawText(QPointF(x, y), rnd.choice(GLYPHS))


def stars(p: QPainter, w: int, h: int, strength: float = 1.0, seed: int = 7, nebula: bool = True) -> None:
    """Nebula clouds and a starfield, a few stars bigger with a soft glow."""
    rnd = random.Random(seed)
    if nebula:
        for cx, cy, r, c in ((0.22, 0.3, 0.45, (255, 43, 214)), (0.78, 0.62, 0.5, (0, 240, 255)),
                             (0.55, 0.15, 0.3, (123, 44, 255))):
            g = QRadialGradient(QPointF(w * cx, h * cy), max(w, h) * r)
            g.setColorAt(0.0, QColor(*c, int(52 * strength)))
            g.setColorAt(0.5, QColor(*c, int(18 * strength)))
            g.setColorAt(1.0, QColor(*c, 0))
            p.fillRect(QRectF(0, 0, w, h), g)
    p.setPen(Qt.NoPen)
    for _ in range(int(w * h / 2600)):
        x, y = rnd.random() * w, rnd.random() * h
        r = rnd.random() ** 3 * 1.8 + 0.35
        p.setBrush(QColor(255, 255, 255, int(rnd.randint(50, 230) * strength)))
        p.drawEllipse(QPointF(x, y), r, r)
    for _ in range(max(4, int(w * h / 90000))):              # a few bright ones with a glow
        x, y = rnd.random() * w, rnd.random() * h
        g = QRadialGradient(QPointF(x, y), 9)
        g.setColorAt(0.0, QColor(255, 255, 255, int(220 * strength)))
        g.setColorAt(1.0, QColor(160, 220, 255, 0))
        p.setBrush(g)
        p.drawEllipse(QPointF(x, y), 9, 9)


def planet(p: QPainter, cx: float, cy: float, r: float) -> None:
    """A ringed planet (the setup window's Deep Space backdrop has it where the sun would be)."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    halo = QRadialGradient(QPointF(cx, cy), r * 1.9)
    halo.setColorAt(0.0, QColor(255, 176, 0, 60))
    halo.setColorAt(1.0, QColor(255, 176, 0, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(halo)
    p.drawEllipse(QPointF(cx, cy), r * 1.9, r * 1.9)
    ring = QPen(QColor(0, 240, 255, 150), max(2.0, r * 0.06))
    rect = QRectF(cx - r * 1.75, cy - r * 0.42, r * 3.5, r * 0.84)
    p.setBrush(Qt.NoBrush)
    p.setPen(ring)
    p.drawArc(rect, 0, 180 * 16)                              # back half of the ring, behind the planet
    body = QLinearGradient(cx - r, cy - r, cx + r, cy + r)
    body.setColorAt(0.0, QColor("#ffd27a"))
    body.setColorAt(0.55, QColor("#ff8a2b"))
    body.setColorAt(1.0, QColor("#3a0a6e"))
    p.setPen(Qt.NoPen)
    p.setBrush(body)
    p.drawEllipse(QPointF(cx, cy), r, r)
    p.setPen(QPen(QColor(0, 0, 0, 40), max(1.0, r * 0.05)))  # a few bands
    for k in (-0.45, -0.1, 0.3):
        p.drawLine(QPointF(cx - r * (1 - k * k) ** 0.5, cy + r * k), QPointF(cx + r * (1 - k * k) ** 0.5, cy + r * k))
    p.setPen(ring)
    p.setBrush(Qt.NoBrush)
    p.drawArc(rect, 180 * 16, 180 * 16)                       # front half, over the planet
    p.restore()


def image(motif: str, w: int, h: int, strength: float = 1.0) -> QImage:
    """A full backdrop picture for a motif ("rain" or "stars") over the dark sky."""
    img = QImage(max(1, w), max(1, h), QImage.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    sky(p, w, h)
    if motif == "rain":
        rain(p, w, h, strength)
    elif motif == "stars":
        stars(p, w, h, strength)
    p.end()
    return img
