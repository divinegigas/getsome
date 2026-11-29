"""Music visualizers: pictures that dance to the music, drawn live (all original, made in code).

Each visualizer paints into any rectangle (full screen while a song plays, the corner box while you
browse) from a Frame: 24 frequency bands, loudness, bass / mids / treble, a beat pulse and a snippet
of the waveform. The numbers come from musiclib.analyze() (made in the background the first time a
track plays); until they're ready, Feed makes up a gentle pulse so the picture never sits still.

    stars     Hyperspace    flying through a star field; the music is the throttle, beats are jumps
    nebula    Nebula Drift  gliding through glowing gas clouds in deep space
    tunnel    Neon Tunnel   racing down an endless neon tube; the bass pushes you on
    sunset    Sunset Drive  a striped sun over a speeding grid, with the music as the mountains
    bars      Chrome Bars   a spectrum analyser with falling peaks and a mirror floor
    plasma    Plasma        slow liquid colour that swells with the music
    kaleido   Kaleidoscope  spinning neon shapes in eight mirrors
    rings     Echo Rings    the waveform drawn as a ring that echoes outwards forever

Colours go through brand (XCable turns them gold and oxblood).
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field

import numpy as np
from PySide6 import QtGui
from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient, QTransform

from .. import brand
from ..brand import QColor

NAMES = (("stars", "Hyperspace"), ("nebula", "Nebula Drift"), ("tunnel", "Neon Tunnel"),
         ("sunset", "Sunset Drive"), ("bars", "Chrome Bars"), ("plasma", "Plasma"),
         ("kaleido", "Kaleidoscope"), ("rings", "Echo Rings"))
KEYS = [k for k, _n in NAMES]


def name_of(key: str) -> str:
    return dict(NAMES).get(key, "Random")


# ------------------------------------------------------------------ what the music is doing

@dataclass
class Frame:
    bands: np.ndarray = field(default_factory=lambda: np.zeros(24, np.float32))
    level: float = 0.0
    bass: float = 0.0
    mid: float = 0.0
    treble: float = 0.0
    beat: float = 0.0          # 1 on a beat, fading quickly
    energy: float = 0.0        # slow-moving loudness (speeds, sizes)
    wave: np.ndarray = field(default_factory=lambda: np.zeros(64, np.float32))
    t: float = 0.0             # seconds of animation time (runs faster when the music is busy)
    dt: float = 0.016


class Feed:
    """Turns a track's analysis and the playing position into smooth Frames."""

    def __init__(self):
        self.data = None
        self.bands = np.zeros(24, np.float32)
        self.level = 0.0
        self.energy = 0.0
        self.beat = 0.0
        self.t = 0.0
        self._last = time.monotonic()
        self._last_beat_i = -1

    def set_data(self, data) -> None:
        self.data = data
        self._last_beat_i = -1

    def frame(self, pos: float | None, playing: bool) -> Frame:
        now = time.monotonic()
        dt = max(0.001, min(0.1, now - self._last))
        self._last = now
        d = self.data
        fps = 25
        if d is not None and pos is not None and playing:
            n = len(d["level"])
            x = max(0.0, pos * fps)
            i = min(int(x), n - 1)
            j = min(i + 1, n - 1)
            a = x - int(x)
            bands = d["bands"][i] * (1 - a) + d["bands"][j] * a
            level = float(d["level"][i] * (1 - a) + d["level"][j] * a)
            wave = d["wave"][i]
            # a beat anywhere since the last frame counts (frames can be skipped)
            lo = self._last_beat_i + 1 if 0 <= self._last_beat_i < i else i
            hit = float(d["beat"][lo:i + 1].max()) if i >= lo else 0.0
            self._last_beat_i = i
        elif playing:                         # no analysis yet: a gentle made-up pulse
            tt = now
            k = np.arange(24, dtype=np.float32)
            bands = (0.32 + 0.18 * np.sin(tt * 1.7 + k * 0.45) * np.sin(tt * 0.6 + k * 0.13)
                     - k * 0.006).astype(np.float32)
            ph = (tt * 2.0) % 1.0
            level = 0.45 + 0.1 * math.sin(tt)
            hit = 0.7 if ph < dt * 2 else 0.0
            wave = (np.sin(np.linspace(0, 6 * math.pi, 64) + tt * 5) * 0.35).astype(np.float32)
        else:                                 # paused or stopped: everything settles
            bands = np.zeros(24, np.float32)
            level, hit = 0.0, 0.0
            wave = np.zeros(64, np.float32)
        up = 1 - math.exp(-dt * 30)
        down = 1 - math.exp(-dt * 7)
        rate = np.where(bands > self.bands, up, down).astype(np.float32)
        self.bands += (bands - self.bands) * rate
        self.level += (level - self.level) * (up if level > self.level else down)
        self.energy += (level - self.energy) * (1 - math.exp(-dt * 1.6))
        self.beat = max(self.beat * math.exp(-dt * 7), hit)
        speed = 0.35 + self.energy * 1.2 if playing else 0.12
        self.t += dt * speed
        b = self.bands
        return Frame(bands=b.copy(), level=self.level, bass=float(b[:5].mean()), mid=float(b[6:15].mean()),
                     treble=float(b[15:].mean()), beat=self.beat, energy=self.energy, wave=wave, t=self.t, dt=dt)


