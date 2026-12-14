"""Blurred bars (Settings: side_fill = "blur"): fill the black bars around a picture with a blurred,
darkened, stretched copy of it, the way TV news does with phone video.

- Picture narrower than the screen (4:3 on a 16:9 or 16:10 TV): blurred sides.
- Picture a little wider than the screen (16:9 or 1.85:1 on a 16:10 TV): blurred top and bottom.
- Wider than WIDE_LIMIT (theatrical 2.35/2.39:1, "21:9"): plain black bars, as the film intends.

Pure maths and a filter string, no Qt or mpv, so it can be tested on its own (tests/test_barfill.py).
"""

from __future__ import annotations

# Pictures wider than this keep black bars. 1.85:1 (flat films) still fills; 2.0:1 and up don't.
WIDE_LIMIT = 1.9
# Close enough to the screen's shape that the bars would be a sliver: leave it alone.
NEAR = 0.03
MAX_H = 1080               # work size cap (the blur is cheap; the sharp picture is the cost)


def _even(x: float) -> int:
    return max(2, int(x) // 2 * 2)


def bar_fill_graph(src_h: int, aspect: float, screen: float) -> str:
    """mpv `vf` value (lavfi graph) for the blurred bars, or "" when nothing should be filled.

    src_h: the video's height in pixels; aspect: the picture's display aspect (after any forced 4:3 / 16:9);
    screen: the TV window's width / height."""
    if not (src_h > 0 and aspect > 0 and screen > 0):
        return ""
    if aspect < screen * (1 - NEAR):                  # narrower: blurred sides, picture full height
        H = _even(min(src_h, MAX_H))
        W = _even(H * screen)
        fw = _even(H * aspect)
        fg, x, y = f"scale={fw}:{H}", (W - fw) // 2, 0
    elif screen * (1 + NEAR) < aspect <= WIDE_LIMIT:  # a little wider: blurred top and bottom, full width
        fh = _even(min(src_h, MAX_H))
        W = _even(fh * aspect)
        H = _even(W / screen)
        fg, x, y = f"scale={W}:{fh}", 0, (H - fh) // 2
    else:                                             # fills the screen already, or a wide film
        return ""
    return ("lavfi=[split=2[a][b];"
            f"[a]scale=320:180,boxblur=10:2,eq=brightness=-0.10:saturation=1.15,scale={W}:{H},setsar=1[bg];"
            f"[b]{fg},setsar=1[fg];[bg][fg]overlay=x={x}:y={y}]")
