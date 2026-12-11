"""Turn the device pictures in appstore/src/ into clean RGBA frames for the store banner.

    uv run --with pillow python tools/make_device_frames.py

In:  appstore/src/watch_frame_original.png   (Pebble Time-style watch)
     appstore/src/ereader_original.jpg       (e-reader product photo on white)
Out: appstore/src/watch_frame.png, appstore/src/ereader_frame.png
     appstore/src/frames.json                (screen rectangles etc. in frame pixels)

For each picture:
- the background is removed by a flood fill from the corners (near-white within a
  tolerance; for the e-reader also the grey floor shadow, which is low-saturation),
- the edge gets a 1px feather; the mask is eroded by 1px first so the white fringe
  of the photo does not show as a halo,
- the screen is made fully transparent so the banner can draw its own content
  behind it,
- the e-reader's wordmark on the bottom bezel is painted out with the bezel colour
  (row by row, interpolated between the bezel left and right of it, so the
  bezel's shading survives),
- the result is cropped to the device.
"""
import json
import os
from collections import deque

from PIL import Image, ImageChops, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "appstore", "src")


def flood(img, seeds, is_bg):
    """Mask (L, 255 = reached) of pixels 4-connected to the seeds that satisfy is_bg(rgba)."""
    w, h = img.size
    px = img.load()
    seen = bytearray(w * h)
    q = deque()
    for x, y in seeds:
        if is_bg(px[x, y]):
            seen[y * w + x] = 1
            q.append((x, y))
    while q:
        x, y = q.popleft()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h and not seen[ny * w + nx] and is_bg(px[nx, ny]):
                seen[ny * w + nx] = 1
                q.append((nx, ny))
    return Image.frombytes("L", (w, h), bytes(255 if v else 0 for v in seen))


def feathered_alpha(fg_mask):
    """1px erosion (kills the light fringe) + a soft 1px edge."""
    eroded = fg_mask.filter(ImageFilter.MinFilter(3))
    return eroded.filter(ImageFilter.GaussianBlur(0.8))


def corners(w, h):
    return [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]


def bbox_of(mask):
    return list(mask.getbbox())


# ---------------------------------------------------------------------------
def make_watch():
    img = Image.open(os.path.join(SRC, "watch_frame_original.png")).convert("RGBA")
    w, h = img.size

    def bg(p):  # transparent already, or white paper
        return p[3] < 128 or (p[0] > 235 and p[1] > 235 and p[2] > 235)

    outside = flood(img, corners(w, h), bg)
    screen = flood(img, [(w // 2, h // 2)], bg)
    fg = Image.eval(outside, lambda v: 255 - v)
    alpha = feathered_alpha(fg)
    # the screen hole: hard-edged and fully transparent
    hole = screen.filter(ImageFilter.MaxFilter(3))
    alpha = Image.composite(Image.new("L", (w, h), 0), alpha, hole)
    # keep the source alpha where it is lower (its own anti-aliased edges)
    img.putalpha(ImageChops.darker(alpha, img.getchannel("A")))

    box = img.getchannel("A").getbbox()
    img = img.crop(box)
    ox, oy = box[0], box[1]
    sx0, sy0, sx1, sy1 = bbox_of(screen)

    # Buttons: runs of opaque pixels a few px inside the left/right edge
    a = img.getchannel("A").load()
    cw, ch = img.size

    def runs(xa, xb):
        out, start = [], None
        for y in range(ch):
            on = any(a[x, y] > 128 for x in range(xa, xb))
            if on and start is None:
                start = y
            if not on and start is not None:
                out.append([start, y - 1])
                start = None
        return out

    right = [r for r in runs(cw - 9, cw - 4) if r[1] - r[0] > 20]
    left = [r for r in runs(3, 8) if r[1] - r[0] > 20]
    info = {
        "size": [cw, ch],
        "screen": [sx0 - ox, sy0 - oy, sx1 - ox, sy1 - oy],
        "buttons_right": right,   # top to bottom: UP, SELECT, DOWN
        "buttons_left": left,     # BACK
    }
    img.save(os.path.join(SRC, "watch_frame.png"))
    return info


# ---------------------------------------------------------------------------
# E-reader. The screen, wordmark area and crop are measured on this specific
# photo (2000x2000); see the asserts below.
EREADER_SCREEN = (567, 333, 1433, 1503)      # x0, y0, x1, y1 (exclusive), the white e-ink area
EREADER_WORDMARK = (896, 1586, 1106, 1664)   # box around the wordmark on the bottom bezel
EREADER_BOTTOM = 1750                        # first row below the device: the rest is floor shadow


def make_ereader():
    img = Image.open(os.path.join(SRC, "ereader_original.jpg")).convert("RGBA")
    w, h = img.size
    assert (w, h) == (2000, 2000), "coordinates below were measured on the 2000x2000 photo"

    def bg(p):
        r, g, b, _ = p
        lo, hi = min(r, g, b), max(r, g, b)
        # white paper, or the neutral grey floor shadow under the device
        return (hi - lo) < 16 and hi > 70

    outside = flood(img, corners(w, h), bg)
    fg = Image.eval(outside, lambda v: 255 - v)
    # The shadow right under the device picks up a green tint from it, so the
    # colour test misses a few rows there: cut everything below the device.
    fg.paste(0, (0, EREADER_BOTTOM, w, h))
    alpha = feathered_alpha(fg)

    # Paint out the wordmark: per row, interpolate between the bezel colours left and right of it
    px = img.load()
    x0, y0, x1, y1 = EREADER_WORDMARK
    for y in range(y0, y1):
        def avg(xa, xb):
            ps = [px[x, y] for x in range(xa, xb)]
            return [sum(p[i] for p in ps) / len(ps) for i in range(3)]
        cl, cr = avg(x0 - 10, x0), avg(x1, x1 + 10)
        for x in range(x0, x1):
            t = (x - x0) / (x1 - x0 - 1)
            px[x, y] = tuple(round(cl[i] + (cr[i] - cl[i]) * t) for i in range(3)) + (255,)
    # soften the seams of the patch a little
    patch = img.crop((x0 - 4, y0 - 4, x1 + 4, y1 + 4)).filter(ImageFilter.GaussianBlur(1.2))
    img.paste(patch.crop((3, 3, patch.width - 3, patch.height - 3)), (x0 - 1, y0 - 1))

    # Screen: fully transparent
    sx0, sy0, sx1, sy1 = EREADER_SCREEN
    alpha.paste(0, (sx0, sy0, sx1, sy1))
    img.putalpha(alpha)

    box = alpha.point(lambda v: 255 if v > 8 else 0).getbbox()
    img = img.crop(box)
    ox, oy = box[0], box[1]
    img.save(os.path.join(SRC, "ereader_frame.png"))
    return {"size": list(img.size), "screen": [sx0 - ox, sy0 - oy, sx1 - ox, sy1 - oy]}


def main():
    info = {"watch": make_watch(), "ereader": make_ereader()}
    with open(os.path.join(SRC, "frames.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2)
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