# ------------------------------------------------------------------ helpers

_HUES: dict = {}


def hue(h: float, s: float = 1.0, v: float = 1.0, a: int = 255) -> QColor:
    """A colour by hue (0..1), cached in 96 steps, through the edition's palette."""
    key = (int(h % 1.0 * 96), int(s * 8), int(v * 16))
    c = _HUES.get(key)
    if c is None:
        q = QtGui.QColor.fromHsvF(key[0] / 96, key[1] / 8, key[2] / 16)
        c = QColor(q.red(), q.green(), q.blue())
        _HUES[key] = c
    out = QColor(c)
    out.setAlpha(a)
    return out


def _lut(stops) -> np.ndarray:
    """256 colours (uint8 RGB) through the edition's palette from [(at, (r, g, b)), ...]."""
    xs = [s[0] for s in stops]
    out = np.zeros((256, 3), np.uint8)
    for ch in range(3):
        out[:, ch] = np.interp(np.linspace(0, 1, 256), xs, [s[1][ch] for s in stops]).astype(np.uint8)
    if brand.XCABLE:                       # the palette mapping can jump between hues: smooth it out
        m = np.array([brand.map_rgb(*map(int, c)) for c in out], np.float32)
        k = np.ones(17, np.float32) / 17
        m = np.stack([np.convolve(np.pad(m[:, ch], 8, mode="edge"), k, mode="valid") for ch in range(3)], axis=1)
        out = np.clip(m, 0, 255).astype(np.uint8)
    return out


def _qimage(rgb: np.ndarray) -> QImage:
    h, w, _ = rgb.shape
    buf = np.ascontiguousarray(rgb, dtype=np.uint8)
    img = QImage(buf.data, w, h, w * 3, QImage.Format_RGB888)
    return img.copy()                      # own the pixels (buf goes away)


class Visualizer:
    key = ""

    def paint(self, p: QPainter, r: QRectF, f: Frame) -> None:
        raise NotImplementedError


# ------------------------------------------------------------------ 1. Hyperspace

