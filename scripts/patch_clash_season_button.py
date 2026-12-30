#!/usr/bin/env python3
"""Put the End Season picture in the place of the old Ranking Details button (data only).

The button's two pictures (normal, and whitened while pressed) are in the Clash sheet, image/ui/tfa/tfa.png. Only those two
places change. The art is mods/cow_banners/end_season/end_season_icon.png, 504 x 408; see END_SEASON_ICON.md.
Goes with an app that has patch_native_clash_layout.py; without it the button isn't on screen.

  scripts/patch_clash_season_button.py --archive Ver202_resources.cpk --out mods/custom-rNN
On a new release that ships Ver*_resources.cpk, run it on that copy.
"""
import argparse
import io
import re
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cpk
from patch_tower_battle_art import PLACE, Sheet, replace

SHEET, ICON_SIZE = "image/ui/tfa/tfa", (504, 408)
ART = Path(__file__).resolve().parent.parent / "mods/cow_banners/end_season/end_season_icon.png"


def pressed(icon: Image.Image) -> Image.Image:
    """Like the game's own pressed buttons: 60% of the way to white."""
    white = Image.new("RGBA", icon.size, (255, 255, 255, 255))
    out = Image.blend(icon, white, 0.6)
    out.putalpha(icon.getchannel("A"))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--archive", type=Path, required=True)
    ap.add_argument("--icon", type=Path, default=ART)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    icon = Image.open(args.icon)
    if icon.size != ICON_SIZE or icon.mode != "RGBA" or icon.getchannel("A").getextrema()[0] != 0:
        sys.exit(f"{args.icon} must be {ICON_SIZE[0]} x {ICON_SIZE[1]}, RGBA, with a transparent background")
    if box := icon.getchannel("A").point(lambda a: 255 * (a > 8)).getbbox():
        if min(box[0], box[1], ICON_SIZE[0] - box[2], ICON_SIZE[1] - box[3]) < 4:
            print("  Note: the picture touches the edge and may look cut off")

    archive = cpk.unscramble(args.archive.read_bytes())
    sheet = Sheet(archive, SHEET)
    old = sheet.image.copy()
    boxes = []
    for number in (1, 2):
        frame = sheet.plist["frames"][f"tfa_ranking_details_btn{number}.png"]
        x, y, w, h = map(int, re.findall(r"\d+", frame["frame"]))
        if (w, h) != (126, 102) or frame["rotated"]:
            sys.exit("The button's place in the sheet has changed")
        small = icon.resize((w, h), Image.LANCZOS)
        sheet.image.paste(small if number == 1 else pressed(small), (x, y))
        boxes.append((x, y, x + w, y + h))
    png = io.BytesIO()
    sheet.image.save(png, "PNG", optimize=True)
    again = Image.open(io.BytesIO(png.getvalue())).convert("RGBA")
    for box in boxes:
        again.paste(old.crop(box), box)
    if again.tobytes() != old.tobytes():
        sys.exit("Something else in the sheet changed")
    out = args.out / PLACE / args.archive.name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(replace(archive, {SHEET + ".png": png.getvalue()}))
    print(f"  End Season button in {out}")


if __name__ == "__main__":
    main()
