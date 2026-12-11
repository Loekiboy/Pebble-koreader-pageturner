"""Draw the Rebble store icons: the menu icon's open book with a page mid-turn, on a tile.

    uv run --with pillow python tools/make_store_icons.py [preview.png] [old_icons_dir]

Writes appstore/assets/icon-512.png, icon-large-144.png and icon-small-48.png.

Same identity as the watch menu icon (tools/make_icon.py): cobalt cover, white pages,
pastel-yellow turning page with a limerick curl, light-grey text, black outlines.
Fill colours come only from the Pebble 64-colour palette.

- 512 and 144 are drawn as vectors at 4x/8x and box-downsampled, so curves get smooth
  edges (edge pixels are blends of neighbouring palette colours).
- 48 is drawn pixel by pixel (only the tile's corners get alpha anti-aliasing): each shape is a hard 48x48 mask whose border pixels become
  the 1px black outline, as in make_icon.py. No colour blending.
"""
import os
import sys

from PIL import Image, ImageChops, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "appstore", "assets")

CLEAR = (0, 0, 0, 0)
INK = (0, 0, 0, 255)
PAGE = (255, 255, 255, 255)
COVER = (0, 85, 170, 255)         # GColorCobaltBlue
TURN = (255, 255, 170, 255)       # GColorPastelYellow
TURN_SHADE = (170, 170, 85, 255)  # GColorLimerick: the inside of the curl
TEXT = (170, 170, 170, 255)       # GColorLightGray
TILE = (0, 170, 255, 255)         # GColorVividCerulean
SWOOSH = (255, 255, 255, 255)


def bezier(p0, p1, p2, steps=48):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1])
            for t in (i / steps for i in range(steps + 1))]


# ---------------------------------------------------------------------------
# Geometry in a 100x100 design space (the tile). Book centred, a little larger
# than the menu icon's proportions allow, so it fills the tile.
SPINE_X = 50.0
SPINE_TOP, SPINE_BOTTOM = (SPINE_X, 33.0), (SPINE_X, 74.0)


def mirror(pts):
    return [(2 * SPINE_X - x, y) for x, y in reversed(pts)]


# Cover: a flat slab under the pages that dips to a point under the spine
COVER_SHAPE = ([(10.0, 63.0)] + bezier((40.0, 64.5), (SPINE_X, 66.0), (SPINE_X, 74.5))[0:]
               + mirror(bezier((40.0, 64.5), (SPINE_X, 66.0), (SPINE_X, 74.5)))[1:]
               + [(90.0, 63.0), (90.0, 78.0), (56.0, 78.0), (SPINE_X, 85.0), (44.0, 78.0), (10.0, 78.0)])
# Pages: the top edge sags towards the spine, the bottom edge dips to the spine
LEFT_PAGE = (bezier((13.0, 24.0), (36.0, 21.0), SPINE_TOP)
             + [SPINE_BOTTOM] + bezier(SPINE_BOTTOM, (44.0, 67.0), (13.0, 67.0))[1:])
RIGHT_PAGE = mirror(LEFT_PAGE)
# Turning page: rises from the spine to a free edge right of centre, gently bent
FREE_EDGE = bezier((72.0, 11.0), (79.0, 38.0), (74.5, 64.0))
TURNING = (bezier(SPINE_TOP, (61.0, 19.0), (72.0, 11.0))
           + FREE_EDGE[1:]
           + bezier((74.5, 64.0), (62.0, 67.0), SPINE_BOTTOM)[1:])
# At 48px a straight top edge (exactly 45 degrees) gives a clean 1px diagonal, as on the watch
TURNING_48 = [SPINE_TOP] + TURNING[len(bezier(SPINE_TOP, SPINE_TOP, SPINE_TOP)) - 1:]
# Shade: a band just inside the free edge, where the sheet bends towards you
CURL = FREE_EDGE + bezier((74.5, 64.0), (73.5, 38.0), (67.0, 14.5))[1:]
# Text lines: (x0, y0, x1, y1), following the page tilt
LEFT_TEXT = [(19.0, 33.0 + 7.5 * i, 40.0, 37.0 + 7.5 * i) for i in range(4)]
RIGHT_TEXT = [(79.5, 31.0 + 7.5 * i, 82.5, 31.0 + 7.5 * i) for i in range(3)]
# Motion swoosh above the book, from the free edge sweeping left
SWOOSH_ARC = bezier((64.0, 8.0), (46.0, 1.0), (30.0, 9.5))