class Stars(Visualizer):
    key = "stars"
    N = 900

    def __init__(self):
        rng = np.random.default_rng()
        self.x = rng.uniform(-1, 1, self.N).astype(np.float32)
        self.y = rng.uniform(-1, 1, self.N).astype(np.float32)
        self.z = rng.uniform(0.05, 1, self.N).astype(np.float32)
        self.band = rng.integers(0, 24, self.N)
        self.hue = rng.uniform(0, 1, self.N)
        self.flash = 0.0

    def paint(self, p, r, f):
        p.fillRect(r, QColor(2, 0, 10))
        cx = r.center().x() + math.sin(f.t * 0.5) * r.width() * 0.06
        cy = r.center().y() + math.sin(f.t * 0.37) * r.height() * 0.07
        g = QRadialGradient(QPointF(cx, cy), r.width() * 0.6)
        g.setColorAt(0, hue(0.78 + f.bass * 0.1, 0.9, 0.25 + f.bass * 0.35, int(140 + 100 * f.beat)))
        g.setColorAt(0.5, QColor(20, 0, 40, 60))
        g.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(r, g)
        speed = 0.12 + f.energy * 0.9 + f.beat * 1.6
        dz = speed * f.dt
        self.z -= dz
        gone = self.z < 0.02
        k = int(gone.sum())
        if k:
            self.x[gone] = np.random.uniform(-1, 1, k)
            self.y[gone] = np.random.uniform(-1, 1, k)
            self.z[gone] = np.random.uniform(0.85, 1.0, k)
        scale = max(r.width(), r.height()) * 0.5
        z0 = np.minimum(self.z + dz * (3 + f.beat * 10), 1.2)
        sx, sy = cx + self.x / self.z * scale, cy + self.y / self.z * scale
        tx, ty = cx + self.x / z0 * scale, cy + self.y / z0 * scale
        bright = np.clip((1 - self.z) * 1.6, 0, 1) * (0.6 + 0.6 * f.bands[self.band])
        inside = (sx > r.left()) & (sx < r.right()) & (sy > r.top()) & (sy < r.bottom())
        p.save()
        p.setClipRect(r)
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        unit = r.height() / 1080
        buckets: dict = {}
        for i in np.nonzero(inside)[0]:
            lv = int(bright[i] * 5)
            if lv <= 0:
                continue
            wd = 1 + int((1 - self.z[i]) * 3)
            hb = int(self.hue[i] * 6)
            buckets.setdefault((lv, wd, hb), []).append(QLineF(tx[i], ty[i], sx[i], sy[i]))
        for (lv, wd, hb), lines in buckets.items():
            hu = (0.5 + hb / 6 * 0.42 + f.t * 0.02) % 1.0       # cyan .. magenta
            p.setPen(QPen(hue(hu, 0.35 + 0.1 * hb, 1.0, 50 * lv), wd * unit * 1.6, Qt.SolidLine, Qt.RoundCap))
            p.drawLines(lines)
        if f.beat > 0.6:
            self.flash = 1.0
        self.flash *= math.exp(-f.dt * 6)
        if self.flash > 0.05:
            p.fillRect(r, hue(0.85, 0.5, 1.0, int(40 * self.flash)))
        p.restore()


# ------------------------------------------------------------------ 2. Nebula Drift

def _noise(size: int, seed: int) -> np.ndarray:
    """Soft fractal clouds, 0..1, tiling."""
    rng = np.random.default_rng(seed)
    out = np.zeros((size, size), np.float32)
    amp, total = 1.0, 0.0
    for octave in range(2, 7):
        n = 2 ** octave
        grid = rng.random((n, n)).astype(np.float32)
        xs = np.linspace(0, n, size, endpoint=False)
        i0 = xs.astype(int) % n
        i1 = (i0 + 1) % n
        fr = xs - xs.astype(int)
        fr = fr * fr * (3 - 2 * fr)
        rows = grid[i0][:, i0] * (1 - fr)[None, :] + grid[i0][:, i1] * fr[None, :]
        rows2 = grid[i1][:, i0] * (1 - fr)[None, :] + grid[i1][:, i1] * fr[None, :]
        out += amp * (rows * (1 - fr)[:, None] + rows2 * fr[:, None])
        total += amp
        amp *= 0.55
    out /= total
    return (out - out.min()) / max(1e-6, out.max() - out.min())


