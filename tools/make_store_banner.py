"""Draw the Rebble store banner (header image) for KOReader Page Turner.

    uv run --with pillow python tools/make_store_banner.py

Writes appstore/assets/banner-720x320.png (the Rebble header size) and a 2x master
appstore/assets/banner-1440x640.png.

The scene: the device frames from appstore/src/ (made by tools/make_device_frames.py,
screen rectangles in appstore/src/frames.json). Into the watch screen we draw the
app's real UI (same layout as pebble/src/c/main.c, large layout for emery
200x228); into the e-reader screen a KOReader-style page whose bottom-right
corner peels over in the pastel yellow of the icon. The DOWN button (lowest on
the right) gets small press ticks. Title, tagline and the three selling points
sit on the left, all on plain cobalt.

Everything drawn here uses the Pebble 64-colour palette (every channel in
{0, 85, 170, 255}); the device frames are photos/illustrations and keep their
own colours. The scene is drawn 4x larger than the 720x320 layout units and
downsampled, so only shape edges are blended.
"""
import json
import math
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "appstore", "assets")
SRC = os.path.join(HERE, "..", "appstore", "src")

W, H = 720, 320        # layout units = pixels of the final banner
SS = 4                 # drawing scale (2880x1280 canvas)

# Pebble palette
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
COBALT = (0, 85, 170)        # GColorCobaltBlue: background, icon cover, progress fill
OXFORD = (0, 0, 85)          # GColorOxfordBlue: backdrop shapes
DUKE = (0, 0, 170)           # GColorDukeBlue
BLUE_MOON = (0, 85, 255)     # GColorBlueMoon
CELESTE = (170, 255, 255)    # GColorCeleste: tagline
YELLOW = (255, 255, 170)     # GColorPastelYellow: turning page, accents
LIMERICK = (170, 170, 85)    # GColorLimerick: page curl shade
LIGHT = (170, 170, 170)      # GColorLightGray
DARK = (85, 85, 85)          # GColorDarkGray
GREEN = (0, 170, 0)          # GColorIslamicGreen: connection dot
CERULEAN = (0, 170, 255)     # GColorVividCerulean: the store icon's tile colour


FONT = "C:/Windows/Fonts/bahnschrift.ttf"
OUTLINE = 3.0                # outline width in layout units


def s(v):
    return round(v * SS)


def box(x0, y0, x1, y1):
    return [s(x0), s(y0), s(x1), s(y1)]


def pts(points):
    return [(x * SS, y * SS) for x, y in points]


_fonts = {}


def font(style, size):
    """Bahnschrift at a named variation ('Bold', 'SemiBold Condensed', ...); size in layout units."""
    key = (style, size)
    if key not in _fonts:
        f = ImageFont.truetype(FONT, s(size))
        f.set_variation_by_name(style)
        _fonts[key] = f
    return _fonts[key]


def text_w(txt, f):
    return f.getlength(txt) / SS


def bezier(p0, p1, p2, steps=40):
    out = []
    for i in range(steps + 1):
        t = i / steps
        out.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
                    (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]))
    return out


def arc_pts(cx, cy, r, a0, a1, steps=40):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / steps)),
             cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / steps))) for i in range(steps + 1)]


def rrect(d, b, r, fill, outline=BLACK, width=OUTLINE):
    d.rounded_rectangle(box(*b), radius=s(r), fill=fill,
                        outline=outline, width=s(width) if outline else 0)


def poly(d, p, fill, outline=BLACK, width=OUTLINE):
    d.polygon(pts(p), fill=fill)
    if outline:
        d.line(pts(p + p[:1]), fill=outline, width=s(width), joint="curve")
        for x, y in p:  # round the corners of the outline
            r = width / 2
            d.ellipse(box(x - r, y - r, x + r, y + r), fill=outline)


def stroke(d, p, colour, width, round_caps=True):
    d.line(pts(p), fill=colour, width=s(width), joint="curve")
    if round_caps:
        r = width / 2
        for x, y in (p[0], p[-1]):
            d.ellipse(box(x - r, y - r, x + r, y + r), fill=colour)


