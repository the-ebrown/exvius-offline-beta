#!/usr/bin/env python3
"""List the thirteen World of Visions Memory Fragment shops on Shop > Exchanges.

King Mog's stores for these events are complete (goods, prices, currency), but nothing in the game opens them: they are
missing from both King Mog's menu in the Farplane and the Exchanges screen. This adds them to the Exchanges screen, with
a banner each. scripts/patch_native_fragment_shops.py makes the app show a shop only while the player holds its fragments.

  python3 scripts/patch_fragment_shops.py --files DIR --out PACK_DIR
DIR is a copy of the app's files folder. Banners come from branding/fragment-shops (draw them again with --draw ICON).
"""
import argparse
import json
import struct
from pathlib import Path

import cpk

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "branding/fragment-shops"
TABLE, INDEX, SERVER = "Ver269_FxLAYGHn.dat", "FxLAYGHn.i", "F_GACHA_STORE_MST.ndjson"
ARCHIVE = "en/sd/banner/Ver1_banner2.cpk"          # 5 KB with one test image, so the pack stays small
TEMPLATE = "en/sd/banner/Ver328_banner1.cpk"
FIRST_ROW = 899101
SHOPS = {900202: "The Fleeting Fate of the Jumi", 900215: "Celestial Machinery", 900217: "Battle at Visectrum's Peak",
         900221: "Footsteps of the High Summoner", 900227: "Battles Begin in the City of Mako",
         900228: "A Fate Written Before Time", 900229: "Cast from Paradise",
         900230: "DRAGON QUEST The Adventure of Dai", 900231: "The Long Road", 900232: "Exalted Foes",
         900233: "To Liberate God", 900234: "Guiding the Emblem of Roto", 900235: "Rosfield"}


def banner(store: int) -> str:
    return f"exchange_memory_fragment_{store}.png"