def swoosh_paths():
    """The arc plus a two-armed arrowhead at its left end, aligned with the arc's tangent."""
    import math
    (x1, y1), (x0, y0) = SWOOSH_ARC[-1], SWOOSH_ARC[-4]
    ang = math.atan2(y0 - y1, x0 - x1)  # pointing back along the arc
    arms = []
    for da in (-0.75, 0.75):
        a = ang + da
        arms.append([(x1 + 6.0 * math.cos(a), y1 + 6.0 * math.sin(a)), (x1, y1)])
    return [SWOOSH_ARC] + arms


# ---------------------------------------------------------------------------
# Large icons: vector shapes with a centred black stroke, supersampled

def render_large(size, ss, swoosh=True):
    S = size * ss
    k = S / 100.0
    tr = lambda pts: [(x * k, y * k) for x, y in pts]  # noqa: E731
    stroke = max(2, round(3.0 * k))  # outline width in design units -> px

    img = Image.new("RGBA", (S, S), CLEAR)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=22 * k, fill=TILE)

    def poly_mask(pts):
        m = Image.new("L", (S, S), 0)
        ImageDraw.Draw(m).polygon(tr(pts), fill=255)
        return m

    def outline(pts):
        p = tr(pts)
        d.line(p + [p[0], p[1]], fill=INK, width=stroke, joint="curve")

    def shape(pts, fill):
        d.polygon(tr(pts), fill=fill)
        outline(pts)

    def rline(x0, y0, x1, y1, w, fill):
        d.line([(x0 * k, y0 * k), (x1 * k, y1 * k)], fill=fill, width=w)
        for x, y in ((x0, y0), (x1, y1)):
            d.ellipse([x * k - w / 2, y * k - w / 2, x * k + w / 2, y * k + w / 2], fill=fill)

    shape(COVER_SHAPE, COVER)
    shape(LEFT_PAGE, PAGE)
    shape(RIGHT_PAGE, PAGE)
    tw = max(2, round(2.6 * k))
    for line in LEFT_TEXT + RIGHT_TEXT:
        rline(*line, tw, TEXT)
    d.polygon(tr(TURNING), fill=TURN)
    img.paste(TURN_SHADE, (0, 0), ImageChops.multiply(poly_mask(CURL), poly_mask(TURNING)))
    outline(TURNING)

    if swoosh:
        sw = round(3.0 * k)
        for path in swoosh_paths():
            p = tr(path)
            d.line(p, fill=SWOOSH, width=sw, joint="curve")
            for x, y in (p[0], p[-1]):
                d.ellipse([x - sw / 2, y - sw / 2, x + sw / 2, y + sw / 2], fill=SWOOSH)

    # Box-downsample in premultiplied alpha so the tile's rounded corners blend cleanly
    return img.convert("RGBa").resize((size, size), Image.BOX).convert("RGBA")


# ---------------------------------------------------------------------------
# 48px: hard masks, 1px outlines on the pixel grid

N = 48
SS = 16
def _cols(spans):
    return [(x, y) for x0, x1, ys in spans for x in range(x0, x1 + 1) for y in ys]


# Solid 2px white arc ending in a filled arrowhead pointing left
SWOOSH_48 = _cols([(13, 13, [3]), (14, 14, [2, 3, 4]), (15, 15, [1, 2, 3, 4, 5]),   # arrowhead
                   (16, 18, [2, 3]), (19, 28, [1, 2]), (29, 30, [2, 3]), (31, 31, [3])])


def mask48(pts):
    big = Image.new("L", (N * SS, N * SS), 0)
    ImageDraw.Draw(big).polygon([(x * N / 100 * SS, y * N / 100 * SS) for x, y in pts], fill=255)
    return big.resize((N, N), Image.BOX).point(lambda v: 255 if v >= 128 else 0)


