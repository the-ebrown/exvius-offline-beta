#!/usr/bin/env python3
"""Add our rows to the game's banner table (F_BANNER_MST).

  python3 scripts/patch_banner_table.py --files DIR --out PACK_DIR
DIR is a copy of the app's files folder with Elvlin's newest table.

1. The points rewards page of the fifteen Season 5 series events (first released in custom-r5).
2. The banner of our Steel Castle Coin Exchange (patch_steel_castle.py), with the original picture. The page "Coin Exchange
   Shops" finds a banner by shop number, but pairs banners with shops by position. So the shops before ours need a row too;
   the app draws theirs itself. The Gil Shop has one already.
"""
import argparse
import collections
import json
import struct
from pathlib import Path

INDEX, SERVER = "mst/oB0YVw67.i", "exvius/data/static/mst_decoded/F_BANNER_MST.ndjson"
ROW, KIND, NAME, SHOWN, ORDER, PICTURE, LINK = (
    "fSxqkF10", "w2A76noc", "G4L0YIB2", "T4o9heqC", "Z0EN6jSh", "6Dgaqir0", "1X65WPLU")
PAGE = "https://lapis-prod.gumi.sg/lapisProd/app/php/web/statics/wave_reward.php?EventId="
# dungeon: its event
EVENTS = {464001: 21028, 465001: 30808, 466001: 21015, 467001: 21018, 468001: 21026, 469001: 21019, 470001: 21027,
          471001: 21020, 472001: 21021, 473001: 21022, 474001: 21023, 475001: 21024, 476001: 21025, 477001: 21016,
          478001: 21017}
FIRST_EVENT, FIRST_SHOP = 9000301, 9000401
CASTLE_SHOP = 850001087                     # 850001000 + its place in the server's list of shops
SHOPS = {850001000: ("VIP Shop", "vip_top.png"), 850001001: ("EX Coin Shop", "excoinexchange.png"),
         850001002: ("Daily Coin Shop", "summoncoin_top_DailyCoinShop.png"),
         CASTLE_SHOP: ("Steel Castle Coin Exchange", "castlecoinexchange_top_ffbesteelcastlecoinexchange.png")}


def row(number: int, kind: int, name: str, order: int, picture: str, link: str) -> dict:
    return {ROW: str(number), KIND: str(kind), NAME: name, SHOWN: "1,2,3,101,102,103", ORDER: str(order),
            PICTURE: picture, LINK: link, "xHZj7Va5": "", "2odVXyT8": "0", "rUP3Gix0": "1"}


def index(table: bytes, version: int) -> bytes:
    rows, kinds, pos = [], collections.defaultdict(list), 0
    for line in table.splitlines(keepends=True):
        text = line.rstrip(b"\r\n")
        if text:
            r = json.loads(text)
            rows.append((int(r[ROW]), pos, len(text)))
            if r.get(SHOWN):
                kinds[int(r[KIND])].append(int(r[ROW]))
        pos += len(line)
    out = struct.pack("<IIH", 0xFFBE0000, version, len(rows)) + b"".join(struct.pack("<III", *r) for r in sorted(rows))
    out += struct.pack("<H", len(kinds))
    for kind, numbers in sorted(kinds.items()):
        out += struct.pack(f"<IH{len(numbers)}I", kind, len(numbers), *numbers)
    return out + struct.pack("<I", 0xFFBE)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--files", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    path = next((args.files / "mst").glob("Ver*_oB0YVw67.dat"))
    table, server, old = path.read_bytes(), (args.files / SERVER).read_bytes(), (args.files / INDEX).read_bytes()
    version = struct.unpack_from("<I", old, 4)[0]
    if index(table, version) != old:
        raise SystemExit("The table's index can't be rebuilt exactly, so nothing was changed")
    new = [row(FIRST_EVENT + i, 10, f"MST_DUNGEONS_NAME_{dungeon}", 61100, "", f"{PAGE}{event}")
           for i, (dungeon, event) in enumerate(EVENTS.items())]
    new += [row(FIRST_SHOP + i, 18, name, 1, picture, str(shop)) for i, (shop, (name, picture)) in enumerate(SHOPS.items())]
    extra = b"".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode() + b"\n" for r in new)
    for name, data in (("The app's", table), ("The server's", server)):
        rows = [json.loads(line) for line in data.splitlines() if line.strip()]
        same = lambda r: (r[KIND], r[NAME] if r[KIND] == "10" else r[LINK])
        if {r[ROW] for r in rows} & {r[ROW] for r in new} or {same(r) for r in rows} & {same(r) for r in new}:
            raise SystemExit(f"{name} banner table has some of our rows now")
    join = lambda data: data + (b"" if data.endswith(b"\n") else b"\n") + extra
    for name, data in {f"native/mst/{path.name}": join(table), f"native/{INDEX}": index(join(table), version),
                       SERVER.removeprefix("exvius/data/"): join(server)}.items():
        (args.out / name).parent.mkdir(parents=True, exist_ok=True)
        (args.out / name).write_bytes(data)
        print(f"  {name}: {len(data):,} bytes")
    print(f"Added {len(new)} banners")


if __name__ == "__main__":
    main()
