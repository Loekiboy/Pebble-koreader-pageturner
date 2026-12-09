"""Generate the Pebble App Store assets for KOReader Page Turner.

    python3 tools/make_appstore_assets.py

Writes to appstore/assets/:
  icon-large-144.png     store large icon
  icon-small-48.png      store small icon
  icon-512.png           master icon (for future use)
  banner-720x320.png     appstore marketing banner

The banner uses appstore/screenshots/emery.png when it exists. Run this
script after the screenshots have been made.
"""
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "appstore", "assets")
SHOTS = os.path.join(ROOT, "appstore", "screenshots")

# Same palette as tools/make_icon.py
INK = (0, 0, 0, 255)
PAGE = (255, 255, 255, 255)
COVER = (0, 85, 170, 255)
TURN = (255, 255, 170, 255)
TURN_SHADE = (170, 170, 85, 255)
TEXT = (170, 170, 170, 255)

SS = 8  # supersampling factor for smooth edges

FONT_BOLD = "/usr/share/fonts/liberation-sans-fonts/LiberationSans-Bold.ttf"
FONT_REGULAR = "/usr/share/fonts/liberation-sans-fonts/LiberationSans-Regular.ttf"


def bezier(p0, p1, p2, steps=64):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        pts.append((
            (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
            (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1],
        ))
    return pts


# Shapes in 25-unit coordinates, copied from tools/make_icon.py
SPINE_TOP, SPINE_BOTTOM = (12.5, 8.2), (12.5, 19.4)
COVER_SHAPE = (
    [(0.2, 16.4)]
    + bezier((10.0, 16.9), (12.5, 17.4), (12.5, 19.6))
    + bezier((12.5, 19.6), (12.5, 17.4), (15.0, 16.9))
    + [(24.8, 16.4), (24.8, 20.6), (14.0, 20.6), (12.5, 22.6), (11.0, 20.6), (0.2, 20.6)]
)
LEFT_PAGE = bezier((0.8, 4.8), (7.0, 4.2), SPINE_TOP) + [SPINE_BOTTOM, (7.0, 17.0), (0.8, 17.0)]
RIGHT_PAGE = bezier(SPINE_TOP, (18.0, 4.2), (24.2, 4.8)) + [(24.2, 17.0), (18.0, 17.0), SPINE_BOTTOM]
FREE_EDGE = bezier((18.8, 2.2), (20.4, 8.4), (19.6, 15.2))
TURNING = [SPINE_TOP, (18.8, 2.2)] + FREE_EDGE + [SPINE_BOTTOM]
CURL = FREE_EDGE + bezier((19.6, 15.2), (18.2, 8.6), (16.6, 3.6))


def make_mask(size, points, ox=0.0, oy=0.0, scale=1.0):
    """Hard mask of a polygon in 25-unit coordinates, at `size` pixels."""
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.polygon(
        [((x + ox) * scale, (y + oy) * scale) for x, y in points],
        fill=255,
    )
    return mask


def paste_shape(base, mask, fill, outline_width):
    """Paste `fill`, then draw a dark outline of `outline_width` pixels."""
    if outline_width > 0:
        inner = mask.filter(ImageFilter.MinFilter(_odd(outline_width)))
        edge = Image.new("L", mask.size, 0)
        edge.paste(mask)
        edge.paste(0, (0, 0), inner)
        base.paste(INK, (0, 0), edge)
    base.paste(fill, (0, 0), mask)


def _odd(n):
    n = max(1, int(round(n)))
    return n if n % 2 else n + 1


def draw_icon(size):
    """Square app icon: rounded navy background with the page-turner book."""
    ss = 2 if size >= 256 else 8  # the large master does not need heavy supersampling
    S = size * ss
    icon = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # Rounded dark background with a subtle vertical gradient.
    bg = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bg_mask = Image.new("L", (S, S), 0)
    radius = int(S * 0.20)
    ImageDraw.Draw(bg_mask).rounded_rectangle((0, 0, S - 1, S - 1), radius=radius, fill=255)
    top, bottom = (13, 37, 61), (24, 78, 116)
    column = Image.new("RGBA", (1, S))
    for y in range(S):
        t = y / max(1, S - 1)
        column.putpixel(
            (0, y),
            (
                int(top[0] + (bottom[0] - top[0]) * t),
                int(top[1] + (bottom[1] - top[1]) * t),
                int(top[2] + (bottom[2] - top[2]) * t),
                255,
            ),
        )
    bg.paste(column.resize((S, S), Image.NEAREST), (0, 0), bg_mask)
    icon.alpha_composite(bg)

    # Book, fitted in the middle with a margin.
    unit = S / 25.0 * 0.82
    ox = (S - unit * 25) / 2 / unit
    oy = ox
    ow = max(1, int(round(unit * 1.05)))

    def m(points):
        return make_mask(S, points, ox, oy, unit)

    paste_shape(icon, m(COVER_SHAPE), COVER, ow)
    paste_shape(icon, m(LEFT_PAGE), PAGE, ow)
    paste_shape(icon, m(RIGHT_PAGE), PAGE, ow)

    draw = ImageDraw.Draw(icon)
    line_w = max(1, int(round(unit * 0.45)))
    for y in (8, 10, 12, 14):
        draw.line(
            [((3 + ox) * unit, (y - 1 + oy) * unit), ((9 + ox) * unit, (y + oy) * unit)],
            fill=TEXT,
            width=line_w,
        )
    for y in (9, 11):
        draw.line(
            [((21 + ox) * unit, (y - 1 + oy) * unit), ((22 + ox) * unit, (y - 1 + oy) * unit)],
            fill=TEXT,
            width=line_w,
        )

    turn_mask = m(TURNING)
    paste_shape(icon, turn_mask, TURN, ow)

    curl_mask, turn_copy = m(CURL), turn_mask.copy()
    shade = Image.new("L", (S, S), 0)
    shade.paste(curl_mask)
    shade.paste(0, (0, 0), turn_copy)
    icon.paste(TURN_SHADE, (0, 0), shade)

    return icon.resize((size, size), Image.LANCZOS)


def draw_banner():
    W, H = 720, 320
    banner = Image.new("RGBA", (W, H), (11, 27, 43, 255))
    draw = ImageDraw.Draw(banner)

    # Subtle diagonal bands.
    for x in range(-H, W, 120):
        draw.polygon([(x, H), (x + 60, H), (x + 60 + H, 0), (x + H, 0)], fill=(16, 38, 58, 255))

    # Accent line at the bottom.
    draw.rectangle([(0, H - 6), (W, H)], fill=(35, 126, 190, 255))

    icon = draw_icon(132)
    banner.alpha_composite(icon, (40, 90))

    title_font = ImageFont.truetype(FONT_BOLD, 42)
    subtitle_font = ImageFont.truetype(FONT_REGULAR, 19)
    small_font = ImageFont.truetype(FONT_BOLD, 15)

    draw.text((190, 70), "KOReader", font=title_font, fill=(255, 255, 255, 255))
    draw.text((190, 116), "Page Turner", font=title_font, fill=(255, 255, 255, 255))
    draw.text((192, 176), "Turn pages from your wrist", font=subtitle_font, fill=(180, 214, 238, 255))

    # Small feature labels on one row.
    x = 192
    for label, color in (("Wi-Fi", (94, 190, 130, 255)), ("No cloud", (255, 190, 80, 255)), ("Open source", (120, 180, 235, 255))):
        bbox = draw.textbbox((0, 0), label, font=small_font)
        tw = bbox[2] - bbox[0]
        draw.rounded_rectangle((x, 220, x + tw + 20, 246), radius=13, fill=(25, 54, 80, 255))
        draw.text((x + 10, 225), label, font=small_font, fill=color)
        x += tw + 30

    # Framed emery screenshot on the right.
    shot_path = os.path.join(SHOTS, "emery.png")
    if os.path.exists(shot_path):
        shot = Image.open(shot_path).convert("RGBA")
        sw, sh = 132, 150
        shot = shot.resize((sw, sh), Image.LANCZOS)
        fx, fy = 535, 78
        draw.rounded_rectangle((fx - 9, fy - 9, fx + sw + 9, fy + sh + 9), radius=18, fill=(24, 24, 26, 255))
        draw.rounded_rectangle((fx - 4, fy - 4, fx + sw + 4, fy + sh + 4), radius=12, fill=(50, 50, 52, 255))
        banner.paste(shot, (fx, fy))

    return banner.convert("RGB")


def main():
    os.makedirs(OUT, exist_ok=True)
    for size, name in ((512, "icon-512.png"), (144, "icon-large-144.png"), (48, "icon-small-48.png")):
        draw_icon(size).save(os.path.join(OUT, name))
        print("wrote", os.path.join(OUT, name))
    banner = draw_banner()
    banner.save(os.path.join(OUT, "banner-720x320.png"))
    print("wrote", os.path.join(OUT, "banner-720x320.png"))


if __name__ == "__main__":
    main()