class Nebula(Visualizer):
    key = "nebula"
    LAYERS = 6

    def __init__(self):
        self.clouds = []
        size = 256
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size - 0.5
        fade = np.clip(1 - np.sqrt(xx ** 2 + yy ** 2) * 2.1, 0, 1) ** 1.2
        for seed, (c1, c2) in enumerate((((255, 43, 214), (90, 0, 160)), ((0, 240, 255), (40, 0, 140)),
                                         ((255, 120, 60), (160, 0, 90)), ((140, 90, 255), (0, 60, 160)))):
            n = _noise(size, seed * 7 + 3)
            a = np.clip((n - 0.38) * 2.2, 0, 1) * fade
            lut = _lut(((0, c2), (1, c1)))
            rgb = lut[(n * 255).astype(np.uint8)]
            rgba = np.dstack([rgb, (a * 255).astype(np.uint8)])
            buf = np.ascontiguousarray(rgba)
            self.clouds.append(QImage(buf.data, size, size, size * 4, QImage.Format_RGBA8888).copy())
        self.depth = [i / self.LAYERS for i in range(self.LAYERS)]
        self.kind = [random.randrange(len(self.clouds)) for _ in range(self.LAYERS)]
        self.angle = [random.uniform(0, 360) for _ in range(self.LAYERS)]
        self.off = [(random.uniform(-0.3, 0.3), random.uniform(-0.3, 0.3)) for _ in range(self.LAYERS)]
        self.stars = Stars()

    def paint(self, p, r, f):
        self.stars.paint(p, r, Frame(bands=f.bands * 0.6, energy=f.energy * 0.3, beat=0, dt=f.dt, t=f.t))
        speed = 0.05 + f.energy * 0.22 + f.beat * 0.25
        p.save()
        p.setClipRect(r)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        cx, cy = r.center().x(), r.center().y()
        order = sorted(range(self.LAYERS), key=lambda i: -self.depth[i])
        for i in order:
            self.depth[i] -= speed * f.dt
            if self.depth[i] <= 0.02:
                self.depth[i] += 1.0
                self.kind[i] = random.randrange(len(self.clouds))
                self.angle[i] = random.uniform(0, 360)
                self.off[i] = (random.uniform(-0.35, 0.35), random.uniform(-0.35, 0.35))
            d = self.depth[i]
            s = max(r.width(), r.height()) * 0.55 / d
            op = min(1.0, (1 - d) * 2.2) * min(1.0, d * 3.5)
            op *= 0.55 + 0.35 * f.mid + 0.3 * f.beat
            p.setOpacity(max(0.0, min(1.0, op)))
            ox, oy = self.off[i]
            t = QTransform()
            t.translate(cx + ox * s * 0.6, cy + oy * s * 0.6)
            t.rotate(self.angle[i] + f.t * (6 if i % 2 else -6))
            p.setTransform(t)
            p.drawImage(QRectF(-s / 2, -s / 2, s, s), self.clouds[self.kind[i]])
            p.resetTransform()
        p.restore()


# ------------------------------------------------------------------ 3. Neon Tunnel

class Tunnel(Visualizer):
    key = "tunnel"
    W, H = 320, 180

    def __init__(self):
        self.lut_a = _lut(((0, (0, 0, 0)), (0.35, (60, 0, 120)), (0.7, (255, 43, 214)), (1, (255, 230, 255))))
        self.lut_b = _lut(((0, (0, 0, 0)), (0.35, (0, 40, 120)), (0.7, (0, 240, 255)), (1, (230, 255, 255))))
        self.travel = 0.0
        self.pulse = np.zeros(8, np.float32)
        self.img = None

    def paint(self, p, r, f):
        self.travel += f.dt * (0.6 + f.energy * 2.0 + f.beat * 3.0)
        cxo = math.sin(f.t * 0.7) * 0.25
        cyo = math.cos(f.t * 0.53) * 0.18
        aspect = r.width() / max(1.0, r.height())
        ys, xs = np.mgrid[0:self.H, 0:self.W].astype(np.float32)
        x = (xs / self.W - 0.5) * 2 * aspect - cxo
        y = (ys / self.H - 0.5) * 2 - cyo
        dist = np.sqrt(x * x + y * y) + 1e-3
        ang = np.arctan2(y, x) / math.pi                      # -1..1
        v = 1.0 / dist + self.travel
        u = ang * 4 + f.t * 0.3 + 0.4 / dist * math.sin(f.t * 0.2)
        fu = np.abs(((u * 2) % 1.0) - 0.5) * 2               # 0 on a line
        fv = np.abs(((v * 1.2) % 1.0) - 0.5) * 2
        lines_u = np.clip(1 - fu * 7, 0, 1) ** 2
        lines_v = np.clip(1 - fv * 6, 0, 1) ** 2
        # rings flash with the band they belong to
        band = (np.floor(v * 1.2).astype(int) % 24)
        lines_v = lines_v * (0.45 + 1.2 * f.bands[band])
        fog = np.clip(dist * 1.3, 0, 1) ** 0.9
        a = np.clip((lines_u * (0.55 + f.treble) + 0.08) * fog, 0, 1)
        b = np.clip((lines_v + 0.05 * f.bass) * fog, 0, 1)
        rgb = (self.lut_a[(a * 255).astype(np.uint8)].astype(np.uint16)
               + self.lut_b[(b * 255).astype(np.uint8)].astype(np.uint16))
        glow = np.clip(1 - dist * 2.5, 0, 1)[..., None] * (40 + 120 * f.beat)
        rgb = np.clip(rgb + glow, 0, 255).astype(np.uint8)
        self.img = _qimage(rgb)
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(r, self.img)
        p.restore()