# ---------------------------------------------------------------------------
# Background
# ---------------------------------------------------------------------------
def draw_background(d):
    d.rectangle(box(0, 0, W, H), fill=COBALT)
    # Faint dotted grid behind the text: e-ink / pixel texture
    for gy in range(14, H, 18):
        for gx in range(14, 280, 18):
            d.ellipse(box(gx - 1, gy - 1, gx + 1, gy + 1), fill=BLUE_MOON)


# ---------------------------------------------------------------------------
# Left: title, tagline, selling points
# ---------------------------------------------------------------------------
def draw_text_block(d):
    x0, max_w = 26, 250
    # Largest title size where both lines fit
    size = 60
    while size > 20 and max(text_w(t, font("Bold", size)) for t in ("KOReader", "Page Turner")) > max_w:
        size -= 1
    ft = font("Bold", size)
    tag = font("SemiBold", 20)
    chip_f = font("SemiBold SemiCondensed", 15)

    line_h = size * 0.98
    tag_gap, chips_gap, chip_h = 14, 16, 24
    total = 2 * line_h + tag_gap + 20 + chips_gap + chip_h
    y = (H - total) / 2 - 2

    d.text((s(x0), s(y)), "KOReader", font=ft, fill=WHITE, anchor="lt")
    d.text((s(x0), s(y + line_h)), "Page Turner", font=ft, fill=YELLOW, anchor="lt")
    y += 2 * line_h + tag_gap
    d.text((s(x0 + 1), s(y)), "Turn pages from your wrist", font=tag, fill=CELESTE, anchor="lt")
    y += 20 + chips_gap

    x = x0
    for label in ("Wi-Fi", "No cloud", "Open source"):
        w = text_w(label, chip_f) + 20
        rrect(d, (x, y, x + w, y + chip_h), chip_h / 2, OXFORD, outline=BLACK, width=2)
        d.text((s(x + w / 2), s(y + chip_h / 2 + 0.5)), label, font=chip_f, fill=WHITE, anchor="mm")
        x += w + 8


# ---------------------------------------------------------------------------
# Device frames (made by tools/make_device_frames.py from appstore/src/*_original.*)
# ---------------------------------------------------------------------------
with open(os.path.join(SRC, "frames.json"), encoding="utf-8") as _f:
    FRAMES = json.load(_f)

# Placement: (left x, top y, scale from frame pixels to layout units)
WATCH_SCALE = 0.48
WATCH_POS = (292, -10)
READER_H = 240
READER_POS = (530, 40)


def frame_rect(name, pos, scale, rect):
    x0, y0, x1, y1 = rect
    return (pos[0] + x0 * scale, pos[1] + y0 * scale, pos[0] + x1 * scale, pos[1] + y1 * scale)


def paste_frame(img, name, pos, scale):
    f = Image.open(os.path.join(SRC, f"{name}_frame.png")).convert("RGBA")
    w, h = f.size
    f = f.resize((s(w * scale), s(h * scale)), Image.LANCZOS)
    img.alpha_composite(f, (s(pos[0]), s(pos[1])))


# ---------------------------------------------------------------------------
# Watch screen: the app's real UI
# ---------------------------------------------------------------------------
SCR_W, SCR_H = 200, 228     # emery
_ws = FRAMES["watch"]["screen"]
SX0, SY0, _sx1, _sy1 = frame_rect("watch", WATCH_POS, WATCH_SCALE, _ws)
K = (_sx1 - SX0) / SCR_W    # screen pixels -> layout units


def scr(x, y):
    return SX0 + x * K, SY0 + y * K


