#!/usr/bin/env python3
"""A gear for the House Rules button on the menu page, in place of the unused Mail Magazine picture (data only).

Goes with an app that has patch_native_menu_button.py; without it that button isn't on screen.
  scripts/patch_menu_icon.py --archive Ver112_resources_pretutorial.cpk --out mods/custom-rNN
On a new release that ships Ver*_resources_pretutorial.cpk, run it on that copy.
"""
import argparse
import io
import math
import re
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cpk
from patch_tower_battle_art import PLACE, Sheet, replace

SHEET, FRAME, SIZE = "image/ui/menu/menu", "menu_icon_registration.png", 48


def gear() -> Image.Image:
    """White on transparent, like the pictures next to it."""
    n = 16 * SIZE
    mask, center = Image.new("L", (n, n), 0), n / 2
    draw = ImageDraw.Draw(mask)
    outer, body, hole = n * .40, n * .30, n * .135
    for k in range(8):
        turn = math.tau * k / 8
        points = [(body * .8, -.30), (body, -.30), (outer, -.17), (outer, .17), (body, .30), (body * .8, .30)]
        draw.polygon([(center + r * math.cos(turn + d), center + r * math.sin(turn + d)) for r, d in points], fill=255)
    draw.ellipse([center - body, center - body, center + body, center + body], fill=255)
    draw.ellipse([center - hole, center - hole, center + hole, center + hole], fill=0)
    out = Image.new("RGBA", (SIZE, SIZE), (255, 255, 255, 0))
    out.putalpha(mask.resize((SIZE, SIZE), Image.LANCZOS))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--archive", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    archive = args.archive.read_bytes()
    try:
        cpk.listing(archive)
    except Exception:
        archive = cpk.unscramble(archive)
    sheet = Sheet(archive, SHEET)
    frame = sheet.plist["frames"][FRAME]
    x, y, w, h = map(int, re.findall(r"\d+", frame["frame"]))
    if (w, h) != (SIZE, SIZE) or frame["rotated"]:
        sys.exit("The picture's place in the sheet has changed")
    old, box = sheet.image.copy(), (x, y, x + w, y + h)
    sheet.image.paste(gear(), box)
    png = io.BytesIO()
    sheet.image.save(png, "PNG", optimize=True)
    again = Image.open(io.BytesIO(png.getvalue())).convert("RGBA")
    again.paste(old.crop(box), box)
    if ImageChops.difference(again, old).getbbox():
        sys.exit("Something else in the sheet changed")
    out = args.out / PLACE / args.archive.name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(replace(archive, {SHEET + ".png": png.getvalue()}))
    print(f"  Gear for the House Rules button in {out}")


if __name__ == "__main__":
    main()
