#!/usr/bin/env python3
"""Draw a Clash of Wills list banner and event picture from one piece of art without text.

The frame, number flag and ribbon come from agy's finished Mechiron banner (source/34.jpg); the lettering is Source
Serif 4. The art should be wide (about 16:9 or wider), with the boss in the right half and a dark, empty left half.
Usage: draw_clash_banners.py ART NUMBER NAME SUBTITLE OUT_DIR
"""
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent.parent / "mods" / "cow_banners"
FRAME = (91, 145, 1253, 612)   # the banner inside source/34.jpg
INNER = (121, 176, 1223, 582)  # the opening inside the frame
MIDDLE = 453                   # the name, divider and subtitle are centered here
HEADER = (1080, 438)


def font(size: int, weight: int, optical: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(HERE / "font" / "SourceSerif4.ttf"), size)
    f.set_variation_by_axes([weight if b"eight" in bytes(a["name"]) else optical for a in f.get_variation_axes()])
    return f


def shine(size: tuple, stops: list) -> Image.Image:
    """A vertical color run: [(position 0-1, color), ...]"""
    im = Image.new("RGB", size)
    draw = ImageDraw.Draw(im)
    for y in range(size[1]):
        p = y / max(1, size[1] - 1)
        for (a, ca), (b, cb) in zip(stops, stops[1:]):
            if a <= p <= b:
                k = (p - a) / (b - a)
                draw.line((0, y, size[0], y), fill=tuple(round(i + (j - i) * k) for i, j in zip(ca, cb)))
                break
    return im


SILVER = [(0, (250, 246, 236)), (.45, (232, 224, 210)), (.75, (190, 178, 164)), (1, (150, 136, 122))]
GOLD = [(0, (255, 232, 160)), (.5, (240, 196, 104)), (1, (176, 116, 48))]


