#!/usr/bin/env python3
"""Draw the six series boss banners that have no English version, in the style of the twelve that do.

The Japanese title is taken off the Japanese banner, the band under it comes from the English banners (the median of
several, so no boss shows in it), and an English title is drawn on top.

  .tools/venv/bin/python3 scripts/draw_series_banners.py --english DIR --out DIR
DIR has the English spd_*_bn_list_SBB_*.png from upstream's data-001. Japanese banners: branding/series-bosses/source.
Those are not in the repository.
"""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

SOURCE = Path(__file__).resolve().parent.parent / "branding/series-bosses/source"
FONT = "/System/Library/Fonts/Supplemental/Baskerville.ttc"
TITLES = {
    "spd_20190426_bn_list_SBB_006": "[FFIII] Cloud of Darkness",
    "spd_20190628_bn_list_SBB_009": "[FFIX] Necron",
    "spd_20190729_bn_list_SBB_011": "[FFXIV] Ultima Weapon",
    "spd_20191220_bn_list_SBB_014": "[FFXIII] Orphan",
    "spd_20191227_bn_list_SBB_015": "[FFVIII] Ultimecia",
    "spd_20200227_bn_list_SBB_017": "[FFXII] The Undying",
}
CLEAN = ("001", "003", "004", "005", "008", "010", "012", "016", "018")    # the same subtitle at the same place
SHORT = ("003", "004", "005", "008")        # short titles: free sides
BAND, TITLE = (24, 154, 616, 201), (28, 66, 612, 134)       # the red band; where a Japanese title can be
# Left and right end of each boss at the height of the title. Outside, the background of the English banners is used
BOSS = {"006": (150, 500), "009": (200, 372), "011": (100, 420), "014": (120, 530), "015": (150, 430),
        "017": (170, 500)}
MIDDLE, WIDEST = 99, 556


def shared(english: Path, box: tuple, use: tuple = CLEAN, letters: bool = True) -> Image.Image:
    """What the banners have in common. letters=False leaves out red pixels, so titles don't show."""
    parts = [Image.open(next(english.glob(f"*SBB_{n}.png"))).convert("RGB").crop(box) for n in use]
    out = Image.new("RGB", parts[0].size)
    px, all_px = out.load(), [p.load() for p in parts]
    for y in range(out.height):
        for x in range(out.width):
            seen = [p[x, y] for p in all_px]
            if not letters:
                seen = [c for c in seen if c[0] - max(c[1:]) < 14] or seen
            px[x, y] = tuple(sorted(c[i] for c in seen)[len(seen) // 2] for i in range(3))
    return out


def without_title(im: Image.Image) -> Image.Image:
    """Fill the red letters from what is around them, near first."""
    area = im.crop(TITLE).convert("RGB")
    mask = Image.new("L", area.size)
    a, m = area.load(), mask.load()
    for y in range(area.height):
        for x in range(area.width):
            r, g, b = a[x, y]
            if r - max(g, b) > 28 and max(g, b) < 0.62 * r and abs(g - b) < 45:
                m[x, y] = 255
    mask = mask.filter(ImageFilter.MaxFilter(9))
    known = ImageChops.invert(mask)
    todo, out = mask.copy(), area.copy()
    for radius in (2, 4, 8, 16, 32):
        sums = Image.composite(area, Image.new("RGB", area.size), known).filter(ImageFilter.GaussianBlur(radius)).load()
        weight, o, t = known.filter(ImageFilter.GaussianBlur(radius)).load(), out.load(), todo.load()
        for y in range(area.height):
            for x in range(area.width):
                if t[x, y] and weight[x, y] > 40:
                    o[x, y] = tuple(min(255, c * 255 // weight[x, y]) for c in sums[x, y])
                    t[x, y] = 0
    result = im.copy()
    result.paste(Image.composite(out, area, mask.filter(ImageFilter.GaussianBlur(1))), TITLE[:2])
    return result


def title(im: Image.Image, text: str) -> None:
    size = 50
    while (font := ImageFont.truetype(FONT, size)).getlength(text) > WIDEST:
        size -= 1
    letters = Image.new("L", im.size)
    ImageDraw.Draw(letters).text((320, MIDDLE), text, font=font, fill=255, anchor="mm", stroke_width=0.5)
    shade = Image.new("RGB", im.size)
    top, bottom = letters.getbbox()[1], letters.getbbox()[3]
    draw = ImageDraw.Draw(shade)
    for y in range(top, bottom):                    # black, red in the middle, black
        at = (y - top) / (bottom - top)
        red = max(0.0, 1 - abs(at - 0.55) / 0.5) ** 0.75
        draw.line((0, y, 640, y), fill=(int(20 + 220 * red), 0, 0))
    white = Image.new("RGB", im.size, "white")
    glow = letters.filter(ImageFilter.MaxFilter(5))
    for radius, strength in ((9, 1.3), (3, 1.0), (1, 0.85)):
        halo = glow.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: min(255, int(v * strength)))
        im.paste(white, (0, 0), halo)
    im.paste(shade, (0, 0), letters)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--english", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    strip, sides = shared(args.english, BAND), shared(args.english, TITLE, SHORT, letters=False)
    for name, text in TITLES.items():
        source = Image.open(SOURCE / f"{name}.png").convert("RGBA")
        if source.size != (640, 240):
            sys.exit(f"{name}: unexpected size")
        im = without_title(source).convert("RGB")
        left, right = BOSS[name[-3:]]
        where = Image.new("L", (640, 240))
        ImageDraw.Draw(where).rectangle(TITLE, fill=255)
        ImageDraw.Draw(where).rectangle((left, 0, right, 240), fill=0)
        where = where.filter(ImageFilter.GaussianBlur(5)).crop(TITLE)
        im.paste(sides, TITLE[:2], where)
        im.paste(strip, BAND[:2])
        title(im, text)
        im.putalpha(source.getchannel("A"))
        im.save(args.out / f"{name}.png")
    print(f"Drew {len(TITLES)} banners")


if __name__ == "__main__":
    main()