def draw(icon: Path) -> None:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    fonts = Path("/System/Library/Fonts/Supplemental")
    ART.mkdir(parents=True, exist_ok=True)
    crystal = Image.open(icon).convert("RGBA")
    crystal = crystal.crop(crystal.getbbox())
    crystal = crystal.resize((round(crystal.width * 116 / crystal.height), 116), Image.LANCZOS)
    for store, title in SHOPS.items():
        img = Image.new("RGB", (640, 160))
        d = ImageDraw.Draw(img)
        for x in range(640):                    # deep blue to violet
            k = x / 639
            d.line((x, 0, x, 160), fill=(int(14 + 52 * k), int(20 + 8 * k), int(62 + 40 * k)))
        glow = Image.new("RGBA", img.size)
        ImageDraw.Draw(glow).ellipse((455, 5, 645, 155), fill=(150, 170, 255, 130))
        img.paste(glow := glow.filter(ImageFilter.GaussianBlur(26)), (0, 0), glow)
        d.rectangle((2, 2, 637, 157), outline=(214, 176, 92), width=3)
        d.rectangle((8, 8, 631, 151), outline=(120, 92, 44), width=1)
        img.paste(crystal, (550 - crystal.width // 2, 22), crystal)
        size = 40
        while (font := ImageFont.truetype(str(fonts / "Georgia Bold.ttf"), size)).getlength(title) > 445:
            size -= 1
        d.text((28, 62), title, font=font, anchor="lm", fill=(255, 224, 150), stroke_width=3, stroke_fill=(20, 12, 30))
        d.text((28, 112), "Trade Memory Fragments for rewards", font=ImageFont.truetype(str(fonts / "Georgia.ttf"), 21),
               anchor="lm", fill=(236, 238, 255), stroke_width=2, stroke_fill=(20, 12, 30))
        img.save(ART / banner(store), optimize=True)


def index(table: bytes, version: int) -> bytes:
    rows, pos = [], 0
    for line in table.splitlines(keepends=True):
        text = line.rstrip(b"\r\n")
        if text:
            rows.append((int(json.loads(text)["X1IuZnj2"]), pos, len(text)))
        pos += len(line)
    rows.sort()
    return struct.pack("<IIH", 0xFFBE0000, version, len(rows)) + b"".join(struct.pack("<III", *r) for r in rows) \
        + struct.pack("<I", 0xFFBE)


def unscramble(block: bytes) -> bytes:
    """A table in plain form (this small archive stores its tables scrambled; the ones upstream packs itself don't)."""
    if block[:4] == b"@UTF":
        return block
    out, key = bytearray(block), 0x655F
    for i in range(len(out)):
        out[i] ^= key & 0xFF
        key = key * 0x4115 & 0xFFFFFFFF
    if out[:4] != b"@UTF":
        raise SystemExit("The banner archive's tables can't be read")
    return bytes(out)


def stored_files(archive: bytes) -> dict[str, tuple[bytes, int]]:
    table = lambda at: cpk.parse_utf_table(
        unscramble(archive[at + 16:at + 16 + struct.unpack_from("<Q", archive, at + 8)[0]]), 0)
    header = table(0)[0]
    start = min(header["TocOffset"], header["ContentOffset"])
    return {r["FileName"]: (archive[r["FileOffset"] + start:r["FileOffset"] + start + r["FileSize"]], r["ExtractSize"])
            for r in table(header["TocOffset"])}


def write_archive(template: bytes, new: dict[str, tuple[bytes, int]]) -> bytes:
    """A new archive with these files, laid out like the template."""
    header = cpk.parse_utf_table(template, 0x10)[0]
    toc_at = header["TocOffset"]
    old = cpk.parse_utf_table(template, toc_at + 16)
    size = struct.unpack_from("<Q", template, toc_at + 8)[0]
    layout = next((f for f in (False, True) if cpk.build_cpk_toc_utf(old, f) == template[toc_at + 16:toc_at + 16 + size]), None)
    if layout is None or any(header.get(k) for k in ("EtocOffset", "ItocOffset", "GtocOffset")):
        raise SystemExit("The template archive's layout is not supported")
    rows = [{"DirName": "", "FileName": n, "FileSize": len(raw), "ExtractSize": full, "FileOffset": 0, "ID": i,
             "UserString": "<NULL>"} for i, (n, (raw, full)) in enumerate(sorted(new.items()))]
    content_at = (toc_at + 16 + len(cpk.build_cpk_toc_utf(rows, layout)) + 2047) // 2048 * 2048
    content = bytearray()
    for r in rows:
        content += bytes(-len(content) % 8)
        r["FileOffset"] = content_at + len(content) - toc_at
        content += new[r["FileName"]][0]
    content += bytes(-len(content) % 8)
    toc = cpk.build_cpk_toc_utf(rows, layout)
    toc = b"TOC \xff\0\0\0" + struct.pack("<Q", len(toc)) + toc
    head = bytearray(template[:toc_at])
    cpk.patch_cpk_header_fields(head, {
        "FileSize": content_at + len(content), "ContentOffset": content_at, "ContentSize": len(content),
        "TocSize": content_at - toc_at, "EnabledPackedSize": sum(len(raw) for raw, _ in new.values()),
        "EnabledDataSize": sum(full for _, full in new.values()), "TotalDataSize": len(content), "Files": len(rows),
        "TotalFiles": len(rows)})
    out = bytes(head) + toc + bytes(content_at - toc_at - len(toc)) + bytes(content)
    if stored_files(out) != new:
        raise SystemExit("The new archive doesn't read back")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--files", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--draw", type=Path, metavar="ICON", help="draw the banners again from the fragment icon")
    args = ap.parse_args()
    if args.draw:
        draw(args.draw)
    if not args.out:
        return
    table = (args.files / "mst" / TABLE).read_bytes()
    server = (args.files / "exvius/data/static/mst_decoded" / SERVER).read_bytes()
    old_index = (args.files / "mst" / INDEX).read_bytes()
    if index(table, struct.unpack_from("<I", old_index, 4)[0]) != old_index:
        raise SystemExit("The table's index can't be rebuilt exactly, so nothing was changed")
    new = [{"X1IuZnj2": str(FIRST_ROW + i), "Z20mNDvL": str(s), "YtNcg3E3": "1", "4yT7FUqj": banner(s)}
           for i, s in enumerate(SHOPS)]
    for name, data in ((TABLE, table), (SERVER, server)):
        rows = [json.loads(line) for line in data.splitlines() if line.strip()]
        if {r["Z20mNDvL"] for r in rows} & {r["Z20mNDvL"] for r in new}:
            raise SystemExit(f"{name} already lists some of these shops")
        if {r["X1IuZnj2"] for r in rows} & {r["X1IuZnj2"] for r in new}:
            raise SystemExit(f"{name} already uses these row numbers")
    extra = b"".join(json.dumps(r, separators=(",", ":")).encode() + b"\n" for r in new)
    join = lambda data: data + (b"" if data.endswith(b"\n") else b"\n") + extra
    archive = write_archive((args.files / TEMPLATE).read_bytes(), {
        **stored_files((args.files / ARCHIVE).read_bytes()),
        **{banner(s): ((ART / banner(s)).read_bytes(), (ART / banner(s)).stat().st_size) for s in SHOPS}})
    out = {"native/mst/" + TABLE: join(table), "static/mst_decoded/" + SERVER: join(server), "native/" + ARCHIVE: archive,
           "native/mst/" + INDEX: index(join(table), struct.unpack_from("<I", old_index, 4)[0])}
    for name, data in out.items():
        (args.out / name).parent.mkdir(parents=True, exist_ok=True)
        (args.out / name).write_bytes(data)
        print(f"  {name}: {len(data):,} bytes")
    print(f"Added {len(new)} Memory Fragment shops")


if __name__ == "__main__":
    main()