# ------------------------------------------------------------------ 4. Sunset Drive

class Sunset(Visualizer):
    key = "sunset"

    def __init__(self):
        self.scroll = 0.0
        rng = random.Random(42)
        self.sky = [(rng.random(), rng.random() * 0.55, rng.random()) for _ in range(120)]

    def paint(self, p, r, f):
        x0, y0, w, h = r.left(), r.top(), r.width(), r.height()
        hz = y0 + h * 0.6
        g = QLinearGradient(0, y0, 0, hz)
        g.setColorAt(0, QColor(8, 0, 30))
        g.setColorAt(0.65, QColor(60, 0, 80))
        g.setColorAt(1, QColor(150, 20, 110))
        p.fillRect(QRectF(x0, y0, w, hz - y0), g)
        p.save()
        p.setClipRect(r)
        for sx, sy, tw in self.sky:
            a = int(90 + 120 * (0.5 + 0.5 * math.sin(f.t * 3 + tw * 20)))
            p.fillRect(QRectF(x0 + sx * w, y0 + sy * h, 2.2 * h / 1080, 2.2 * h / 1080), QColor(255, 255, 255, a))
        # the sun: stripes cut into its lower half open with the bass
        rad = h * (0.23 + 0.03 * f.bass + 0.02 * f.beat)
        cx, cy = x0 + w / 2, hz - rad * 0.35
        sun = QPainterPath()
        sun.addEllipse(QPointF(cx, cy), rad, rad)
        cut = QPainterPath()
        top = cy - rad * 0.2
        for i in range(6):
            gap = (5 + i * 4) * h / 1080 * (0.8 + f.bass * 1.4)
            yy = top + (hz - top) * i / 6
            cut.addRect(QRectF(cx - rad, yy, rad * 2, gap))
        sun = sun.subtracted(cut)
        sg = QLinearGradient(0, cy - rad, 0, cy + rad)
        sg.setColorAt(0, QColor(255, 230, 0))
        sg.setColorAt(0.55, QColor(255, 90, 120))
        sg.setColorAt(1, QColor(255, 43, 214))
        glow = QRadialGradient(QPointF(cx, cy), rad * 1.8)
        glow.setColorAt(0.5, QColor(255, 60, 160, int(90 + 120 * f.beat)))
        glow.setColorAt(1, QColor(255, 60, 160, 0))
        p.fillRect(QRectF(x0, y0, w, hz - y0), glow)
        p.fillPath(sun, sg)
        # mountains: the spectrum, mirrored from the middle
        bands = f.bands
        pts = [QPointF(x0, hz)]
        n = 48
        for i in range(n + 1):
            k = abs(i - n / 2) / (n / 2)
            bi = min(23, int(k * 23.99))
            hgt = (0.03 + 0.32 * bands[bi] * (0.4 + 0.6 * k)) * h * 0.55
            pts.append(QPointF(x0 + w * i / n, hz - hgt))
        pts.append(QPointF(x0 + w, hz))
        mount = QPolygonF(pts)
        mg = QLinearGradient(0, hz - h * 0.2, 0, hz)
        mg.setColorAt(0, QColor(40, 0, 70))
        mg.setColorAt(1, QColor(10, 0, 30))
        p.setBrush(mg)
        p.setPen(QPen(QColor(0, 240, 255, 200), 2 * h / 1080))
        p.drawPolygon(mount)
        # the floor grid rushing towards you
        p.fillRect(QRectF(x0, hz, w, y0 + h - hz), QColor(10, 0, 26))
        self.scroll = (self.scroll + f.dt * (0.4 + f.energy * 1.8 + f.beat * 1.5)) % 1.0
        pen = QPen(QColor(255, 43, 214, int(150 + 100 * f.beat)), 2 * h / 1080)
        p.setPen(pen)
        fh = y0 + h - hz
        lines = []
        for i in range(14):
            z = (i + 1 - self.scroll) / 14
            yy = hz + fh * (z ** 2.4)
            lines.append(QLineF(x0, yy, x0 + w, yy))
        for i in range(-16, 17):
            lines.append(QLineF(cx + i * w * 0.012, hz, cx + i * w * 0.16, y0 + h))
        p.drawLines(lines)
        hl = QLinearGradient(0, hz - 2, 0, hz + fh * 0.3)
        hl.setColorAt(0, QColor(255, 120, 220, 160))
        hl.setColorAt(1, QColor(255, 120, 220, 0))
        p.fillRect(QRectF(x0, hz, w, fh * 0.3), hl)
        p.restore()


