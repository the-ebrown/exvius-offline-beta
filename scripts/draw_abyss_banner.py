#!/usr/bin/env python3
"""Draw the English Dark Visions Abyss banner from the original Japanese one.

The logo is already in English. This takes out the small Japanese line above it and the Japanese subtitle, and writes
the subtitle in English. What the letters covered comes from the event's ranking picture, which has the same art behind
its text at another offset; the few pixels hidden in both are filled in from their neighbours.

  python3 scripts/draw_abyss_banner.py --banner ORIGINAL.png --ranking darkvisionsabyss_ranking.png --out BANNER.png
"""
import argparse
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

TITLE = "Those Enthralled by Darkness"              # 暗黒に魅入られし者たち
BOXES = ((78, 75, 224, 96), (166, 146, 468, 171))   # the small line and the subtitle, in the banner
PLAIN = (250, 40, 420, 72)                          # art without text, to line the two pictures up
FONT = ("/System/Library/Fonts/Palatino.ttc", 2)    # bold


def text_mask(img: Image.Image, boxes) -> Image.Image:
    """The bright grey letters in these boxes, with their dark edge."""
    mask = Image.new("L", img.size)
    px, out = img.convert("RGB").load(), mask.load()
    for x0, y0, x1, y1 in boxes:
        for y in range(y0, y1):
            for x in range(x0, x1):
                r, g, b = px[x, y]
                if min(r, g, b) > 70 and max(r, g, b) - min(r, g, b) < 70:
                    out[x, y] = 255
    grown = mask.filter(ImageFilter.MaxFilter(7))
    keep = Image.new("L", img.size)
    for box in boxes:
        keep.paste(255, box)
    return ImageChops.multiply(grown, keep)


def offset(banner: Image.Image, ranking: Image.Image) -> tuple[int, int]:
    a, b = banner.convert("L").crop(PLAIN), ranking.convert("L")
    def miss(d):
        diff = ImageChops.difference(a, b.crop((PLAIN[0] + d[0], PLAIN[1] + d[1], PLAIN[2] + d[0], PLAIN[3] + d[1])))
        return sum(i * n for i, n in enumerate(diff.histogram()))
    return min(((x, y) for x in range(-25, 26) for y in range(-25, 26)), key=miss)


def grey(c) -> bool:
    """A letter or its glow: the art itself is blue to violet."""
    return min(c) > 20 and max(c) - min(c) < 75


def fill(img: Image.Image, holes: Image.Image) -> None:
    """Fill the holes from the edge inwards, not from the logo's glow next to them."""
    px, hole = img.load(), holes.load()
    left = {(x, y) for y in range(img.height) for x in range(img.width) if hole[x, y]}
    while left:
        done = {}
        for x, y in left:
            near = [px[x + i, y + j] for i in (-1, 0, 1) for j in (-1, 0, 1) if (x + i, y + j) not in left and not grey(px[x + i, y + j])]
            if near:
                done[x, y] = tuple(sum(c) // len(near) for c in zip(*near))
        if not done:
            raise SystemExit("Some pixels have nothing to be filled from")
        for at, colour in done.items():
            px[at] = colour
        left -= done.keys()


def subtitle(size: tuple[int, int], centre: tuple[float, float], width: int) -> Image.Image:
    k = 4                                           # drawn large, then reduced
    font = ImageFont.truetype(FONT[0], 21 * k, index=FONT[1])
    lengths = [font.getlength(c) for c in TITLE]
    gap = (width * k - sum(lengths)) / (len(TITLE) - 1)
    mask = Image.new("L", (size[0] * k, size[1] * k))
    d, x = ImageDraw.Draw(mask), centre[0] * k - width * k / 2
    for c, length in zip(TITLE, lengths):
        d.text((x, centre[1] * k), c, font=font, anchor="ls", fill=255)
        x += length + gap
    top, bottom = mask.getbbox()[1], mask.getbbox()[3]
    metal = Image.new("RGB", mask.size)
    m = ImageDraw.Draw(metal)
    for y in range(top, bottom + 1):                # silver, darker towards the foot like the original
        t = (y - top) / (bottom - top)
        m.line((0, y, mask.width, y), fill=(int(250 - 82 * t), int(250 - 84 * t), int(255 - 66 * t)))
    edge = mask.filter(ImageFilter.MaxFilter(2 * k + 1)).filter(ImageFilter.GaussianBlur(k * .5))
    shade = edge.filter(ImageFilter.GaussianBlur(2.2 * k)).point(lambda v: min(255, v * 2))
    out = Image.new("RGBA", mask.size, (12, 4, 40, 0))
    out.putalpha(ImageChops.lighter(edge.point(lambda v: v * 235 // 255), shade.point(lambda v: v * 150 // 255)))
    metal.putalpha(mask)
    out.alpha_composite(metal)
    return out.resize(size, Image.LANCZOS)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--banner", type=Path, required=True)
    ap.add_argument("--ranking", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--clean", type=Path, help="also save the art without a subtitle")
    args = ap.parse_args()
    banner, ranking = (Image.open(p).convert("RGBA") for p in (args.banner, args.ranking))
    dx, dy = offset(banner, ranking)
    covered = text_mask(banner, BOXES)
    other = text_mask(ranking, [(b[0], b[1] - 12, b[2] + 4, b[3] - 6) for b in BOXES])
    shifted = Image.new("RGBA", banner.size)
    shifted.paste(ranking, (-dx, -dy))
    hidden = Image.new("L", banner.size, 255)
    hidden.paste(other, (-dx, -dy))
    art = banner.convert("RGB")
    art.paste(shifted.convert("RGB"), (0, 0), covered)
    holes = ImageChops.multiply(covered, hidden).point(lambda v: 255 if v else 0)
    fill(art, holes)
    count = lambda m: m.size[0] * m.size[1] - m.histogram()[0]
    print(f"Art offset {dx},{dy}: {count(covered)} pixels under letters, {count(holes)} of them not in the ranking picture")
    out = art.convert("RGBA")
    out.putalpha(banner.getchannel("A"))
    if args.clean:
        out.save(args.clean)
    out.alpha_composite(subtitle(banner.size, (318, 165), 300))
    out.putalpha(banner.getchannel("A"))
    out.save(args.out, optimize=True)


if __name__ == "__main__":
    main()
