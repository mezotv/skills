"""9:16 safe zones for Reels / TikTok / Shorts, as fractions of the frame.

Measured from a reference Reels explainer (1080x1920 export of an Instagram reel
that draws the zones itself), then rounded:

  safe window   x 153..928 of 1080, y 212..1598 of 1920
                (14.2 % left, 14.1 % right, 11.0 % top, 16.8 % bottom)
  UI buttons    right edge x >= 926, y >= 896 (right 14 %, lower 53 %)
  description   y >= 1596 (bottom 16.8 %)
  eye line      y 655 (34.1 %), band 618..719; the wrong line was y 415 (21.6 %)
  spots         top box x 286..793 y 224..415, bottom box y 1156..1483,
                caption band x 140..920 y 980..1121 (centre 1050, 54.7 %)

Everything stays inside SAFE by default for vertical exports. Run render.py with
--safe-zones to draw these zones over the output and --still T to write one frame.
"""
from PIL import Image, ImageDraw

SAFE = {"left": 0.142, "right": 0.859, "top": 0.110, "bottom": 0.832}
RIGHT_UI = {"x": 0.857, "y": 0.467}
EYE_LINE, EYE_BAND = 0.341, (0.322, 0.374)
SPOT_TOP = (0.265, 0.117, 0.734, 0.216)
SPOT_BOTTOM = (0.265, 0.602, 0.734, 0.772)
CAPTION_BAND = (0.130, 0.510, 0.852, 0.584)


def is_vertical(w, h):
    return h > w


def rect(w, h):
    """Safe window in pixels: (x0, y0, x1, y1)."""
    return (SAFE["left"] * w, SAFE["top"] * h, SAFE["right"] * w, SAFE["bottom"] * h)


def violations(bbox, w, h, tol=1.0):
    """bbox is (x0, y0, x1, y1) in pixels; returns which sides stick out of the safe window."""
    x0, y0, x1, y1 = rect(w, h)
    out = []
    if bbox[0] < x0 - tol:
        out.append(f"left by {x0 - bbox[0]:.0f}px")
    if bbox[2] > x1 + tol:
        out.append(f"right by {bbox[2] - x1:.0f}px")
    if bbox[1] < y0 - tol:
        out.append(f"top by {y0 - bbox[1]:.0f}px")
    if bbox[3] > y1 + tol:
        out.append(f"bottom by {bbox[3] - y1:.0f}px")
    return out


def clamp_box(x, y, bw, bh, w, h):
    """Shift a bw x bh box at (x, y) the shortest way into the safe window."""
    x0, y0, x1, y1 = rect(w, h)
    x = min(max(x, x0), max(x0, x1 - bw))
    y = min(max(y, y0), max(y0, y1 - bh))
    return x, y


def _dashed(d, box, color, width, dash=14, gap=10):
    x0, y0, x1, y1 = box
    for (ax, ay, bx, by) in ((x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)):
        length = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
        if length <= 0:
            continue
        n = max(1, int(length // (dash + gap)))
        for i in range(n + 1):
            s = i * (dash + gap) / length
            e = min(1.0, s + dash / length)
            if s >= 1:
                break
            d.line((ax + (bx - ax) * s, ay + (by - ay) * s, ax + (bx - ax) * e, ay + (by - ay) * e), fill=color, width=width)


def debug_layer(w, h, path):
    """Transparent PNG: red = keep clear, green = safe window and good spots."""
    s = w / 1080
    img = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(img)
    red, line = (255, 40, 40, 90), (255, 40, 40, 255)
    x0, y0, x1, y1 = rect(w, h)
    for box in ((0, 0, x0, h), (x1, 0, w, h), (x0, 0, x1, y0), (x0, y1, x1, h)):
        d.rectangle(box, fill=red)
    d.rectangle((RIGHT_UI["x"] * w, RIGHT_UI["y"] * h, w, h), fill=(255, 40, 40, 70))
    for box in ((x0, y0, x1, y1),):
        d.rectangle(box, outline=line, width=max(2, round(4 * s)))
    green = (60, 230, 90, 255)
    _dashed(d, (x0, y0, x1, y1), green, max(2, round(4 * s)), round(16 * s), round(10 * s))
    d.rectangle((0.18 * w, EYE_BAND[0] * h, 0.82 * w, EYE_BAND[1] * h), fill=(60, 230, 90, 70))
    _dashed(d, (0.18 * w, EYE_LINE * h, 0.82 * w, EYE_LINE * h), green, max(2, round(4 * s)), round(16 * s), round(10 * s))
    for fx0, fy0, fx1, fy1 in (SPOT_TOP, SPOT_BOTTOM):
        _dashed(d, (fx0 * w, fy0 * h, fx1 * w, fy1 * h), green, max(2, round(4 * s)), round(16 * s), round(10 * s))
    d.rectangle((CAPTION_BAND[0] * w, CAPTION_BAND[1] * h, CAPTION_BAND[2] * w, CAPTION_BAND[3] * h), fill=(220, 190, 90, 70))
    img.save(path)
