#!/usr/bin/env python3
"""Make the picture shown inside an opened Clash of Wills from the finished list banner's large original.

The game draws a timer, a level label and a Help button on top of that picture, so the frame, number, ribbon and
subtitle are taken out; the boss and the name stay. Usage: clash_headers.py SOURCE_DIR OUT_DIR
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

# inside of the frame in each original: top, bottom
INSIDE = {"01": (170, 586), "02": (158, 598), "03": (172, 584), "04": (164, 592), "05": (178, 580), "34": (179, 579)}
NAME_LEFT = {"04": 156}        # a long name starts further left
SUBTITLE_RIGHT = {"01": 666}   # her cape starts right behind the subtitle
LEFT, RIGHT = 141, 1207
SIZE = (1080, 438)  # the shape the game shows it in; saved as 640x240
DOWN = 20


def average(im: Image.Image, box: tuple) -> tuple:
    return im.crop(box).resize((1, 1), Image.BOX).getpixel((0, 0))


def surroundings(im: Image.Image, mask: Image.Image, top: int, bottom: int) -> Image.Image:
    """A smooth picture of the empty background, worked out from the parts that are really visible."""
    cell = 12
    pixels, hidden = im.load(), mask.filter(ImageFilter.MaxFilter(9)).load()
    cols, rows = im.width // cell, im.height // cell
    known = {}
    for cy in range(rows):
        for cx in range(cols):
            got = [pixels[x, y] for y in range(cy * cell, cy * cell + cell, 3) for x in range(cx * cell, cx * cell + cell, 3)
                   if not hidden[x, y] and top + 6 < y < bottom - 6 and LEFT < x < 690 and max(pixels[x, y]) < 62]
            if len(got) >= 8:
                known[cx, cy] = tuple(sum(c) / len(got) for c in zip(*got))
    small = Image.new("RGB", (cols, rows))
    for cy in range(rows):
        for cx in range(cols):
            total, weight = [0.0] * 3, 0.0
            for (kx, ky), color in known.items():
                far = (kx - cx) ** 2 + (ky - cy) ** 2
                w = 1 / (1 + far) ** 2
                weight += w
                for n in range(3):
                    total[n] += color[n] * w
            small.putpixel((cx, cy), tuple(round(t / weight) for t in total))
    return small.filter(ImageFilter.GaussianBlur(1)).resize(im.size, Image.BICUBIC)


def clean(im: Image.Image, num: str, top: int, bottom: int) -> Image.Image:
    """Paint the empty background over the number, ribbon, divider and subtitle."""
    mask = Image.new("L", im.size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rectangle((100, top - 40, 284, 338), fill=255)                                  # number
    draw.polygon([(100, top - 40), (600, top - 40), (640, 175), (662, 200), (686, 236), (662, 274), (640, 284), (100, 283)], fill=255)
    draw.rectangle((100, 283, NAME_LEFT.get(num, 184), bottom + 40), fill=255)                               # runes and left corners
    draw.rectangle((200, 455, SUBTITLE_RIGHT.get(num, 680), 547), fill=255)                                       # divider and subtitle
    draw.rectangle((100, 547, 300, bottom + 40), fill=255)
    out = im.copy()
    out.paste(surroundings(im, mask, top, bottom), (0, 0), mask.filter(ImageFilter.GaussianBlur(5)))
    # the frame's right corners reach into the art: fade them out
    corners = Image.new("L", im.size, 0)
    draw = ImageDraw.Draw(corners)
    draw.polygon([(1085, top - 30), (1260, top - 30), (1260, top + 135), (1195, top + 100), (1165, top + 30)], fill=255)
    draw.polygon([(1105, bottom + 30), (1260, bottom + 30), (1260, bottom - 135), (1200, bottom - 95), (1170, bottom - 30)], fill=255)
    out.paste(Image.new("RGB", im.size, (34, 8, 20)), (0, 0), corners.filter(ImageFilter.GaussianBlur(9)))
    return out


def header(source: Path, num: str) -> Image.Image:
    top, bottom = INSIDE[num]
    im = clean(Image.open(source).convert("RGB"), num, top, bottom)
    scale = SIZE[0] / (RIGHT - LEFT)
    art = im.crop((LEFT, top, RIGHT, bottom)).resize((SIZE[0], round((bottom - top) * scale)), Image.LANCZOS)
    shift = DOWN + round((top - 179) * scale)  # the names all sit at the same height in the originals
    page = Image.new("RGB", SIZE, average(art, (300, 4, 560, 30)))
    fade = Image.new("L", art.size, 255)
    draw = ImageDraw.Draw(fade)
    if shift > 0:
        for y in range(30):
            draw.line((0, y, art.width, y), fill=round(255 * y / 30))
    page.paste(art, (0, shift), fade)
    end = shift + art.height
    if end < SIZE[1]:  # behind the game's own border
        page.paste(page.crop((0, end - 1, SIZE[0], end)).resize((SIZE[0], SIZE[1] - end)), (0, end))
    return page


def main() -> None:
    source, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for num in INSIDE:
        page = header(source / f"{num}.jpg", num)
        page.save(out / f"large_{num}.png")
        page.resize((640, 240), Image.LANCZOS).convert("RGBA").save(out / f"header_{num}.png", optimize=True)


if __name__ == "__main__":
    main()