def lettering(page: Image.Image, text: str, f, center: float, top: int, colors: list, edge: tuple, bold: int = 2) -> None:
    """Text with its visible top at `top`, a metal fill, a thin edge and a soft shadow."""
    x0, y0, x1, y1 = f.getbbox(text)
    x, y = round(center - (x0 + x1) / 2), top - y0
    face = Image.new("L", page.size, 0)
    ImageDraw.Draw(face).text((x, y), text, font=f, fill=255)
    around = Image.new("L", page.size, 0)
    ImageDraw.Draw(around).text((x, y), text, font=f, fill=255, stroke_width=bold)
    shadow = ImageChops.offset(around, 3, 5).filter(ImageFilter.GaussianBlur(5))
    page.paste((0, 0, 0), (0, 0), shadow.point(lambda v: v * 4 // 5))
    page.paste(edge, (0, 0), around)
    metal = Image.new("RGB", page.size)
    metal.paste(shine((page.width, y1 - y0), colors), (0, top))
    page.paste(metal, (0, 0), face)


def fitted(text: str, size: int, weight: int, optical: int, widest: int) -> ImageFont.FreeTypeFont:
    while True:
        f = font(size, weight, optical)
        box = f.getbbox(text)
        if box[2] - box[0] <= widest or size < 20:
            return f
        size -= 1


def middle(f, text: str, y: int) -> int:
    """The top that centers the text on height y."""
    box = f.getbbox(text)
    return y - (box[3] - box[1]) // 2


def cover(art: Image.Image, size: tuple) -> Image.Image:
    """Scale the art to fill `size`, keeping its right side and its middle height."""
    k = max(size[0] / art.width, size[1] / art.height)
    im = art.resize((round(art.width * k), round(art.height * k)), Image.LANCZOS)
    x, y = im.width - size[0], (im.height - size[1]) // 2
    return im.crop((x, y, x + size[0], y + size[1]))


def quiet_left(art: Image.Image, until: float) -> Image.Image:
    """Darken the left so that the lettering reads well."""
    shade = Image.new("L", art.size, 0)
    draw = ImageDraw.Draw(shade)
    for x in range(round(art.width * until)):
        draw.line((x, 0, x, art.height), fill=round(150 * (1 - x / (art.width * until)) ** .7))
    out = art.copy()
    out.paste((14, 11, 24), (0, 0), shade)
    return out


def glow_mask(im: Image.Image, floor: int = 46, gain: int = 6) -> Image.Image:
    """Opaque where the picture is bright: lifts gold work off its dark ground."""
    r, g, b = im.split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: max(0, min(255, (v - floor) * gain)))


def frame_layer(source: Image.Image) -> tuple:
    """The empty frame with its four corners, as (picture, mask). The corners are the clean bottom left one, mirrored."""
    picture, mask = source.copy(), Image.new("L", source.size, 255)
    ImageDraw.Draw(mask).rectangle((INNER[0], INNER[1], INNER[2] - 1, INNER[3] - 1), fill=0)
    size = 178
    corner = source.crop((FRAME[0], FRAME[3] - size, FRAME[0] + size, FRAME[3]))
    shape = glow_mask(corner)
    keep = Image.new("L", corner.size, 0)
    # only the ornament: the runes beside it stay out
    ImageDraw.Draw(keep).polygon([(0, 0), (34, 0), (44, 46), (62, 84), (92, 122), (178, 146), (178, 178), (0, 178)], fill=255)
    shape = ImageChops.multiply(shape, keep.filter(ImageFilter.GaussianBlur(2)))
    ImageDraw.Draw(shape).rectangle((0, 0, INNER[0] - FRAME[0] - 1, size), fill=255)
    ImageDraw.Draw(shape).rectangle((0, size - (FRAME[3] - INNER[3]), size, size), fill=255)
    for right in (False, True):
        for upper in (False, True):
            c, m = corner, shape
            if right:
                c, m = c.transpose(Image.FLIP_LEFT_RIGHT), m.transpose(Image.FLIP_LEFT_RIGHT)
            if upper:
                c, m = c.transpose(Image.FLIP_TOP_BOTTOM), m.transpose(Image.FLIP_TOP_BOTTOM)
            at = (FRAME[2] - size if right else FRAME[0], FRAME[1] if upper else FRAME[3] - size)
            picture.paste(c, at)
            mask.paste(m, at)
    return picture, mask


def list_banner(art: Image.Image, num: int, name: str, subtitle: str) -> Image.Image:
    source = Image.open(HERE / "source" / "34.jpg").convert("RGB")
    page = Image.new("RGB", source.size)
    inside = cover(art, (INNER[2] - INNER[0], INNER[3] - INNER[1]))
    page.paste(quiet_left(inside, .55), INNER[:2])
    picture, mask = frame_layer(source)
    soft = mask.filter(ImageFilter.GaussianBlur(6)).point(lambda v: v * 3 // 5)
    page.paste((0, 0, 0), (0, 0), soft)
    page.paste(picture, (0, 0), mask)
    # ribbon and flag, straight from the original
    part = Image.new("L", source.size, 0)
    draw = ImageDraw.Draw(part)
    draw.polygon([(270, 206), (628, 206), (640, 200), (658, 214), (677, 240), (658, 266), (640, 280), (628, 274), (270, 274)], fill=255)
    part = ImageChops.multiply(part, ImageChops.lighter(glow_mask(source), part.point(lambda v: v * 9 // 10)))
    draw = ImageDraw.Draw(part)
    draw.polygon([(145, 177), (279, 177), (279, 290), (212, 325), (145, 290)], fill=255)
    page.paste(source, (0, 0), part.filter(ImageFilter.GaussianBlur(.7)))
    # empty the flag, then write the number
    red = source.crop((157, 186, 167, 276)).resize((106, 90), Image.BICUBIC).filter(ImageFilter.GaussianBlur(4))
    cover_up = Image.new("L", source.size, 0)
    ImageDraw.Draw(cover_up).rectangle((165, 198, 260, 270), fill=255)
    patch = source.copy()
    patch.paste(red, (159, 188))
    page.paste(patch, (0, 0), cover_up.filter(ImageFilter.GaussianBlur(3)))
    lettering(page, f"{num:02d}", font(91, 640, 20), 212, 206, GOLD, (92, 48, 14), 1)
    # divider, straight from the original
    rule = source.crop((228, 457, 690, 487))
    page.paste(rule, (MIDDLE + 6 - rule.width // 2, 457), glow_mask(rule, 50, 5))
    f = fitted(name.upper(), 113, 660, 32, 548)
    lettering(page, name.upper(), f, MIDDLE + 12, middle(f, name.upper(), 398), SILVER, (74, 54, 34), 2)
    f = fitted(subtitle, 38, 520, 30, 440)
    lettering(page, subtitle, f, MIDDLE, 491, [(0, (244, 222, 180)), (1, (214, 184, 136))], (40, 24, 18), 1)
    small = page.crop(FRAME).resize((610, 221), Image.LANCZOS)
    out = Image.new("RGBA", (640, 240), (0, 0, 0, 0))
    out.paste(small, (15, 13))
    return out


def event_picture(art: Image.Image, name: str) -> Image.Image:
    page = quiet_left(cover(art, HEADER), .55)
    f = fitted(name.upper(), 113, 660, 32, 540)
    lettering(page, name.upper(), f, 318, middle(f, name.upper(), 241), SILVER, (74, 54, 34), 2)
    return page.resize((640, 240), Image.LANCZOS).convert("RGBA")


def main() -> None:
    art, num, name, subtitle, out = Image.open(sys.argv[1]).convert("RGB"), int(sys.argv[2]), sys.argv[3], sys.argv[4], Path(sys.argv[5])
    out.mkdir(parents=True, exist_ok=True)
    list_banner(art, num, name, subtitle).save(out / f"list_{num:02d}.png", optimize=True)
    event_picture(art, name).save(out / f"header_{num:02d}.png", optimize=True)


if __name__ == "__main__":
    main()