# ------------------------------------------------------------------ 5. Chrome Bars

class Bars(Visualizer):
    key = "bars"

    def __init__(self):
        self.peaks = np.zeros(24, np.float32)
        self.vel = np.zeros(24, np.float32)

    def paint(self, p, r, f):
        x0, y0, w, h = r.left(), r.top(), r.width(), r.height()
        bg = QLinearGradient(0, y0, 0, y0 + h)
        bg.setColorAt(0, QColor(6, 0, 24))
        bg.setColorAt(1, QColor(20, 0, 44))
        p.fillRect(r, bg)
        p.save()
        p.setClipRect(r)
        unit = h / 1080
        p.setPen(QPen(QColor(0, 240, 255, 26), 1))
        for i in range(1, 12):
            yy = y0 + h * 0.72 * i / 12
            p.drawLine(QPointF(x0, yy), QPointF(x0 + w, yy))
        base = y0 + h * 0.72
        n = 24
        gap = w * 0.008
        bw = (w * 0.86 - gap * (n - 1)) / n
        left = x0 + w * 0.07
        hmax = h * 0.62
        b = f.bands
        hit = b > self.peaks
        self.peaks = np.where(hit, b, self.peaks - self.vel * f.dt)
        self.vel = np.where(hit, 0.0, self.vel + 1.6 * f.dt)
        self.peaks = np.maximum(self.peaks, 0)
        grad = QLinearGradient(0, base - hmax, 0, base)
        grad.setColorAt(0, QColor(255, 255, 255))
        grad.setColorAt(0.12, QColor(255, 43, 214))
        grad.setColorAt(0.6, QColor(150, 40, 255))
        grad.setColorAt(1, QColor(0, 240, 255))
        for i in range(n):
            x = left + i * (bw + gap)
            bh = max(3 * unit, hmax * float(b[i]) * (1 + 0.15 * f.beat))
            rect = QRectF(x, base - bh, bw, bh)
            p.fillRect(rect, grad)
            p.fillRect(QRectF(x, base - bh, bw * 0.18, bh), QColor(255, 255, 255, 60))     # chrome edge
            ph = hmax * float(self.peaks[i])
            p.fillRect(QRectF(x, base - ph - 8 * unit, bw, 5 * unit), QColor(255, 230, 0))
            # the mirror floor
            p.setOpacity(0.28)
            p.fillRect(QRectF(x, base + 4 * unit, bw, bh * 0.45), grad)
            p.setOpacity(1)
        fl = QLinearGradient(0, base, 0, y0 + h)
        fl.setColorAt(0, QColor(6, 0, 24, 60))
        fl.setColorAt(1, QColor(6, 0, 24, 255))
        p.fillRect(QRectF(x0, base, w, y0 + h - base), fl)
        p.fillRect(QRectF(x0, base, w, 2 * unit), QColor(0, 240, 255, 160))
        p.restore()


# ------------------------------------------------------------------ 6. Plasma

