#!/usr/bin/env python3
"""Add the eight pictures of the waiting parties in tower battles (Soul Palace Eltira) to the game's battle sheet.

The game looks for battle_tower_* in image/battle/battle.plist and crashes at the start of every tower battle, because no
version of the data has them. They are made here from art already in the same archive: the panel of alliance battles, the
"Swap" sign and the party buttons. Everything already in the sheet stays where it is; the new pictures go below it.

  scripts/patch_tower_battle_art.py --archive Ver162_resources_tutorial.cpk --out mods/custom-rNN
On a new release that ships Ver*_resources_tutorial.cpk, run it on that copy.
"""
import argparse
import io
import plistlib
import re
import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cpk

PLACE = "native/en/sd/resources"
GAP = 2


def unpack(d: bytes) -> bytes:
    """CRILAYLA, the archives' own compression."""
    if d[:8] != b"CRILAYLA":
        return d
    size, packed = struct.unpack_from("<II", d, 8)
    out = bytearray(d[16 + packed:16 + packed + 0x100]) + bytearray(size)
    pos, bits, left, end, done = 16 + packed - 1, 0, 0, size + 0x100 - 1, 0

    def take(n: int) -> int:
        nonlocal pos, bits, left
        value = 0
        while n:
            if not left:
                bits, left, pos = d[pos], 8, pos - 1
            k = min(left, n)
            value = value << k | bits >> left - k & (1 << k) - 1
            left, n = left - k, n - k
        return value

    while done < size:
        if not take(1):
            out[end - done] = take(8)
            done += 1
            continue
        source, length = end - done + take(13) + 3, 3
        for width in (2, 3, 5, 8, 8):
            step = take(width)
            length += step
            if step != (1 << width) - 1:
                break
        else:
            while step == 255:
                step = take(8)
                length += step
        for _ in range(length):
            out[end - done] = out[source]
            source, done = source - 1, done + 1
    return bytes(out)


def rows(archive: bytes) -> dict[str, dict]:
    header = cpk.parse_utf_table(archive, 0x10)[0]
    start = min(header["TocOffset"], header["ContentOffset"])
    return {f"{r['DirName']}/{r['FileName']}": {**r, "at": r["FileOffset"] + start}
            for r in cpk.parse_utf_table(archive, header["TocOffset"] + 0x10)}


def stored(archive: bytes, row: dict) -> bytes:
    return archive[row["at"]:row["at"] + row["FileSize"]]


def replace(archive: bytes, new: dict[str, bytes]) -> bytes:
    """Put files at the end of the archive, uncompressed, and point their rows there. All else stays."""
    header, before = cpk.parse_utf_table(archive, 0x10)[0], rows(archive)
    toc_at, content_at = header["TocOffset"], header["ContentOffset"]
    names, table = list(before), toc_at + 0x10
    rows_off, strings_off, _, _, ncols, row_len, _ = struct.unpack_from(">IIIIHHI", archive, table + 8)
    base, place, p = table + 8, {}, 0
    cols = base + 24
    for _ in range(ncols):  # where each of the three numbers sits in a row
        flags, so = archive[cols], struct.unpack_from(">I", archive, cols + 1)[0]
        cols += 5
        name = archive[base + strings_off + so:archive.index(b"\0", base + strings_off + so)].decode()
        size = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 8, 7: 8, 8: 4, 10: 4, 11: 8}[flags & 0xF]
        if flags & 0xF0 == 0x50:
            place[name] = (p, size)
            p += size
        elif flags & 0xF0 == 0x30:
            cols += size
    out, packed, unpacked = bytearray(archive), 0, 0
    for name, raw in new.items():
        out += bytes(-len(out) % 2048)
        values = {"FileSize": len(raw), "ExtractSize": len(raw), "FileOffset": len(out) - min(toc_at, content_at)}
        for field, value in values.items():
            at, size = place[field]
            struct.pack_into(">Q" if size == 8 else ">I", out, base + rows_off + names.index(name) * row_len + at, value)
        packed += len(raw) - before[name]["FileSize"]
        unpacked += len(raw) - before[name]["ExtractSize"]
        out += raw
    out += bytes(-len(out) % 2048)
    head = out[:toc_at]
    cpk.patch_cpk_header_fields(head, {
        "FileSize": len(out), "ContentSize": len(out) - content_at, "TotalDataSize": len(out) - content_at,
        "EnabledPackedSize": header["EnabledPackedSize"] + packed, "EnabledDataSize": header["EnabledDataSize"] + unpacked})
    out[:toc_at] = head
    after = rows(out := bytes(out))
    if list(after) != names or any(stored(out, after[n]) != new.get(n, stored(archive, before[n])) for n in names):
        sys.exit("The archive doesn't read back")
    return out