def draw_watch_screen(d):
    """Mirror of prv_window_load()/prv_top_update_proc() for the large layout."""
    x0, y0 = scr(0, 0)
    x1, y1 = scr(SCR_W, SCR_H)
    d.rectangle(box(x0 - 2, y0 - 2, x1 + 2, y1 + 2), fill=WHITE)   # runs under the glass edge

    inset, cw = 8, 184
    y = 4
    top_h = 20
    f_top = font("Bold Condensed", 17 * K)
    f_small = font("Condensed", 17 * K)
    f_chap = font("Bold Condensed", 23 * K)
    f_page = font("SemiBold", 44 * K)

    # Top bar: connection dot, clock, e-reader battery
    cx, cy = scr(inset + 6, y + top_h / 2)
    r = 4 * K
    d.ellipse(box(cx - r, cy - r, cx + r, cy + r), fill=GREEN)
    tx, ty = scr(inset + cw / 2, y + top_h / 2)
    d.text((s(tx), s(ty)), "9:41", font=f_top, fill=BLACK, anchor="mm")
    bat = "87%"
    bw_txt = text_w(bat, f_top) / K + 2
    bx, by = inset + cw - bw_txt - 14 - 3, y + (top_h - 8) / 2
    gx0, gy0 = scr(bx, by)
    gx1, gy1 = scr(bx + 14, by + 8)
    d.rectangle(box(gx0, gy0, gx1, gy1), outline=BLACK, width=max(1, s(K)))
    nx0, ny0 = scr(bx + 14, by + 2)
    nx1, ny1 = scr(bx + 16, by + 6)
    d.rectangle(box(nx0, ny0, nx1, ny1), fill=BLACK)
    fx0, fy0 = scr(bx + 2, by + 2)
    fx1, fy1 = scr(bx + 2 + (10 * 87) // 100, by + 6)
    d.rectangle(box(fx0, fy0, fx1, fy1), fill=BLACK)
    rx, ry = scr(inset + cw, y + top_h / 2)
    d.text((s(rx), s(ry)), bat, font=f_top, fill=BLACK, anchor="rm")
    y += top_h + 20

    # Page number (LECO 42 in the app)
    px, py = scr(inset + cw / 2, y + 20)
    d.text((s(px), s(py)), "124", font=f_page, fill=BLACK, anchor="mm")
    y += 46

    # "of 312 · 40%"
    px, py = scr(inset + cw / 2, y + 8)
    d.text((s(px), s(py)), "of 312  \u00b7  40%", font=f_small, fill=DARK, anchor="mm")
    y += 22 + 6

    # Progress bar: light grey track, cobalt fill, fully rounded
    bx0, by0 = scr(inset + 10, y)
    bx1, by1 = scr(inset + cw - 10, y + 6)
    rad = 3 * K
    d.rounded_rectangle(box(bx0, by0, bx1, by1), radius=s(rad), fill=LIGHT)
    d.rounded_rectangle(box(bx0, by0, bx0 + (bx1 - bx0) * 0.40, by1), radius=s(rad), fill=COBALT)
    y += 6 + 16

    # Chapter, two lines, Gothic 24 bold
    for i, line in enumerate(("Chapter 7:", "The Lighthouse")):
        cx, cy = scr(inset + cw / 2, y + 12 + i * 26)
        d.text((s(cx), s(cy)), line, font=f_chap, fill=BLACK, anchor="mm")
    y += 56

    cx, cy = scr(inset + cw / 2, y + 9)
    d.text((s(cx), s(cy)), "6 pages left in chapter", font=f_small, fill=DARK, anchor="mm")


def down_button():
    """Right edge and vertical centre of the watch's DOWN button (lowest on the right)."""
    y0, y1 = FRAMES["watch"]["buttons_right"][-1]
    w = FRAMES["watch"]["size"][0]
    return WATCH_POS[0] + w * WATCH_SCALE, WATCH_POS[1] + (y0 + y1) / 2 * WATCH_SCALE


def draw_press(d):
    """Press ticks at the DOWN button."""
    bx, by = down_button()
    x = bx + 3
    for ang in (-40, 0, 40):
        a = math.radians(ang)
        seg = [(x + 5 * math.cos(a), by + 5 * math.sin(a)),
               (x + 14 * math.cos(a), by + 14 * math.sin(a))]
        stroke(d, seg, BLACK, 6.5)
        stroke(d, seg, WHITE, 3)


# ---------------------------------------------------------------------------
# E-reader page with a corner peeling over
# ---------------------------------------------------------------------------
READER_SCALE = READER_H / FRAMES["ereader"]["size"][1]


def reader_screen():
    return frame_rect("ereader", READER_POS, READER_SCALE, FRAMES["ereader"]["screen"])


def reflect(p, a, b):
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)
    fx, fy = ax + t * dx, ay + t * dy
    return 2 * fx - p[0], 2 * fy - p[1]