class Plasma(Visualizer):
    key = "plasma"
    W, H = 192, 108

    def __init__(self):
        ys, xs = np.mgrid[0:self.H, 0:self.W].astype(np.float32)
        self.x, self.y = xs / self.W * 8, ys / self.H * 4.5
        self.luts = [_lut(((0, (20, 0, 60)), (0.25, (255, 43, 214)), (0.5, (255, 230, 0)), (0.75, (0, 240, 255)),
                           (1, (20, 0, 60)))),
                     _lut(((0, (0, 10, 60)), (0.3, (0, 240, 255)), (0.55, (140, 60, 255)), (0.8, (255, 43, 214)),
                           (1, (0, 10, 60))))]
        self.phase = 0.0
        self.which = 0
        self.mix = 0.0

    def paint(self, p, r, f):
        t = f.t * 2.2
        x, y = self.x, self.y
        v = (np.sin(x + t) + np.sin((y + t) * 0.7) + np.sin((x + y + t * 1.3) * 0.5)
             + np.sin(np.sqrt((x - 4 + 2 * math.sin(t * 0.3)) ** 2 + (y - 2.2 + 1.5 * math.cos(t * 0.4)) ** 2) * (1.2 + f.bass)))
        self.phase = (self.phase + f.dt * (0.05 + 0.25 * f.energy) + f.beat * 0.02) % 1.0
        idx = (((v + 4) / 8 * 1.5 + self.phase) % 1.0 * 255).astype(np.uint8)
        if f.beat > 0.8 and self.mix <= 0:
            self.which, self.mix = 1 - self.which, 1.0
        self.mix = max(0.0, self.mix - f.dt * 0.4)
        a = self.luts[self.which][idx].astype(np.float32)
        if self.mix > 0:
            a = a * (1 - self.mix) + self.luts[1 - self.which][idx].astype(np.float32) * self.mix
        a *= 0.55 + 0.45 * min(1.0, f.level * 1.2 + 0.2)
        img = _qimage(np.clip(a, 0, 255).astype(np.uint8))
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(r, img)
        p.restore()


# ------------------------------------------------------------------ 7. Kaleidoscope

class Kaleido(Visualizer):
    key = "kaleido"

    def paint(self, p, r, f):
        p.fillRect(r, QColor(4, 0, 14))
        p.save()
        p.setClipRect(r)
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        cx, cy = r.center().x(), r.center().y()
        R = min(r.width(), r.height()) * 0.5
        unit = r.height() / 1080
        for layer in range(7):
            sides = 3 + layer % 4
            bi = layer * 3 + 1
            amp = float(f.bands[min(23, bi)])
            dist = R * (0.18 + layer * 0.11) * (0.7 + 0.6 * f.energy)
            size = R * (0.06 + 0.16 * amp + 0.05 * f.beat)
            rot = f.t * (40 + layer * 12) * (1 if layer % 2 else -1)
            col = hue((0.55 + layer * 0.06 + f.t * 0.03) % 1.0, 0.85, 1.0, int(70 + 150 * amp))
            pen = QPen(col, (2.5 + 4 * amp) * unit)
            p.setPen(pen)
            p.setBrush(hue((0.85 + layer * 0.05) % 1.0, 0.9, 0.6, int(25 + 60 * amp)))
            for m in range(8):
                a = math.radians(m * 45 + f.t * 15)
                mirror = -1 if m % 2 else 1
                px, py = cx + math.cos(a) * dist, cy + math.sin(a) * dist
                pts = [QPointF(px + math.cos(math.radians(rot * mirror + k * 360 / sides) + a) * size,
                               py + math.sin(math.radians(rot * mirror + k * 360 / sides) + a) * size)
                       for k in range(sides)]
                p.drawPolygon(QPolygonF(pts))
        g = QRadialGradient(QPointF(cx, cy), R * (0.25 + 0.3 * f.bass))
        g.setColorAt(0, hue(0.9, 0.4, 1.0, int(90 + 140 * f.beat)))
        g.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(r, g)
        p.restore()


# ------------------------------------------------------------------ 8. Echo Rings

