"""Draw the Pebble menu icon: an open book with a page standing up mid-turn.

    uv run --with pillow python tools/make_icon.py [preview.png]

Writes pebble/resources/images/icon.png (25x25, Pebble colours) and
icon~bw.png (black/white for diorite/flint).

Each shape is rasterised at 25x25 with a hard edge (supersampled coverage,
thresholded at 50%), then gets a 1px black outline computed from its own mask.
No anti-aliasing, so the icon stays crisp on the watch.
"""
import os
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "pebble", "resources", "images")
N = 25
SS = 16  # supersampling for coverage

INK = (0, 0, 0, 255)
PAGE = (255, 255, 255, 255)
COVER = (0, 85, 170, 255)         # GColorCobaltBlue
TURN = (255, 255, 170, 255)       # GColorPastelYellow
TURN_SHADE = (170, 170, 85, 255)  # GColorLimerick: the inside of the curl
TEXT = (170, 170, 170, 255)       # GColorLightGray


def bezier(p0, p1, p2, steps=32):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        pts.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
                    (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]))
    return pts


def mask(pts):
    """Hard-edged 25x25 mask of a polygon given in 25-unit coordinates."""
    big = Image.new("L", (N * SS, N * SS), 0)
    ImageDraw.Draw(big).polygon([(x * SS, y * SS) for x, y in pts], fill=255)
    small = big.resize((N, N), Image.BOX)
    return small.point(lambda v: 255 if v >= 128 else 0)


def paint(img, m, fill, outline=True):
    px, mp = img.load(), m.load()
    for y in range(N):
        for x in range(N):
            if not mp[x, y]:
                continue
            edge = outline and any(
                not (0 <= x + dx < N and 0 <= y + dy < N) or not mp[x + dx, y + dy]
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            px[x, y] = INK if edge else fill


# Shapes in 25-unit coordinates
SPINE_TOP, SPINE_BOTTOM = (12.5, 8.2), (12.5, 19.4)
COVER_SHAPE = ([(0.2, 16.4)] + bezier((10.0, 16.9), (12.5, 17.4), (12.5, 19.6)) + bezier((12.5, 19.6), (12.5, 17.4), (15.0, 16.9))
               + [(24.8, 16.4), (24.8, 20.6), (14.0, 20.6), (12.5, 22.6), (11.0, 20.6), (0.2, 20.6)])
LEFT_PAGE = bezier((0.8, 4.8), (7.0, 4.2), SPINE_TOP) + [SPINE_BOTTOM, (7.0, 17.0), (0.8, 17.0)]
RIGHT_PAGE = bezier(SPINE_TOP, (18.0, 4.2), (24.2, 4.8)) + [(24.2, 17.0), (18.0, 17.0), SPINE_BOTTOM]
FREE_EDGE = bezier((18.8, 2.2), (20.4, 8.4), (19.6, 15.2))   # nearly straight, slight bend
TURNING = ([SPINE_TOP, (18.8, 2.2)]                           # straight top edge, rising from the spine
           + FREE_EDGE
           + [SPINE_BOTTOM])                                  # straight foot back to the spine
# Shade: a band just inside the free edge, where the sheet bends towards you
CURL = FREE_EDGE + bezier((19.6, 15.2), (18.2, 8.6), (16.6, 3.6))


def draw(bw=False):
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    paint(img, mask(COVER_SHAPE), INK if bw else COVER)
    paint(img, mask(LEFT_PAGE), PAGE)
    paint(img, mask(RIGHT_PAGE), PAGE)
    d = ImageDraw.Draw(img)
    for y in (8, 10, 12, 14):  # text on the left page, following its tilt
        d.line([(3, y - 1), (9, y)], fill=INK if bw else TEXT)
    for y in (9, 11):          # the bit of text still visible on the right page
        d.line([(21, y - 1), (22, y - 1)], fill=INK if bw else TEXT)
    paint(img, mask(TURNING), PAGE if bw else TURN)
    if not bw:
        # Shade the inside of the curl so the page reads as bent, not flat
        cm, tm, px = mask(CURL).load(), mask(TURNING).load(), img.load()
        for y in range(N):
            for x in range(N):
                if cm[x, y] and tm[x, y] and px[x, y] != INK:
                    px[x, y] = TURN_SHADE
    return img


def main():
    os.makedirs(OUT, exist_ok=True)
    color, bw = draw(False), draw(True)
    color.save(os.path.join(OUT, "icon.png"))
    bw.save(os.path.join(OUT, "icon~bw.png"))
    if len(sys.argv) > 1:
        # colour on white, on a highlight, greyed (Time 2 launcher), b/w, b/w inverted (selected row)
        grey = color.convert("LA").convert("RGBA")
        inv = Image.new("RGBA", (N, N), (0, 0, 0, 0))
        bp, ip = bw.load(), inv.load()
        for y in range(N):
            for x in range(N):
                r, g, b, a = bp[x, y]
                if a and r < 128:
                    ip[x, y] = (255, 255, 255, 255)
        tiles = [(color, "white"), (color, (70, 175, 215)), (grey, "white"), (bw, "white"), (inv, "black")]
        Z = 10
        prev = Image.new("RGBA", (len(tiles) * (N * Z + 20) + 10, N * Z + 80), (90, 90, 90, 255))
        for i, (im, bg) in enumerate(tiles):
            t = Image.new("RGBA", (N, N), bg)
            t.alpha_composite(im)
            x0 = 10 + i * (N * Z + 20)
            prev.paste(t.resize((N * Z, N * Z), Image.NEAREST), (x0, 10))
            prev.paste(t, (x0, N * Z + 25))
            prev.paste(t.resize((N * 2, N * 2), Image.NEAREST), (x0 + 35, N * Z + 25))
        prev.save(sys.argv[1])


if __name__ == "__main__":
    main()