def lerp(p, q, k):
    return (p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k)


def draw_reader_screen(d):
    sx0, sy0, sx1, sy1 = reader_screen()
    d.rectangle(box(sx0 - 2, sy0 - 2, sx1 + 2, sy1 + 2), fill=WHITE)
    sw = sx1 - sx0

    # Header, text lines, footer (KOReader style)
    fh = font("SemiBold Condensed", 10)
    d.text((s((sx0 + sx1) / 2), s(sy0 + 11)), "The Lighthouse", font=fh, fill=DARK, anchor="mm")
    lx0, lx1 = sx0 + 11, sx1 - 11
    y = sy0 + 25
    lengths = [1, 1, 1, .92, 1, .55, None, .9, 1, 1, .96, 1, 1, .7, None, .88, 1, 1, .8, 1, .6]
    for i, f in enumerate(lengths):
        if y > sy1 - 26:
            break
        if f is not None:
            indent = 8 if i in (7, 15) else 0
            d.rounded_rectangle(box(lx0 + indent, y, lx0 + (lx1 - lx0) * f, y + 3), radius=s(1.5), fill=LIGHT)
        y += 8 if f is not None else 5
    d.text((s(sx0 + 10), s(sy1 - 10)), "124 / 312", font=fh, fill=DARK, anchor="lm")

    # Corner peel: a soft roll at the bottom-right corner showing the
    # pastel-yellow back of the sheet, limerick shade inside the roll.
    c = (sx1, sy1)
    a = (sx1 - sw * 0.36, sy1)           # roll meets the bottom edge
    b = (sx1, sy1 - sw * 0.42)           # roll meets the right edge
    tip = lerp(c, reflect(c, a, b), 0.88)  # not folded quite flat: still turning
    mid = lerp(a, b, 0.5)
    # the roll line bulges towards the corner
    fold = bezier(a, lerp(mid, c, 0.28), b, 30)
    # under the peel: the next page
    d.polygon(pts(fold + [c]), fill=WHITE)
    for k in range(2):
        yy = sy1 - 10 - k * 8
        d.rounded_rectangle(box(sx1 - 22 + k * 8, yy, sx1 - 7, yy + 3), radius=s(1.5), fill=LIGHT)
    # free edges of the sheet, curving like paper
    # (the old bottom and right edges, reflected; a slight inward sag)
    e1 = bezier(a, lerp(lerp(a, tip, 0.5), c, 0.06), tip, 30)
    e2 = bezier(tip, lerp(lerp(tip, b, 0.5), c, 0.06), b, 30)
    flap = e1 + e2[1:] + list(reversed(fold))[1:]
    # soft shadow on the page next to the flap
    d.polygon(pts([(x - 3, y + 2.5) for x, y in e1 + e2[1:]] + list(reversed(fold))[1:]), fill=LIGHT)
    d.polygon(pts(flap), fill=YELLOW)
    inner = [lerp(p, tip, 0.24) for p in fold]
    d.polygon(pts(fold + list(reversed(inner))), fill=LIMERICK)
    poly(d, flap, None, outline=BLACK, width=2.5)


def render():
    img = Image.new("RGBA", (W * SS, H * SS), COBALT + (255,))
    d = ImageDraw.Draw(img)
    draw_background(d)
    draw_text_block(d)
    # e-reader: page content first, the photo frame on top
    draw_reader_screen(d)
    paste_frame(img, "ereader", READER_POS, READER_SCALE)
    d = ImageDraw.Draw(img)
    draw_watch_screen(d)
    paste_frame(img, "watch", WATCH_POS, WATCH_SCALE)
    d = ImageDraw.Draw(img)
    draw_press(d)
    return img.convert("RGB")


def main():
    os.makedirs(OUT, exist_ok=True)
    big = render()
    big.resize((W * 2, H * 2), Image.LANCZOS).save(os.path.join(OUT, "banner-1440x640.png"))
    big.resize((W, H), Image.LANCZOS).save(os.path.join(OUT, "banner-720x320.png"))


if __name__ == "__main__":
    main()
