"""Blurred bars (getsome/tv/barfill.py). Run: python3 -m pytest tests   (or: python3 tests/test_barfill.py)

The shape rules are checked as maths, then each kind of graph is run through ffmpeg on a test clip
(same lavfi syntax mpv uses inside `lavfi=[...]`) to check the output size and where the sharp picture sits."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from getsome.tv.barfill import WIDE_LIMIT, bar_fill_graph  # noqa: E402

S1610, S169 = 16 / 10, 16 / 9


def _sizes(g: str):
    """(W, H, x, y) of the frame and the sharp picture's position."""
    W, H = map(int, re.search(r"scale=(\d+):(\d+),setsar=1\[bg\]", g).groups())
    x, y = map(int, re.search(r"overlay=x=(\d+):y=(\d+)", g).groups())
    return W, H, x, y


def test_narrow_picture_gets_sides():
    g = bar_fill_graph(1080, 4 / 3, S1610)
    W, H, x, y = _sizes(g)
    assert (H, y) == (1080, 0) and abs(W / H - S1610) < 0.01 and x > 0
    # unchanged from the old sides-only filter on a 16:9 TV
    assert bar_fill_graph(480, 4 / 3, S169) == (
        "lavfi=[split=2[a][b];[a]scale=320:180,boxblur=10:2,eq=brightness=-0.10:saturation=1.15,"
        "scale=852:480,setsar=1[bg];[b]scale=640:480,setsar=1[fg];[bg][fg]overlay=x=106:y=0]")


def test_169_on_1610_tv_gets_top_and_bottom():
    g = bar_fill_graph(1080, 16 / 9, S1610)
    W, H, x, y = _sizes(g)
    assert (W, x) == (1920, 0) and H == 1200 and y == 60
    assert "[b]scale=1920:1080," in g
    # 1.85:1 flat films too
    assert bar_fill_graph(1038, 1.85, S1610)


def test_wide_films_keep_black_bars():
    for a in (2.0, 2.35, 2.39, 21 / 9):
        assert bar_fill_graph(800, a, S1610) == ""
        assert bar_fill_graph(800, a, S169) == ""
    assert WIDE_LIMIT < 2.0


def test_picture_that_already_fits_is_left_alone():
    assert bar_fill_graph(1080, 16 / 9, S169) == ""
    assert bar_fill_graph(1200, 16 / 10, S1610) == ""
    assert bar_fill_graph(0, 16 / 9, S1610) == ""


def test_169_tv_with_185_film_gets_thin_bars():
    W, H, x, y = _sizes(bar_fill_graph(1038, 1.85, S169))
    assert x == 0 and 0 < y < 40


def test_big_sources_are_capped():
    W, H, x, y = _sizes(bar_fill_graph(2160, 16 / 9, S1610))
    assert (W, H) == (1920, 1200)


def _render(graph: str, size: str, aspect: str, out: Path) -> tuple[int, int, bytes]:
    """Run the graph on a coloured clip (white picture) and return (w, h, gray8 pixels) of one frame."""
    inner = graph[len("lavfi=["):-1]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=white:s={size}:d=0.2,setdar={aspect}",
                    "-vf", inner, "-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", str(out)], check=True)
    W, H, _, _ = _sizes(graph)
    return W, H, out.read_bytes()


def test_graphs_run_in_ffmpeg():
    if not shutil.which("ffmpeg"):
        print("skip: no ffmpeg")
        return
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "f.raw"
        # 16:9 on 16:10: full-width picture, blurred (darker) top and bottom
        W, H, px = _render(bar_fill_graph(1080, 16 / 9, S1610), "1920x1080", "16/9", out)
        assert len(px) == W * H == 1920 * 1200
        mid, top = px[600 * W + 960], px[5 * W + 960]
        assert mid > 240 and top < mid          # sharp white middle, darkened blur in the bar
        # 4:3 on 16:10: sides
        W, H, px = _render(bar_fill_graph(480, 4 / 3, S1610), "640x480", "4/3", out)
        assert len(px) == W * H and px[(H // 2) * W + W // 2] > 240 and px[(H // 2) * W + 2] < 240


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