class Rings(Visualizer):
    key = "rings"
    W, H = 640, 360

    def __init__(self):
        self.buf = QImage(self.W, self.H, QImage.Format_RGB32)
        self.buf.fill(QColor(0, 0, 0))
        self.spin = 0.0

    def paint(self, p, r, f):
        new = QImage(self.W, self.H, QImage.Format_RGB32)
        new.fill(QColor(0, 0, 0))
        q = QPainter(new)
        q.setRenderHint(QPainter.Antialiasing)
        q.setRenderHint(QPainter.SmoothPixmapTransform)
        # last frame, a little bigger and turned: everything drifts outwards and fades
        self.spin = 0.4 + 0.8 * f.mid + 1.5 * f.beat
        zoom = 1.018 + 0.03 * f.bass + 0.04 * f.beat
        t = QTransform()
        t.translate(self.W / 2, self.H / 2)
        t.rotate(self.spin * (1 if math.sin(f.t * 0.25) > 0 else -1))
        t.scale(zoom, zoom)
        t.translate(-self.W / 2, -self.H / 2)
        q.setTransform(t)
        q.setOpacity(0.9)
        q.drawImage(0, 0, self.buf)
        q.resetTransform()
        q.setOpacity(1)
        # the waveform as a ring
        wave = f.wave
        n = len(wave)
        cx, cy = self.W / 2 + math.sin(f.t * 0.9) * 30, self.H / 2 + math.cos(f.t * 0.7) * 18
        rad = self.H * (0.16 + 0.08 * f.level)
        pts = []
        for i in range(n + 1):
            a = i / n * 2 * math.pi
            rr = rad * (1 + 0.45 * float(wave[i % n]))
            pts.append(QPointF(cx + math.cos(a) * rr, cy + math.sin(a) * rr))
        q.setPen(QPen(hue((f.t * 0.05) % 1.0, 0.8, 1.0), 2.2 + 3 * f.beat))
        q.setBrush(Qt.NoBrush)
        q.drawPolyline(QPolygonF(pts))
        # and a scope line across
        line = [QPointF(self.W * i / (n - 1), self.H / 2 + float(wave[i]) * self.H * 0.12) for i in range(n)]
        q.setPen(QPen(hue((f.t * 0.05 + 0.5) % 1.0, 0.7, 1.0, 160), 1.5))
        q.drawPolyline(QPolygonF(line))
        q.end()
        self.buf = new
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(r, self.buf)
        p.restore()


CLASSES = {c.key: c for c in (Stars, Nebula, Tunnel, Sunset, Bars, Plasma, Kaleido, Rings)}


class Player:
    """The visualizer on screen, switching with a quick cross-fade; "random" changes now and then."""

    FADE_S = 0.9

    def __init__(self, choice: str = "random"):
        self.choice = choice if choice in CLASSES or choice == "random" else "random"
        self._made: dict = {}
        self.cur = self.choice if self.choice != "random" else random.choice(KEYS)
        self.prev: str | None = None
        self.changed = 0.0
        self.label_at = 0.0           # when the name was last shown

    def _get(self, key: str) -> Visualizer:
        v = self._made.get(key)
        if v is None:
            v = self._made[key] = CLASSES[key]()
        return v

    def switch(self, key: str, show_name: bool = True) -> None:
        if key == self.cur:
            return
        self.prev, self.cur = self.cur, key
        self.changed = time.monotonic()
        if show_name:
            self.label_at = self.changed

    def step(self, d: int) -> str:
        """▲▼: the next / previous visualizer (Random is one of the choices)."""
        order = KEYS + ["random"]
        i = order.index(self.choice) if self.choice in order else len(order) - 1
        self.choice = order[(i + d) % len(order)]
        self.switch(self.choice if self.choice != "random" else random.choice([k for k in KEYS if k != self.cur]))
        self.label_at = time.monotonic()
        return self.choice

    def shuffle(self) -> None:
        """A new track (or a minute passed) on Random: another one."""
        if self.choice == "random":
            self.switch(random.choice([k for k in KEYS if k != self.cur]), show_name=True)

    def paint(self, p: QPainter, r: QRectF, f: Frame) -> None:
        a = (time.monotonic() - self.changed) / self.FADE_S
        if self.prev and a < 1:                  # through black: out of the old one, into the new one
            self._get(self.prev if a < 0.5 else self.cur).paint(p, r, f)
            p.fillRect(r, QColor(0, 0, 0, int(255 * max(0.0, min(1.0, 1 - abs(a - 0.5) * 2)))))
        else:
            self.prev = None
            self._get(self.cur).paint(p, r, f)

    def name(self) -> str:
        n = name_of(self.cur)
        return f"{n}  (random)" if self.choice == "random" else n