def paint48(img, m, fill, outline=True):
    px, mp = img.load(), m.load()
    for y in range(N):
        for x in range(N):
            if not mp[x, y]:
                continue
            edge = outline and any(
                not (0 <= x + dx < N and 0 <= y + dy < N) or not mp[x + dx, y + dy]
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            px[x, y] = INK if edge else fill


def render_small(swoosh=True):
    img = Image.new("RGBA", (N, N), CLEAR)
    d = ImageDraw.Draw(img)
    # Tile: rounded square, corner radius matching the large icons (22%). Its coverage is kept
    # as alpha (applied at the end) so only the corners are anti-aliased against transparency.
    cover = Image.new("L", (N * SS, N * SS), 0)
    ImageDraw.Draw(cover).rounded_rectangle([0, 0, N * SS, N * SS], radius=22 * N / 100 * SS, fill=255)
    cover = cover.resize((N, N), Image.BOX)
    img.paste(TILE, (0, 0), cover.point(lambda v: 255 if v else 0))

    paint48(img, mask48(COVER_SHAPE), COVER)
    paint48(img, mask48(LEFT_PAGE), PAGE)
    paint48(img, mask48(RIGHT_PAGE), PAGE)
    # Text: hand-placed so every line is a clean 1px stroke with an even rhythm
    for i in range(4):  # left page: one step down halfway, like the tilted lines of the big icon
        y = 16 + 4 * i
        d.line([(9, y), (13, y)], fill=TEXT)
        d.line([(14, y + 1), (19, y + 1)], fill=TEXT)
    for i in range(3):  # right page: the bit of text the turning page doesn't cover
        y = 15 + 4 * i
        d.line([(38, y), (40, y)], fill=TEXT)
    turn = mask48(TURNING_48)
    paint48(img, turn, TURN)
    cm, tm, px = mask48(CURL).load(), turn.load(), img.load()
    for y in range(N):
        for x in range(N):
            if cm[x, y] and tm[x, y] and px[x, y] != INK:
                px[x, y] = TURN_SHADE
    if swoosh:
        # 1px white arc from above the free edge, sweeping left, with a small arrowhead
        # Hand-placed: an arc above the turning page ending in an L-shaped arrowhead (down-left)
        for x, y in SWOOSH_48:
            px[x, y] = SWOOSH
    img.putalpha(ImageChops.multiply(img.getchannel("A"), cover))
    return img


# ---------------------------------------------------------------------------

def preview(path, icons, old_dir=None):
    """Old vs new on white, light grey and dark; 48 at 4x and 144 at 2x, nearest-neighbour."""
    rows = []
    old = {}
    if old_dir:
        for n, sz in (("4.png", 48), ("3.png", 144)):
            p = os.path.join(old_dir, n)
            if os.path.exists(p):
                old[sz] = Image.open(p).convert("RGBA")
    rows.append([(icons[48], 4), (icons[144], 2), (icons[48], 1), (icons[144], 1)])
    if old:
        rows.insert(0, [(old.get(48), 4), (old.get(144), 2), (old.get(48), 1), (old.get(144), 1)])
    bgs = [(255, 255, 255), (200, 200, 200), (30, 30, 30)]
    pad = 16
    cell_w = [48 * 4, 144 * 2, 48, 144]
    W = pad + len(bgs) * (sum(cell_w) + pad * len(cell_w)) + pad * len(bgs)
    H = pad + len(rows) * (288 + pad)
    sheet = Image.new("RGBA", (W, H), (120, 120, 120, 255))
    for ri, row in enumerate(rows):
        y = pad + ri * (288 + pad)
        x = pad
        for bg in bgs:
            block_w = sum(cell_w) + pad * len(cell_w)
            sheet.paste(Image.new("RGBA", (block_w, 288 + 8), bg + (255,)), (x - 8, y - 4))
            for (im, z), cw in zip(row, cell_w):
                if im is not None:
                    big = im.resize((im.width * z, im.height * z), Image.NEAREST)
                    t = Image.new("RGBA", big.size, bg + (255,))
                    t.alpha_composite(big)
                    sheet.paste(t, (x, y))
                x += cw + pad
            x += pad
    sheet.save(path)


NAMES = {512: "icon-512.png", 144: "icon-large-144.png", 48: "icon-small-48.png"}


def main():
    os.makedirs(OUT, exist_ok=True)
    icons = {512: render_large(512, 4), 144: render_large(144, 8), 48: render_small()}
    for sz, im in icons.items():
        im.save(os.path.join(OUT, NAMES[sz]))
    if len(sys.argv) > 1:
        preview(sys.argv[1], icons, sys.argv[2] if len(sys.argv) > 2 else None)


if __name__ == "__main__":
    main()