class Sheet:
    def __init__(self, archive: bytes, name: str):
        self.name, files = name, rows(archive)
        self.plist = plistlib.loads(unpack(stored(archive, files[name + ".plist"])))
        self.image = Image.open(io.BytesIO(unpack(stored(archive, files[name + ".png"]))))
        if self.image.mode != "RGBA":
            sys.exit(f"{name}.png is {self.image.mode}")

    def get(self, frame: str) -> Image.Image:
        f = self.plist["frames"][frame]
        x, y, w, h = map(int, re.findall(r"\d+", f["frame"]))
        if f["rotated"]:
            sys.exit(f"{frame} is rotated")
        return self.image.crop((x, y, x + w, y + h))


def draw(battle: Sheet, extra: Sheet, unit: Sheet) -> dict[str, Image.Image]:
    """Sizes and places come from TowerBattleManager: two units, each 148 wide from x 8 and 164, with the icon at y 60, the
    party's name at (54, 80), and a bar that ends at y 108 with five marks, 28 apart, that end at y 105."""
    size = (320, 116)
    art = {}
    swap = extra.get("battle_multipleparty_shift.png")
    for name, back in (("party1", battle.get("battle_multipleparty_wait.png")),
                       ("party2", battle.get("battle_multipleparty_active.png").resize(size, Image.LANCZOS))):
        back.alpha_composite(swap, ((size[0] - swap.width) // 2, 16))
        art[f"battle_tower_change_{name}.png"] = back
    for n in (1, 2, 3):
        button = unit.get(f"unit_tower_button_party{n}_off.png")
        label = button.crop((74, 20, 164, 42)).resize((68, 16), Image.LANCZOS)
        mask = Image.new("L", (label.width * 4, label.height * 4))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), 16, 255)
        label.putalpha(mask.resize(label.size, Image.LANCZOS))
        art[f"battle_tower_button_label_party{n}.png"] = label
    big = 4
    base = Image.new("RGBA", (148 * big, 12 * big))
    ImageDraw.Draw(base).rounded_rectangle((0, 0, 148 * big - 1, 12 * big - 1), 12, (0, 0, 0, 235), (150, 160, 185, 255), big)
    art["battle_tower_gauge_base.png"] = base.resize((148, 12), Image.LANCZOS)
    for name, top, bottom in (("on", (190, 255, 150), (40, 170, 60)), ("off", (70, 74, 84), (38, 40, 48))):
        mark = Image.new("RGBA", (28, 6))
        for y in range(6):
            c = tuple(round(a + (b - a) * y / 5) for a, b in zip(top, bottom))
            ImageDraw.Draw(mark).line((1, y, 26, y), (*c, 255))
        art[f"battle_tower_gauge_{name}.png"] = mark
    return art


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--preview", type=Path, help="also save the pictures on one sheet")
    args = parser.parse_args()
    archive = cpk.unscramble(args.archive.read_bytes())
    names = [n for n in rows(archive) if n.endswith("/battle/battle.plist")]
    if len(names) != 1:
        sys.exit("No battle sheet in this archive")
    name = names[0].removesuffix(".plist")
    battle = Sheet(archive, name)
    if any(f.startswith("battle_tower_") for f in battle.plist["frames"]):
        sys.exit("The sheet already has tower pictures: upstream may ship its own now")
    art = draw(battle, Sheet(archive, name + "_ext2"), Sheet(archive, name.replace("battle/battle", "ui/unit/unit2")))

    width, height = battle.image.size
    sheet = Image.new("RGBA", (width, height + GAP + max(a.height for a in art.values()) + GAP))
    sheet.paste(battle.image, (0, 0))
    x, y, frames = GAP, height + GAP, battle.plist["frames"]
    for frame, image in art.items():
        w, h = image.size
        sheet.paste(image, (x, y))
        frames[frame] = {"frame": f"{{{{{x},{y}}},{{{w},{h}}}}}", "offset": "{0,0}", "rotated": False,
                         "sourceColorRect": f"{{{{0,0}},{{{w},{h}}}}}", "sourceSize": f"{{{w},{h}}}"}
        x += w + GAP
    if x > width:
        sys.exit("The new pictures don't fit in one row")
    battle.plist["metadata"]["size"] = f"{{{sheet.width},{sheet.height}}}"
    png = io.BytesIO()
    sheet.save(png, "PNG", optimize=True)
    again = Image.open(io.BytesIO(png.getvalue()))
    if again.crop((0, 0, width, height)).tobytes() != battle.image.tobytes():
        sys.exit("The old part of the sheet changed")

    out = args.out / PLACE / args.archive.name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(replace(archive, {name + ".plist": plistlib.dumps(battle.plist), name + ".png": png.getvalue()}))
    print(f"{len(art)} pictures added: {out}")
    if args.preview:
        sheet.crop((0, height, x, sheet.height)).save(args.preview)


if __name__ == "__main__":
    main()
